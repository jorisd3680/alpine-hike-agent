"""Telegram-bot: stuurt concepten ter goedkeuring en leest je antwoorden."""
import json
import time

import requests

from . import config

BUTTONS = [
    [{"text": "✅ Plaatsen", "callback_data": "approve:{id}"},
     {"text": "❌ Weg", "callback_data": "reject:{id}"}],
    [{"text": "🖼 Andere foto", "callback_data": "photo:{id}"},
     {"text": "✏️ Nieuwe tekst", "callback_data": "text:{id}"}],
]

_dry_counter = [1000]


def _call(method, data=None, files=None):
    if config.DRY_RUN:
        print(f"[telegram dry-run] {method}: {str(data)[:200]}")
        _dry_counter[0] += 1
        if method == "getUpdates":
            return []
        return {"message_id": _dry_counter[0]}
    url = f"https://api.telegram.org/bot{config.secret('TELEGRAM_BOT_TOKEN')}/{method}"
    for attempt in range(4):  # kleine netwerkstoringen opvangen
        try:
            if files:
                for f in files.values():
                    f.seek(0)
            resp = requests.post(url, data=data, files=files, timeout=60)
            break
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt == 3:
                raise RuntimeError(f"Telegram onbereikbaar ({method}): {type(exc).__name__}") from None
            time.sleep(3 * (attempt + 1))
    body = resp.json()
    if not body.get("ok"):
        raise RuntimeError(f"Telegram {method} mislukt: {body}")
    return body["result"]


def chat_id():
    return str(config.secret("TELEGRAM_CHAT_ID"))


def send_text(text, buttons=None):
    data = {"chat_id": chat_id(), "text": text[:4096], "disable_web_page_preview": "true"}
    if buttons:
        data["reply_markup"] = json.dumps({"inline_keyboard": buttons})
    return _call("sendMessage", data)["message_id"]


def send_draft(draft, caption, hike):
    """Stuurt foto + volledige caption met knoppen. Geeft de message-id's terug."""
    label = f"📝 Concept {draft['id']}\n{hike['name']} ({hike['country']})"
    if draft["source"] == "own":
        label += "\nFoto: eigen foto"
    else:
        label += f"\nFoto ({draft['source']}): {draft.get('source_page') or draft.get('pexels_page', '')}"
        label += f"\nCredit: {draft.get('credit', '')}"
    data = {"chat_id": chat_id(), "caption": label[:1024]}
    if draft.get("local_image"):
        with open(config.ROOT / draft["local_image"], "rb") as f:
            photo_msg = _call("sendPhoto", data, files={"photo": f})
    else:
        photo_msg = _call("sendPhoto", {**data, "photo": draft["image_url"]})
    buttons = [[{**b, "callback_data": b["callback_data"].format(id=draft["id"])} for b in row]
               for row in BUTTONS]
    text_id = send_text(caption, buttons)
    return [photo_msg["message_id"], text_id]


def remove_buttons(message_id, note=None):
    try:
        _call("editMessageReplyMarkup", {
            "chat_id": chat_id(), "message_id": message_id,
            "reply_markup": json.dumps({"inline_keyboard": []}),
        })
    except RuntimeError:
        pass  # bericht te oud of al aangepast
    if note:
        send_text(note)


def answer_callback(callback_id, text=""):
    try:
        _call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:200]})
    except RuntimeError:
        pass


def get_updates(offset):
    return _call("getUpdates", {
        "offset": offset, "timeout": 0,
        "allowed_updates": json.dumps(["message", "callback_query"]),
    })
