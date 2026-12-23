"""Zoekt een foto voor een hike.

Volgorde (aanpasbaar met PHOTO_SOURCES): eigen foto's, Wikimedia Commons, Pexels.
- Eigen foto's: photos/<hike-id>/*.jpg
- Wikimedia Commons: vrij gelicentieerde foto's (CC BY / CC BY-SA / CC0 / publiek
  domein), geen key nodig. Fotograaf + licentie komen in de caption.
- Pexels: alleen als PEXELS_API_KEY is ingevuld.
Alle foto's worden bijgesneden tot 4:5 (1080x1350) en in media/ gezet.
"""
import html
import io
import random
import re
import time

import requests

from . import config

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
IG_SIZE = (1080, 1350)  # 4:5, krijgt het meeste ruimte in de feed
USER_AGENT = ("AlpineHikeAgent/1.1 (Instagram hiking page; "
              "https://github.com/jorisd3680/alpine-hike-agent) python-requests")
FREE_LICENSES = ("cc0", "cc by", "cc-by", "public domain", "pd")

try:  # iPhone-foto's (HEIC) ondersteunen als pillow-heif geïnstalleerd is
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    IMAGE_EXT -= {".heic", ".heif"}


def sources():
    names = [s.strip().lower() for s in config.PHOTO_SOURCES.split(",") if s.strip()]
    if "pexels" in names and not (config.DRY_RUN or config.env("PEXELS_API_KEY")):
        names.remove("pexels")
    return names


def stock_enabled():
    """Is er een fotobron naast jullie eigen foto's?"""
    return any(s != "own" for s in sources())


# Oude naam, voor compatibiliteit
pexels_enabled = stock_enabled


def choose(state, hike, draft_id, tried=(), skip_own=False):
    """Geeft een dict met image_url, local_image, source, credit, ref terug (of None)."""
    for source in sources():
        if source == "own" and not skip_own:
            photo = _own_photo(state, hike, draft_id)
        elif source == "wikimedia":
            photo = _wikimedia_photo(state, hike, draft_id, tried)
        elif source == "pexels":
            photo = _pexels_photo(state, hike, tried)
        else:
            photo = None
        if photo:
            return photo
    return None


def own_photo_files(hike_id):
    folder = config.PHOTOS_DIR / hike_id
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)


# ---------- eigen foto's ----------

def people_photos():
    """Foto's waarop jullie zelf te zien zijn, uit photos/met-ons.txt (pad per regel,
    t.o.v. de map photos/). Geeft een set met paden zoals 'photos/<map>/<foto>.jpg'."""
    path = config.PHOTOS_DIR / "met-ons.txt"
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().replace("\\", "/")
        if line and not line.startswith("#"):
            out.add(line if line.startswith("photos/") else "photos/" + line)
    return out


def is_people_photo(path, people=None):
    people = people_photos() if people is None else people
    rel = str(path.relative_to(config.ROOT)) if hasattr(path, "relative_to") else str(path)
    return rel.replace("\\", "/") in people


def _own_photo(state, hike, draft_id):
    files = own_photo_files(hike["id"])
    rel = [str(p.relative_to(config.ROOT)) for p in files]
    unused = [p for p, r in zip(files, rel) if r not in state["used_own_photos"]]
    if not unused:
        return None
    people = people_photos()
    landscape = [p for p in unused if not is_people_photo(p, people)]
    with_us = [p for p in unused if is_people_photo(p, people)]
    # Meestal een landschapsfoto; jullie zelf af en toe (PEOPLE_SHARE, standaard 1 op 4).
    if with_us and (not landscape or random.random() < config.PEOPLE_SHARE):
        src = random.choice(with_us)
    else:
        src = random.choice(landscape)
    from PIL import Image
    with Image.open(src) as img:
        out = _save_for_instagram(img, draft_id)
    return {
        "source": "own",
        "ref": str(src.relative_to(config.ROOT)),
        "local_image": str(out.relative_to(config.ROOT)),
        "image_url": _public_url(out),
        "credit": None,
    }


def _save_for_instagram(img, draft_id):
    from PIL import Image, ImageOps

    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    out = config.MEDIA_DIR / f"{draft_id}.jpg"
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, IG_SIZE, Image.LANCZOS, centering=(0.5, 0.45))
    img.save(out, "JPEG", quality=90)
    return out


def _public_url(path):
    if not config.PUBLIC_MEDIA_BASE_URL:
        return None
    rel = path.relative_to(config.ROOT).as_posix()
    return f"{config.PUBLIC_MEDIA_BASE_URL.rstrip('/')}/{rel}"


def _queries(hike):
    return list(dict.fromkeys(hike.get("pexels_queries", []) + [
        hike["name"].split("(")[0].strip(),
        f"{hike['region'].split(',')[0]} mountains",
    ]))


# ---------- Wikimedia Commons ----------

class WikimediaBusy(RuntimeError):
    """Wikimedia vraagt om even te wachten (HTTP 429); volgende run opnieuw."""


def _wikimedia_photo(state, hike, draft_id, tried):
    exclude = set(state.setdefault("used_wikimedia", [])) | set(tried)
    for query in _queries(hike):
        items = _wikimedia_search(query)
        if not config.DRY_RUN:
            time.sleep(1)  # vriendelijk blijven voor Wikimedia
        for item in items:
            if item["title"] in exclude:
                continue
            try:
                data = _download(item["thumburl"])
                from PIL import Image
                with Image.open(io.BytesIO(data)) as img:
                    out = _save_for_instagram(img, draft_id)
            except WikimediaBusy:
                raise
            except Exception as exc:  # noqa: BLE001
                print(f"Wikimedia-foto overgeslagen ({item['title']}): {exc}")
                continue
            return {
                "source": "wikimedia",
                "ref": item["title"],
                "local_image": str(out.relative_to(config.ROOT)),
                "image_url": _public_url(out),
                "credit": f"{item['artist']}, {item['license']}, via Wikimedia Commons (bijgesneden)",
                "source_page": item["page"],
            }
    return None


def _wikimedia_search(query):
    """Geeft geschikte foto's terug: JPEG, groot genoeg, liggend/vierkant, vrije licentie."""
    if config.DRY_RUN:
        return [{
            "title": f"File:{query} {i}.jpg", "thumburl": "dry-run",
            "artist": "Dry Run", "license": "CC BY-SA 4.0",
            "page": "https://commons.wikimedia.org/wiki/File:dry.jpg",
        } for i in range(2)]
    resp = requests.get(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query", "format": "json", "formatversion": "2",
            "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": "6", "gsrlimit": "30",
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1920",  # standaardmaat van Wikimedia
            "iiextmetadatafilter": "Artist|LicenseShortName",
        },
        headers={"User-Agent": USER_AGENT}, timeout=30,
    )
    if resp.status_code == 429:
        raise WikimediaBusy("Wikimedia is even druk (te veel aanvragen)")
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", [])
    if isinstance(pages, dict):
        pages = list(pages.values())
    pages.sort(key=lambda p: p.get("index", 0))
    results = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        license_name = _clean(meta.get("LicenseShortName", {}).get("value", ""))
        width, height = info.get("width", 0), info.get("height", 0)
        if info.get("mime") != "image/jpeg" or width < 1080 or not height:
            continue
        if not 0.75 <= width / height <= 2.0:  # geen smalle panorama's of hoge strips
            continue
        if not license_name.lower().startswith(FREE_LICENSES):
            continue
        results.append({
            "title": page["title"],
            "thumburl": info.get("thumburl") or info.get("url"),
            "artist": _clean(meta.get("Artist", {}).get("value", "")) or "onbekende fotograaf",
            "license": license_name,
            "page": info.get("descriptionurl", ""),
        })
    return results


def _download(url):
    if config.DRY_RUN:
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1600, 1067), (80, 130, 180)).save(buf, "JPEG")
        return buf.getvalue()
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    if resp.status_code == 429:
        raise WikimediaBusy("Wikimedia is even druk (te veel aanvragen)")
    resp.raise_for_status()
    return resp.content


def _clean(value):
    text = html.unescape(re.sub(r"<[^>]+>", "", str(value)))
    return re.sub(r"\s+", " ", text).strip()[:80]


# ---------- Pexels ----------

def _pexels_photo(state, hike, tried):
    exclude = set(state["used_pexels_ids"]) | set(tried)
    for query in _queries(hike) + [f"{hike['country']} alps hiking"]:
        for photo in _pexels_search(query):
            if photo["id"] in exclude or photo["width"] < 1080:
                continue
            base = photo["src"]["original"].split("?")[0]
            return {
                "source": "pexels",
                "ref": photo["id"],
                "local_image": None,
                "image_url": f"{base}?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1350",
                "credit": f"{photo['photographer']} via Pexels",
                "source_page": photo["url"],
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
