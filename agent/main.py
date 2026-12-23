"""Startpunt van de agent.

    python -m agent.main tick            # wat GitHub Actions elk kwartier draait
    python -m agent.main new             # direct een nieuw concept maken
    python -m agent.main refresh-token   # Instagram-token verlengen
"""
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from . import captions, config, hikes, instagram, photos, state as st, telegram

HELP = """🏔 Alpine Hike Agent
Ik maak concepten voor Instagram en stuur ze hier ter goedkeuring.

Knoppen onder elk concept:
✅ Plaatsen – wordt geplaatst op het volgende posttijdstip ({hours})
🖼 Andere foto · ✏️ Nieuwe tekst · ❌ Weg

Commando's:
/nieuw – maak meteen een nieuw concept
/postnu – plaats het oudste goedgekeurde concept nu
/status – overzicht"""


def local_now():
    return datetime.now(ZoneInfo(config.TIMEZONE))


# ---------------- concepten ----------------

def create_draft(state, exclude_hikes=()):
    hike = hikes.pick_next(state, exclude=exclude_hikes)
    draft_id = st.new_id()
    photo = photos.choose(state, hike, draft_id)
    if not photo:
        # Geen bruikbare foto: probeer een andere hike.
        if len(exclude_hikes) < 5 and photos.pexels_enabled():
            return create_draft(state, tuple(exclude_hikes) + (hike["id"],))
        raise RuntimeError("Geen foto gevonden voor meerdere hikes.")
    try:
        text = captions.generate(hike, state["recent_hooks"], own_photo=photo["source"] == "own")
    except Exception:
        _delete_media(photo)  # geen losse foto achterlaten
        raise
    draft = {
        "id": draft_id, "hike_id": hike["id"], "status": "pending",
        "created": st.now_iso(), "tried_pexels": [], "failures": 0,
        **photo, **text,
    }
    _register_photo(state, draft)
    state["drafts"][draft_id] = draft
    state["recent_hooks"].append(captions.hook_of(draft["caption_en"]))
    hikes.mark_used(state, hike["id"])
    _send_safely(draft, hike)
    return draft


def _send_safely(draft, hike):
    """Verstuurt het concept; lukt dat niet, dan probeert de volgende run het opnieuw."""
    try:
        _send(draft, hike)
        draft.pop("send_failures", None)
    except Exception as exc:  # noqa: BLE001
        draft["send_failures"] = draft.get("send_failures", 0) + 1
        print(f"Versturen van concept {draft['id']} mislukt: {exc}")
        if draft["send_failures"] == 3:
            telegram.send_text(f"⚠️ Concept {hike['name']} kon 3 keer niet verstuurd worden: {exc}")


def resend_unsent(state):
    """Concepten die door een storing niet (volledig) op Telegram kwamen, opnieuw sturen."""
    for draft in st.drafts_with(state, "pending"):
        msgs = draft.get("telegram_messages") or []
        if len(msgs) < 2 and draft.get("send_failures", 0) < 6:
            _send_safely(draft, hikes.by_id(draft["hike_id"]))


def _register_photo(state, draft):
    draft.setdefault("tried_pexels", []).append(draft["ref"])
    if draft["source"] == "pexels":
        state["used_pexels_ids"].append(draft["ref"])
    elif draft["source"] == "wikimedia":
        state.setdefault("used_wikimedia", []).append(draft["ref"])
    else:
        state["used_own_photos"].append(draft["ref"])


def _send(draft, hike):
    caption = captions.assemble(draft, hike)
    draft["telegram_messages"] = telegram.send_draft(draft, caption, hike)


def _retire_messages(draft, note=None):
    msgs = draft.get("telegram_messages") or []
    if msgs:
        telegram.remove_buttons(msgs[-1], note)
    elif note:
        telegram.send_text(note)


def _delete_media(draft):
    if draft.get("local_image"):
        path = config.ROOT / draft["local_image"]
        if path.exists():
            path.unlink()


def change_photo(state, draft):
    hike = hikes.by_id(draft["hike_id"])
    new = photos.choose(state, hike, draft["id"] + "b" + str(len(draft["tried_pexels"])),
                        tried=draft.get("tried_pexels", []))
    if not new:
        telegram.send_text(f"Geen andere foto gevonden voor {hike['name']}.")
        return
    _delete_media(draft)
    draft.update({k: None for k in ("credit", "pexels_page", "source_page", "local_image")})
    draft.update(new)
    _register_photo(state, draft)
    _retire_messages(draft, "🖼 Nieuwe foto gekozen:")
    _send(draft, hike)


def change_text(state, draft):
    hike = hikes.by_id(draft["hike_id"])
    draft.update(captions.generate(hike, state["recent_hooks"], own_photo=draft["source"] == "own"))
    state["recent_hooks"].append(captions.hook_of(draft["caption_en"]))
    _retire_messages(draft, "✏️ Nieuwe tekst geschreven:")
    _send(draft, hike)


# ---------------- publiceren ----------------

def publish_one(state, reason=""):
    approved = st.drafts_with(state, "approved")
    if not approved:
        return False
    draft = approved[0]
    hike = hikes.by_id(draft["hike_id"])
    try:
        link = instagram.publish(draft["image_url"], captions.assemble(draft, hike))
    except Exception as exc:  # noqa: BLE001
        draft["failures"] = draft.get("failures", 0) + 1
        if draft["failures"] >= 3:
            draft["status"] = "failed"
        telegram.send_text(f"⚠️ Plaatsen van {hike['name']} mislukt "
                           f"(poging {draft['failures']}/3):\n{exc}")
        return False
    draft["status"] = "published"
    draft["published"] = st.now_iso()
    draft["permalink"] = link
    telegram.send_text(f"🎉 Geplaatst{reason}: {hike['name']}\n{link}")
    return True


def current_slot(now=None):
    """Het laatste posttijdstip dat al voorbij is, als het minder dan 4 uur geleden is.

    GitHub start geplande runs niet altijd stipt; zo wordt een post van 19:00 ook
    nog geplaatst als de eerstvolgende run pas om 20:30 komt. Te laat (bv. 's nachts)
    wordt overgeslagen: dan wacht de post op het volgende tijdstip.
    """
    from datetime import timedelta
    now = now or local_now()
    candidates = []
    for day in (now - timedelta(days=1), now):
        for hour in config.POST_HOURS:
            slot = day.replace(hour=hour, minute=0, second=0, microsecond=0)
            if slot <= now:
                candidates.append(slot)
    if not candidates:
        return None
    latest = max(candidates)
    if now - latest > timedelta(hours=4):
        return None
    return latest.strftime("%Y-%m-%d-%H")


def maybe_publish_slot(state):
    slot = current_slot()
    if not slot or state["last_publish_slot"] == slot:
        return
    if st.drafts_with(state, "approved"):
        state["last_publish_slot"] = slot
        publish_one(state)


def maybe_generate(state):
    hour = local_now().hour
    if not (config.GENERATE_FROM <= hour < config.GENERATE_TO):
        return
    if len(st.drafts_with(state, "pending", "approved")) < config.DRAFT_BUFFER:
        try:
            create_draft(state)  # max één per run, zodat je niet overspoeld wordt
        except photos.WikimediaBusy as exc:
            print(f"{exc}; volgende run opnieuw.")  # tijdelijk, geen melding nodig
        except hikes.NoPhotosLeft as exc:
            today = local_now().strftime("%Y-%m-%d")
            if state.get("no_photos_notified") != today:  # hooguit één melding per dag
                state["no_photos_notified"] = today
                telegram.send_text(f"📷 {exc}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            slot = local_now().strftime("%Y-%m-%d") + str(local_now().hour // 3)
            if state.get("generate_error_notified") != slot:  # hooguit één melding per 3 uur
                state["generate_error_notified"] = slot
                telegram.send_text(f"⚠️ Nieuw concept maken mislukt, ik probeer het later opnieuw:\n{exc}"[:1000])


# ---------------- Telegram-input ----------------

def handle_updates(state):
    updates = telegram.get_updates(state["telegram_offset"])
    me = telegram.chat_id()
    for upd in updates:
        state["telegram_offset"] = upd["update_id"] + 1
        try:
            if "callback_query" in upd:
                cq = upd["callback_query"]
                if str(cq["message"]["chat"]["id"]) != me:
                    continue
                handle_button(state, cq)
            elif "message" in upd:
                msg = upd["message"]
                if str(msg["chat"]["id"]) != me:
                    continue
                handle_command(state, msg.get("text", "").strip().lower())
        except Exception as exc:  # noqa: BLE001
            telegram.send_text(f"⚠️ Fout bij verwerken: {exc}")
            traceback.print_exc()


def handle_button(state, cq):
    action, _, draft_id = cq.get("data", "").partition(":")
    draft = state["drafts"].get(draft_id)
    if not draft or draft["status"] != "pending":
        telegram.answer_callback(cq["id"], "Dit concept is al afgehandeld.")
        return
    hike = hikes.by_id(draft["hike_id"])
    if action == "approve":
        draft["status"] = "approved"
        telegram.answer_callback(cq["id"], "Ingepland ✅")
        _retire_messages(draft, f"✅ {hike['name']} staat ingepland. Volgende posttijden: "
                                f"{', '.join(f'{h}:00' for h in config.POST_HOURS)}.")
    elif action == "reject":
        draft["status"] = "rejected"
        _delete_media(draft)
        telegram.answer_callback(cq["id"], "Verwijderd")
        _retire_messages(draft, f"❌ {hike['name']} verwijderd. Ik maak straks een nieuw concept.")
    elif action == "photo":
        telegram.answer_callback(cq["id"], "Andere foto zoeken…")
        change_photo(state, draft)
    elif action == "text":
        telegram.answer_callback(cq["id"], "Nieuwe tekst schrijven…")
        change_text(state, draft)


def handle_command(state, text):
    cmd = text.split()[0] if text else ""
    if cmd in ("/nieuw", "/new"):
        create_draft(state)
    elif cmd in ("/postnu", "/postnow"):
        if not publish_one(state, " (handmatig)"):
            telegram.send_text("Er staat niets goedgekeurd om te plaatsen.")
    elif cmd == "/status":
        d = state["drafts"].values()
        count = {s: sum(1 for x in d if x["status"] == s)
                 for s in ("pending", "approved", "published", "failed")}
        last = st.drafts_with(state, "published")
        telegram.send_text(
            f"📊 Wachtend op jou: {count['pending']}\nIngepland: {count['approved']}\n"
            f"Geplaatst: {count['published']}\nMislukt: {count['failed']}\n"
            + (f"Laatste post: {last[-1].get('permalink')}" if last else ""))
    else:
        telegram.send_text(HELP.format(hours=", ".join(f"{h}:00" for h in config.POST_HOURS)))


# ---------------- commando's ----------------

def tick():
    state = st.load()
    try:
        handle_updates(state)
        resend_unsent(state)
        maybe_publish_slot(state)
        maybe_generate(state)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        try:
            telegram.send_text(f"⚠️ Agent-fout: {exc}"[:1000])
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        st.save(state)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    if cmd == "tick":
        tick()
    elif cmd == "new":
        state = st.load()
        try:
            create_draft(state)
        finally:
            st.save(state)
    elif cmd == "check":
        print(f"Instagram OK: @{instagram.check_token()}")
        telegram.send_text("✅ Verbinding met Telegram werkt. Instagram-account: @"
                           + instagram.check_token())
    elif cmd == "refresh-token":
        token = instagram.refresh_token()
        if token is None:
            print("Unified Login-token: verlengen niet nodig.")
            return
        print(f"::add-mask::{token}")
        out = sys.argv[2] if len(sys.argv) > 2 else "new_token.txt"
        with open(out, "w") as f:
            f.write(token)
        print("Nieuwe token opgeslagen.")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
