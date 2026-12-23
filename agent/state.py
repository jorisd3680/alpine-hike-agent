"""Bewaart de toestand van de agent in data/state.json (wordt door GitHub Actions gecommit)."""
import json
import uuid
from datetime import datetime, timezone

from . import config

DEFAULT = {
    "telegram_offset": 0,
    "drafts": {},
    "used_hikes": [],
    "used_pexels_ids": [],
    "used_own_photos": [],
    "used_wikimedia": [],
    "recent_hooks": [],
    "last_publish_slot": None,
}


def load():
    if config.STATE_FILE.exists():
        data = json.loads(config.STATE_FILE.read_text(encoding="utf-8"))
    else:
        data = {}
    for key, value in DEFAULT.items():
        data.setdefault(key, json.loads(json.dumps(value)))
    return data


def save(state):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _prune(state)
    config.STATE_FILE.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def new_id():
    return datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6]


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def drafts_with(state, *statuses):
    items = [d for d in state["drafts"].values() if d["status"] in statuses]
    return sorted(items, key=lambda d: d["created"])


def _prune(state):
    """Houd het bestand klein: oude afgewezen concepten weg, lijsten begrenzen."""
    drafts = state["drafts"]
    done = sorted(
        (d for d in drafts.values() if d["status"] in ("rejected", "published", "manual")),
        key=lambda d: d["created"],
    )
    for d in done[:-100]:
        drafts.pop(d["id"], None)
    state["used_pexels_ids"] = state["used_pexels_ids"][-1000:]
    state["used_wikimedia"] = state["used_wikimedia"][-1000:]
    state["recent_hooks"] = state["recent_hooks"][-10:]
