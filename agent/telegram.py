"""Telegram-bot: stuurt concepten ter goedkeuring en leest je antwoorden."""
import json
import time

import requests

from . import config

# Geen knoppen: Telegram bewaart een tik op een knop maar heel kort, terwijl de agent
# maar elk kwartier kijkt. Een aantikbare opdracht is een gewoon bericht en blijft wel staan.
ACTIONS = [
    ("✅ Plaatsen", "plaats"),
    ("❌ Weg", "weg"),
    ("🖼 Andere foto/versie", "foto"),
    ("✏️ Nieuwe tekst", "tekst"),
]
REEL_ACTION = ("📲 Zelf plaatsen (trending muziek)", "zelf")


def action_lines(draft):
    """Aantikbare opdrachten voor één concept, bv. /plaats_20261230_f61b50"""
    rows = ACTIONS + ([REEL_ACTION] if draft.get("kind") == "reel" else [])
    key = draft["id"].replace("-", "_")
    return "\n".join(f"{label}: /{cmd}_{key}" for label, cmd in rows)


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
                    (f[1] if isinstance(f, tuple) else f).seek(0)
            resp = requests.post(url, data=data, files=files, timeout=180 if files else 60)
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


def send_draft(draft, caption, hike, video=None, video_label=None):
    """Stuurt foto (of video) + volledige caption met aantikbare opdrachten. Geeft de message-id's terug."""
    label = f"📝 Concept {draft['id']}\n{hike['name']} ({hike['country']})"
    if video is not None:
        label += f"\n{video_label or '🎬 Reel'}"
    elif draft["source"] == "own":
        label += "\nFoto: eigen foto"
    else:
        label += f"\nFoto ({draft['source']}): {draft.get('source_page') or draft.get('pexels_page', '')}"
        label += f"\nCredit: {draft.get('credit', '')}"
    data = {"chat_id": chat_id(), "caption": label[:1024]}
    if video is not None:
        with open(video, "rb") as f:
            photo_msg = _call("sendVideo", {**data, "supports_streaming": "true",
                                            "width": 1080, "height": 1920}, files={"video": f})
    elif draft.get("local_image"):
        with open(config.ROOT / draft["local_image"], "rb") as f:
            photo_msg = _call("sendPhoto", data, files={"photo": f})
    else:
        photo_msg = _call("sendPhoto", {**data, "photo": draft["image_url"]})
    text_id = send_text(f"{caption[:3700]}\n\n━━━━━━━━━━\n👇 Tik op je keuze "
                        f"(antwoord binnen een kwartier)\n\n{action_lines(draft)}")
    return [photo_msg["message_id"], text_id]


def send_manual_kit(video, caption, hike_name):
    """Stuurt de video als bestand (volle kwaliteit, zonder muziek) en de tekst om te kopiëren."""
    with open(video, "rb") as f:
        _call("sendDocument", {"chat_id": chat_id(), "caption": (
            f"📲 {hike_name}: Reel zonder muziek.\n"
            "1. Tik op het bestand → opslaan in je galerij\n"
            "2. Instagram → + → Reel → kies de video\n"
            "3. Kies een trending nummer (♪) en plak de tekst hieronder")[:1024]},
            files={"document": (f"reel-{hike_name[:30]}.mp4", f, "video/mp4")})
    send_text(caption)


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
    if not callback_id:  # kwam binnen als opdracht, niet als knop
        return
    try:
        _call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:200]})
    except RuntimeError:
        pass


def get_updates(offset):
    return _call("getUpdates", {
        "offset": offset, "timeout": 0,
        "allowed_updates": json.dumps(["message", "callback_query"]),
    })
