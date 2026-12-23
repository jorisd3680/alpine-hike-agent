"""Instellingen. Alles is aan te passen via environment variables
(GitHub: Settings > Secrets and variables > Actions)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
STATE_FILE = DATA_DIR / "state.json"
HIKES_FILE = ROOT / "agent" / "hikes.json"
PHOTOS_DIR = ROOT / "photos"   # eigen foto's: photos/<hike-id>/*.jpg
MEDIA_DIR = ROOT / "media"     # bijgesneden eigen foto's die Instagram ophaalt


def env(name, default=None):
    value = os.environ.get(name)
    if value is not None:
        value = value.strip()  # meegekopieerde spaties/Enters weghalen
    return value if value not in (None, "") else default


def secret(name):
    value = env(name)
    if not value and not DRY_RUN:
        raise RuntimeError(f"Ontbrekende secret: {name}")
    return value or f"dry-{name.lower()}"


DRY_RUN = env("DRY_RUN", "0") == "1"

TIMEZONE = env("TIMEZONE", "Europe/Brussels")
# Uren (lokale tijd) waarop goedgekeurde posts geplaatst worden.
POST_HOURS = [int(h) for h in env("POST_HOURS", "8,19").split(",")]
# Uren waarin nieuwe concepten gemaakt en naar Telegram gestuurd mogen worden.
GENERATE_FROM, GENERATE_TO = (int(h) for h in env("GENERATE_HOURS", "9-21").split("-"))
# Hoeveel concepten (wachtend + goedgekeurd) er klaar moeten staan.
DRAFT_BUFFER = int(env("DRAFT_BUFFER", "3"))
# Instagram staat sinds eind 2025 maximaal 5 hashtags per post toe.
MAX_HASHTAGS = int(env("MAX_HASHTAGS", "5"))
PREFER_OWN_PHOTOS = env("PREFER_OWN_PHOTOS", "true").lower() == "true"
# Fotobronnen in volgorde van voorkeur: own, wikimedia, pexels
PHOTO_SOURCES = env("PHOTO_SOURCES", "own,wikimedia,pexels")

CLAUDE_MODEL = env("CLAUDE_MODEL", "claude-sonnet-5-5")
# Unified Login (nieuwe apps): graph.facebook.com. Oude Instagram Login-apps: graph.instagram.com
IG_API_HOST = env("IG_API_HOST", "graph.facebook.com")
IG_GRAPH_VERSION = env("IG_GRAPH_VERSION", "v26.0")

# Publieke basis-URL waar Instagram de map media/ kan downloaden.
# Op GitHub Actions wordt die automatisch afgeleid van de (publieke) repo.
_repo = env("GITHUB_REPOSITORY")
_branch = env("GITHUB_REF_NAME", "main")
PUBLIC_MEDIA_BASE_URL = env(
    "PUBLIC_MEDIA_BASE_URL",
    f"https://raw.githubusercontent.com/{_repo}/{_branch}" if _repo else None,
)

# ---------- Reels ----------
# Ongeveer elk zoveelste concept wordt een Reel (0 = nooit Reels). 7 = ca. 2 per week bij 2 posts per dag.
REEL_EVERY = int(env("REEL_EVERY", "7"))
# Minimaal aantal eigen foto's voor een diashow-Reel.
REEL_MIN_PHOTOS = int(env("REEL_MIN_PHOTOS", "5"))
# Eigen filmpjes worden ingekort tot dit aantal seconden.
REEL_MAX_SECONDS = float(env("REEL_MAX_SECONDS", "30"))
# "mute" = geluid van eigen filmpjes weglaten (aanrader: geen gesprekken of wind),
# "keep" = origineel geluid behouden.
REEL_AUDIO = env("REEL_AUDIO", "mute").lower()
# Muziek uit de map music/ onder de Reels zetten: "on" of "off".
REEL_MUSIC = env("REEL_MUSIC", "on").lower()
# Volume van die muziek (1.0 = origineel).
REEL_MUSIC_VOLUME = float(env("REEL_MUSIC_VOLUME", "0.8"))
# Foto's van jullie zelf (lijst in photos/met-ons.txt):
# hoe vaak een gewone post zo'n foto mag zijn (0.25 = ongeveer 1 op 4) ...
PEOPLE_SHARE = float(env("PEOPLE_SHARE", "0.25"))
# ... en hoeveel er hooguit in één diashow-Reel mogen.
REEL_MAX_PEOPLE = int(env("REEL_MAX_PEOPLE", "1"))
