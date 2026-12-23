"""Hikes laden en de volgende kiezen.

Bronnen:
1. agent/hikes.json  – een startlijst met bekende hikes.
2. photos/<map>/      – jullie eigen hikes. Staat de mapnaam niet in hikes.json, dan wordt
   het een nieuwe hike. Optioneel bestand photos/<map>/info.txt met regels zoals:
       naam: Lünersee rondje
       land: Oostenrijk
       regio: Brandnertal, Vorarlberg
       niveau: makkelijk
       seizoen: juni tot oktober
       notities: Gedaan in augustus 2023, 's ochtends vroeg is het rustig.
"""
import json
import random

from . import config

COUNTRY_MAP = {"oostenrijk": "Austria", "zwitserland": "Switzerland",
               "österreich": "Austria", "schweiz": "Switzerland",
               "italië": "Italy", "italie": "Italy", "italia": "Italy",
               "slovenië": "Slovenia", "slovenie": "Slovenia", "slovenija": "Slovenia",
               "duitsland": "Germany", "frankrijk": "France"}
INFO_KEYS = {"naam": "name", "name": "name", "land": "country", "country": "country",
             "regio": "region", "region": "region", "niveau": "level", "level": "level",
             "seizoen": "season", "season": "season", "notities": "notes", "notes": "notes"}


def load_hikes():
    hikes = {h["id"]: h for h in json.loads(config.HIKES_FILE.read_text(encoding="utf-8"))}
    if config.PHOTOS_DIR.is_dir():
        for folder in sorted(p for p in config.PHOTOS_DIR.iterdir() if p.is_dir()):
            info = _read_info(folder / "info.txt")
            if folder.name in hikes:
                hikes[folder.name] = {**hikes[folder.name], **info, "own": True}
            else:
                hikes[folder.name] = {
                    "id": folder.name,
                    "name": info.get("name", folder.name.replace("-", " ").title()),
                    "country": info.get("country", "the Alps"),
                    "region": info.get("region", "the Alps"),
                    "level": info.get("level", "unknown (do not mention)"),
                    "season": info.get("season", "summer"),
                    "highlights": [],
                    "notes": info.get("notes"),
                    "pexels_queries": [info.get("name", folder.name.replace("-", " "))],
                    "own": True,
                }
    return list(hikes.values())


def _read_info(path):
    if not path.exists():
        return {}
    info = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            key = INFO_KEYS.get(key.strip().lower())
            if key and value.strip():
                info[key] = value.strip()
    if "country" in info:
        info["country"] = COUNTRY_MAP.get(info["country"].lower(), info["country"])
    return info


def by_id(hike_id):
    for hike in load_hikes():
        if hike["id"] == hike_id:
            return hike
    raise KeyError(hike_id)


def has_unused_own_photos(state, hike):
    from .photos import own_photo_files
    return any(str(p.relative_to(config.ROOT)) not in state["used_own_photos"]
               for p in own_photo_files(hike["id"]))


class NoPhotosLeft(RuntimeError):
    pass


def pick_next(state, exclude=()):
    from .photos import pexels_enabled
    hikes = [h for h in load_hikes() if h["id"] not in exclude]
    # Jullie eigen foto's krijgen voorrang: echte beleving werkt het best op Instagram.
    own = [h for h in hikes if has_unused_own_photos(state, h)]
    if own and (config.PREFER_OWN_PHOTOS or not pexels_enabled()):
        hikes = own
    elif not pexels_enabled():
        raise NoPhotosLeft("Alle eigen foto's zijn gebruikt. Zet nieuwe foto's in de map photos/ "
                           "op GitHub, dan ga ik verder.")
    used = state["used_hikes"]
    never_used = [h for h in hikes if h["id"] not in used]
    if never_used:
        last_country = None
        if used:
            try:
                last_country = by_id(used[-1])["country"]
            except KeyError:
                pass
        other = [h for h in never_used if h["country"] != last_country]
        return random.choice(other or never_used)

    def last_used(h):
        return max(i for i, x in enumerate(used) if x == h["id"])
    return min(hikes, key=last_used)


def mark_used(state, hike_id):
    state["used_hikes"].append(hike_id)
    state["used_hikes"] = state["used_hikes"][-500:]
