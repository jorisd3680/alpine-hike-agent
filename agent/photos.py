"""Zoekt een foto voor een hike: eerst je eigen foto's, anders Pexels."""
import random

import requests

from . import config

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}

try:  # iPhone-foto's (HEIC) ondersteunen als pillow-heif geïnstalleerd is
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    IMAGE_EXT -= {".heic", ".heif"}


def own_photo_files(hike_id):
    folder = config.PHOTOS_DIR / hike_id
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)
# Instagram accepteert feedfoto's tussen 4:5 (staand) en 1.91:1. 4:5 valt het meest op.
IG_SIZE = (1080, 1350)


def choose(state, hike, draft_id, tried_pexels=(), skip_own=False):
    """Geeft een dict met image_url, local_image, source, credit, ref terug (of None)."""
    if config.PREFER_OWN_PHOTOS and not skip_own:
        own = _own_photo(state, hike, draft_id)
        if own:
            return own
    return _pexels_photo(state, hike, tried_pexels)


# ---------- eigen foto's ----------

def _own_photo(state, hike, draft_id):
    files = own_photo_files(hike["id"])
    rel = [str(p.relative_to(config.ROOT)) for p in files]
    unused = [p for p, r in zip(files, rel) if r not in state["used_own_photos"]]
    if not unused:
        return None
    src = random.choice(unused)
    out = _prepare_for_instagram(src, draft_id)
    return {
        "source": "own",
        "ref": str(src.relative_to(config.ROOT)),
        "local_image": str(out.relative_to(config.ROOT)),
        "image_url": _public_url(out),
        "credit": None,
    }


def _prepare_for_instagram(src, draft_id):
    from PIL import Image, ImageOps

    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    out = config.MEDIA_DIR / f"{draft_id}.jpg"
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img = ImageOps.fit(img, IG_SIZE, Image.LANCZOS, centering=(0.5, 0.45))
        img.save(out, "JPEG", quality=90)
    return out


def _public_url(path):
    if not config.PUBLIC_MEDIA_BASE_URL:
        return None
    rel = path.relative_to(config.ROOT).as_posix()
    return f"{config.PUBLIC_MEDIA_BASE_URL.rstrip('/')}/{rel}"


# ---------- Pexels ----------

def pexels_enabled():
    return config.DRY_RUN or bool(config.env("PEXELS_API_KEY"))


def _pexels_photo(state, hike, tried):
    if not pexels_enabled():
        return None  # zonder Pexels-key: alleen eigen foto's
    exclude = set(state["used_pexels_ids"]) | set(tried)
    queries = hike.get("pexels_queries", []) + [
        hike["name"],
        f"{hike['region'].split(',')[0]} mountains",
        f"{hike['country']} alps hiking",
    ]
    for query in queries:
        for photo in _pexels_search(query):
            if photo["id"] in exclude:
                continue
            if photo["width"] < 1080:
                continue
            base = photo["src"]["original"].split("?")[0]
            return {
                "source": "pexels",
                "ref": photo["id"],
                "local_image": None,
                # Pexels laat bijsnijden via URL-parameters: exact 4:5 voor Instagram.
                "image_url": f"{base}?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1350",
                "credit": f"{photo['photographer']} via Pexels",
                "pexels_page": photo["url"],
            }
    return None


def _pexels_search(query):
    if config.DRY_RUN:
        n = abs(hash(query)) % 100000
        return [{
            "id": n + i, "width": 4000, "height": 6000, "photographer": "Dry Run",
            "url": f"https://www.pexels.com/photo/{n + i}/",
            "src": {"original": f"https://images.pexels.com/photos/{n + i}/x.jpeg"},
        } for i in range(3)]
    resp = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": config.secret("PEXELS_API_KEY")},
        params={"query": query, "per_page": 30, "orientation": "portrait"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("photos", [])
