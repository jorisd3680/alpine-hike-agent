"""Startpunt van de agent.

    python -m agent.main tick            # wat GitHub Actions elk kwartier draait
    python -m agent.main new             # direct een nieuw concept maken
    python -m agent.main refresh-token   # Instagram-token verlengen
"""
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from . import captions, config, hikes, instagram, photos, reels, state as st, telegram

HELP = """🏔 Alpine Hike Agent
Ik maak concepten voor Instagram en stuur ze hier ter goedkeuring.

Opdrachten onder elk concept (tik erop):
✅ Plaatsen – wordt geplaatst op het volgende posttijdstip ({hours})
🖼 Andere foto (bij een Reel: andere versie) · ✏️ Nieuwe tekst · ❌ Weg
Bij een Reel ook: 📲 Zelf plaatsen – je krijgt de video zonder muziek en de tekst,
om hem zelf in de app te plaatsen met een trending nummer.

Commando's:
/nieuw – maak meteen een nieuw foto-concept
/reel – maak meteen een Reel van jullie eigen foto's of filmpjes
/goedkeuren – plan alle wachtende concepten in één keer in
/postnu – plaats het oudste goedgekeurde concept nu
/status – overzicht"""


def local_now():
    return datetime.now(ZoneInfo(config.TIMEZONE))


# ---------------- concepten ----------------

def _wants_reel(state):
    if config.REEL_EVERY <= 0:
        return False
    return state.get("drafts_made", 0) % config.REEL_EVERY == config.REEL_EVERY - 1


def create_draft(state, exclude_hikes=(), kind=None):
    if kind == "reel" or (kind is None and _wants_reel(state)):
        try:
            draft = create_reel_draft(state)
        except Exception as exc:  # noqa: BLE001
            if kind == "reel":
                raise
            print(f"Reel lukte niet, dan een foto-post: {exc}")
            draft = None
        if draft:
            return draft
        if kind == "reel":
            telegram.send_text("🎬 Geen hike met genoeg eigen foto's of filmpjes voor een Reel.")
            return None
    return _create_photo_draft(state, exclude_hikes)


def create_reel_draft(state):
    """Maakt een Reel-concept van eigen materiaal. Geeft None als dat nergens kan."""
    options = [h for h in hikes.load_hikes() if reels.can_make(state, h)]
    if not options:
        return None
    # Hikes met ongebruikte filmpjes eerst, daarna de minst recent gebruikte.
    with_video = [h for h in options if reels.unused_videos(state, h)]
    pool = with_video or options
    used = state["used_hikes"]
    hike = min(pool, key=lambda h: max([i for i, x in enumerate(used) if x == h["id"]], default=-1))
    recipe = reels.choose(state, hike)
    if not recipe:
        return None
    draft_id = st.new_id()
    video = reels.render(recipe)  # meteen testen of de video lukt
    try:
        text = captions.generate(hike, state["recent_hooks"], own_photo=True, reel=True)
        draft = {
            "id": draft_id, "hike_id": hike["id"], "status": "pending", "kind": "reel",
            "created": st.now_iso(), "tried_pexels": [], "failures": 0,
            "source": "own", "ref": recipe["files"][0], "local_image": None,
            "image_url": None, "credit": None, "reel": recipe, "tried_reels": [recipe["files"]],
            **text,
        }
        reels.register(state, hike["id"], recipe)
        state["drafts"][draft_id] = draft
        state["recent_hooks"].append(captions.hook_of(draft["caption_en"]))
        state["drafts_made"] = state.get("drafts_made", 0) + 1
        hikes.mark_used(state, hike["id"])
        _send_safely(draft, hike, video=video)
    finally:
        reels.cleanup(video)
    return draft


def _create_photo_draft(state, exclude_hikes=()):
    hike = hikes.pick_next(state, exclude=exclude_hikes)
    draft_id = st.new_id()
    photo = photos.choose(state, hike, draft_id)
    if not photo:
        # Geen bruikbare foto: probeer een andere hike.
        if len(exclude_hikes) < 5 and photos.pexels_enabled():
            return _create_photo_draft(state, tuple(exclude_hikes) + (hike["id"],))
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
    state["drafts_made"] = state.get("drafts_made", 0) + 1
    hikes.mark_used(state, hike["id"])
    _send_safely(draft, hike)
    return draft


def _send_safely(draft, hike, video=None):
    """Verstuurt het concept; lukt dat niet, dan probeert de volgende run het opnieuw."""
    try:
        _send(draft, hike, video=video)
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


def _send(draft, hike, video=None):
    caption = captions.assemble(draft, hike)
    if draft.get("kind") == "reel":
        own_video = video is None
        video = video or reels.render(draft["reel"])
        try:
            draft["telegram_messages"] = telegram.send_draft(
                draft, caption, hike, video=video, video_label=reels.label(draft["reel"]))
        finally:
            if own_video:
                reels.cleanup(video)
    else:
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


def change_reel(state, draft):
    hike = hikes.by_id(draft["hike_id"])
    tried = draft.setdefault("tried_reels", [])
    recipe = None
    for _ in range(5):
        recipe = reels.choose(state, hike, tried=[f for t in tried for f in t])
        if recipe and recipe["files"] not in tried:
            break
        recipe = None
    if not recipe:
        telegram.send_text(f"Geen andere Reel mogelijk voor {hike['name']}.")
        return
    video = reels.render(recipe)
    try:
        draft["reel"] = recipe
        draft["ref"] = recipe["files"][0]
        tried.append(recipe["files"])
        reels.register(state, hike["id"], recipe)
        _retire_messages(draft, "🎬 Nieuwe versie van de Reel:")
        _send(draft, hike, video=video)
    finally:
        reels.cleanup(video)


def send_manual(state, draft):
    """Reel naar je gsm sturen om zelf te plaatsen met een trending nummer."""
    hike = hikes.by_id(draft["hike_id"])
    video = reels.render(draft["reel"], with_music=False)
    try:
        telegram.send_manual_kit(video, captions.assemble(draft, hike), hike["name"])
    finally:
        reels.cleanup(video)
    draft["status"] = "manual"
    draft["published"] = st.now_iso()
    _retire_messages(draft, f"📲 {hike['name']}: video en tekst staan hierboven. "
                            "De agent plaatst deze Reel dus niet zelf.")


def change_photo(state, draft):
    if draft.get("kind") == "reel":
        return change_reel(state, draft)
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
    draft.update(captions.generate(hike, state["recent_hooks"], own_photo=draft["source"] == "own",
                                   reel=draft.get("kind") == "reel"))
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
        if draft.get("kind") == "reel":
            link = _publish_reel(draft, hike)
            if link is None:  # Instagram is de video nog aan het verwerken
                return True
        else:
            link = instagram.publish(draft["image_url"], captions.assemble(draft, hike))
    except Exception as exc:  # noqa: BLE001
        draft.pop("ig_container", None)
        draft["failures"] = draft.get("failures", 0) + 1
        draft["status"] = "failed" if draft["failures"] >= 3 else "approved"
        telegram.send_text(f"⚠️ Plaatsen van {hike['name']} mislukt "
                           f"(poging {draft['failures']}/3):\n{exc}")
        return False
    _mark_published(draft, hike, link, reason)
    return True


def _mark_published(draft, hike, link, reason=""):
    draft.pop("ig_container", None)
    draft["status"] = "published"
    draft["published"] = st.now_iso()
    draft["permalink"] = link
    soort = "Reel" if draft.get("kind") == "reel" else "post"
    telegram.send_text(f"🎉 {soort.capitalize()} geplaatst{reason}: {hike['name']}\n{link}")


def _publish_reel(draft, hike):
    """Uploadt de Reel. Geeft de link terug, of None als Instagram nog bezig is."""
    if draft.get("ig_container"):
        return instagram.finish_reel(draft["ig_container"])
    video = reels.render(draft["reel"])
    try:
        container = instagram.upload_reel(video, captions.assemble(draft, hike))
    finally:
        reels.cleanup(video)
    draft["ig_container"] = container
    draft["status"] = "processing"
    return instagram.finish_reel(container, wait_seconds=120)


def finish_processing(state):
    """Reels die Instagram in een vorige run nog aan het verwerken was, afronden."""
    for draft in st.drafts_with(state, "processing"):
        hike = hikes.by_id(draft["hike_id"])
        try:
            link = instagram.finish_reel(draft["ig_container"])
        except Exception as exc:  # noqa: BLE001
            draft.pop("ig_container", None)
            draft["failures"] = draft.get("failures", 0) + 1
            draft["status"] = "failed" if draft["failures"] >= 3 else "approved"
            telegram.send_text(f"⚠️ Reel {hike['name']} plaatsen mislukt "
                               f"(poging {draft['failures']}/3):\n{exc}")
            continue
        if link:
            _mark_published(draft, hike, link)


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
    print(f"Telegram: {len(updates)} update(s): "
          + ", ".join(next((k for k in u if k != "update_id"), "?") for u in updates))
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


COMMAND_ACTIONS = {"plaats": "approve", "weg": "reject", "foto": "photo",
                   "tekst": "text", "zelf": "manual"}


def handle_draft_command(state, cmd):
    """/plaats_20261230_f61b50 en dergelijke. Geeft False als het iets anders is."""
    word, _, key = cmd.lstrip("/").partition("_")
    action = COMMAND_ACTIONS.get(word)
    if not action or not key:
        return False
    draft_id = key.replace("_", "-")
    draft = state["drafts"].get(draft_id)
    if not draft or draft["status"] != "pending":
        telegram.send_text("Dit concept is al afgehandeld.")
    else:
        handle_button(state, {"id": None, "data": f"{action}:{draft_id}"})
    return True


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
    elif action == "manual" and draft.get("kind") == "reel":
        telegram.answer_callback(cq["id"], "Video klaarmaken…")
        send_manual(state, draft)


def approve_all(state):
    """Alle wachtende concepten in één keer inplannen (reserve als knoppen haperen)."""
    pending = st.drafts_with(state, "pending")
    if not pending:
        telegram.send_text("Er staat niets te wachten.")
        return
    names = []
    for draft in pending:
        hike = hikes.by_id(draft["hike_id"])
        draft["status"] = "approved"
        names.append(hike["name"])
        try:
            _retire_messages(draft, f"✅ {hike['name']} staat ingepland.")
        except Exception:  # noqa: BLE001
            pass
    telegram.send_text("✅ Ingepland: " + ", ".join(names) + "\nVolgende posttijden: "
                       + ", ".join(f"{h}:00" for h in config.POST_HOURS) + ".")


def handle_command(state, text):
    cmd = text.split()[0] if text else ""
    if handle_draft_command(state, cmd):
        return
    if cmd in ("/nieuw", "/new"):
        create_draft(state, kind="photo")
    elif cmd == "/reel":
        create_draft(state, kind="reel")
    elif cmd in ("/goedkeuren", "/ok", "/alles"):
        approve_all(state)
    elif cmd in ("/postnu", "/postnow"):
        if not publish_one(state, " (handmatig)"):
            telegram.send_text("Er staat niets goedgekeurd om te plaatsen.")
    elif cmd == "/status":
        d = state["drafts"].values()
        count = {s: sum(1 for x in d if x["status"] == s)
                 for s in ("pending", "approved", "processing", "published", "failed")}
        count["approved"] += count["processing"]
        last = st.drafts_with(state, "published")
        telegram.send_text(
            f"📊 Wachtend op jou: {count['pending']}\nIngepland: {count['approved']}\n"
            f"Geplaatst: {count['published']}\nMislukt: {count['failed']}\n"
            + (f"Laatste post: {last[-1].get('permalink')}" if last else ""))
        for draft in st.drafts_with(state, "pending"):
            telegram.send_text(f"⏳ {hikes.by_id(draft['hike_id'])['name']}\n\n"
                               + telegram.action_lines(draft))
    else:
        telegram.send_text(HELP.format(hours=", ".join(f"{h}:00" for h in config.POST_HOURS)))


# ---------------- commando's ----------------

def tick():
    state = st.load()
    try:
        handle_updates(state)
        resend_unsent(state)
        finish_processing(state)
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
    elif cmd in ("new", "reel"):
        state = st.load()
        try:
            create_draft(state, kind="reel" if cmd == "reel" else None)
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
