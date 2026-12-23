"""Maakt Reels (staande video's van 1080x1920) uit jullie eigen materiaal.

Twee soorten:
- "video":  een eigen filmpje uit photos/<hike-id>/*.mp4 (of .mov), ingekort tot
            REEL_MAX_SECONDS. Liggende video's krijgen een vage achtergrond.
- "slides": een diashow van 5-7 eigen foto's met een rustige zoom en zachte overgangen.

De video wordt niet in de repo bewaard (dat zou hem snel groot maken): het "recept"
(welke bestanden, welke volgorde) staat in het concept, en de agent maakt de video
opnieuw wanneer hij nodig is. Zo blijft alles gratis en klein.
"""
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config

VIDEO_EXT = {".mp4", ".mov", ".m4v"}
MUSIC_EXT = {".mp3", ".m4a", ".aac", ".wav", ".ogg"}
W, H = 1080, 1920
FPS = 30
SLIDE_SECONDS = 3.0
FADE = 0.6


class ReelError(RuntimeError):
    pass


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:  # meegeleverde ffmpeg (pip install imageio-ffmpeg)
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise ReelError("ffmpeg niet gevonden (installeer imageio-ffmpeg)") from exc


def own_video_files(hike_id):
    folder = config.PHOTOS_DIR / hike_id
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in VIDEO_EXT)


def _rel(path):
    return str(Path(path).relative_to(config.ROOT))


def unused_videos(state, hike):
    used = set(state.setdefault("used_own_videos", []))
    return [p for p in own_video_files(hike["id"]) if _rel(p) not in used]


def can_make(state, hike):
    from .photos import own_photo_files
    if unused_videos(state, hike):
        return True
    from .photos import is_people_photo, people_photos
    people = people_photos()
    files = own_photo_files(hike["id"])
    landscape = [p for p in files if not is_people_photo(p, people)]
    enough = len(landscape) + min(len(files) - len(landscape), 1) >= config.REEL_MIN_PHOTOS
    return enough and hike["id"] not in state.setdefault("used_slide_reels", [])


def music_files():
    """Muziek uit de map music/, en ook losse muziekbestanden in de hoofdmap van de repo."""
    found = []
    for folder in (config.ROOT / "music", config.ROOT):
        if folder.is_dir():
            found += [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MUSIC_EXT]
    return sorted(found)


def pick_music(state):
    """Kiest een muziekje uit music/, zo dat hetzelfde nummer niet steeds terugkomt."""
    files = music_files()
    if not files or config.REEL_MUSIC == "off":
        return None
    recent = state.setdefault("recent_music", [])
    fresh = [p for p in files if _rel(p) not in recent] or files
    choice = _rel(random.choice(fresh))
    recent.append(choice)
    state["recent_music"] = recent[-max(1, len(files) // 2):]
    return choice


def choose(state, hike, tried=()):
    """Kiest een recept voor een Reel, of None als dat voor deze hike niet kan."""
    recipe = _choose_files(state, hike, tried)
    if recipe:
        recipe["music"] = pick_music(state)
    return recipe


def _choose_files(state, hike, tried=()):
    from .photos import own_photo_files
    videos = [p for p in unused_videos(state, hike) if _rel(p) not in tried]
    if videos:
        src = random.choice(videos)
        return {"type": "video", "files": [_rel(src)]}
    from .photos import is_people_photo, people_photos
    photos = own_photo_files(hike["id"])
    people = people_photos()
    landscape = [p for p in photos if not is_people_photo(p, people)]
    with_us = [p for p in photos if is_people_photo(p, people)]
    if len(landscape) + min(len(with_us), 1) < config.REEL_MIN_PHOTOS:
        return None
    # Vooral landschap; hooguit REEL_MAX_PEOPLE foto('s) van jullie, nooit als eerste beeld.
    n_us = min(len(with_us), config.REEL_MAX_PEOPLE)
    n_land = min(len(landscape), random.randint(5, 7) - n_us)
    picks = random.sample(landscape, n_land)
    random.shuffle(picks)
    for p in random.sample(with_us, n_us):
        picks.insert(random.randint(1, len(picks)), p)
    recipe = {"type": "slides", "files": [_rel(p) for p in picks]}
    if recipe["files"] != list(tried):
        return recipe
    return None


def register(state, hike_id, recipe):
    if recipe["type"] == "video":
        state.setdefault("used_own_videos", []).extend(recipe["files"])
    else:
        lst = state.setdefault("used_slide_reels", [])
        if hike_id not in lst:
            lst.append(hike_id)


def label(recipe):
    if recipe["type"] == "video":
        text = f"🎬 Reel van eigen filmpje: {Path(recipe['files'][0]).name}"
    else:
        text = f"🎬 Diashow-Reel van {len(recipe['files'])} eigen foto's"
    if recipe.get("music"):
        text += f"\n🎵 Muziek: {Path(recipe['music']).stem}"
    else:
        text += "\n🔇 Zonder muziek"
    return text


def _music_path(recipe, with_music):
    if not with_music or not recipe.get("music"):
        return None
    path = config.ROOT / recipe["music"]
    if not path.exists():
        print(f"Muziek {recipe['music']} niet meer gevonden; Reel zonder muziek.")
        return None
    return path


def render(recipe, out_path=None, with_music=True):
    """Maakt de video en geeft het pad terug (tijdelijk bestand).
    with_music=False: zonder muziek, om zelf in de app een trending nummer te kiezen."""
    out = Path(out_path or tempfile.mkdtemp(prefix="reel-"))
    if out.suffix != ".mp4":
        out = out / "reel.mp4"
    if config.DRY_RUN and not shutil.which("ffmpeg"):
        out.write_bytes(b"dry-run")
        return out
    files = [config.ROOT / f for f in recipe["files"]]
    for f in files:
        if not f.exists():
            raise ReelError(f"Bestand niet gevonden: {f.name}")
    music = _music_path(recipe, with_music)
    if recipe["type"] == "video":
        _render_video(files[0], out, music)
    else:
        _render_slides(files, out, music)
    if not out.exists() or out.stat().st_size < 10_000:
        raise ReelError("Video maken mislukt (leeg bestand)")
    return out


def _run(args):
    proc = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *args],
                          capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise ReelError(f"ffmpeg-fout: {proc.stderr.strip()[-500:]}")


def duration(path):
    proc = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)],
                          capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        raise ReelError(f"Kan de lengte van {Path(path).name} niet lezen")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def _has_audio(path):
    proc = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)],
                          capture_output=True, text=True, timeout=60)
    return "Audio:" in proc.stderr


def _encode_args():
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", "-map_metadata", "-1", "-shortest"]


def _music_input(music, seconds):
    """ffmpeg-invoer en filter voor de muziek: ingekort, zacht in- en uitfaden."""
    if music:
        args = ["-stream_loop", "-1", "-i", str(music)]
        filt = (f"atrim=0:{seconds:.2f},asetpts=N/SR/TB,volume={config.REEL_MUSIC_VOLUME},"
                f"afade=t=in:st=0:d=1,afade=t=out:st={max(seconds - 1.5, 0):.2f}:d=1.5,"
                f"aformat=sample_rates=44100:channel_layouts=stereo")
    else:  # stil geluidsspoor: Instagram verwerkt video's met audio het betrouwbaarst
        args = ["-f", "lavfi", "-t", f"{seconds:.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
        filt = "anull"
    return args, filt


def _render_video(src, out, music=None):
    length = duration(src)
    if length < 3:
        raise ReelError(f"{src.name} is te kort voor een Reel (minder dan 3 seconden)")
    seconds = min(length, config.REEL_MAX_SECONDS)
    # Staand en liggend: beeld passend maken, rest opvullen met een vage, ingezoomde versie.
    vf = (f"[0:v]split=2[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"boxblur=24:2,eq=brightness=-0.08[bg];"
          f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={FPS}[v]")
    keep_audio = config.REEL_AUDIO == "keep" and _has_audio(src)
    m_args, m_filter = _music_input(music, seconds)
    args = ["-t", f"{seconds:.2f}", "-i", str(src), *m_args]
    if keep_audio and music:  # origineel geluid zacht onder de muziek
        af = f"[1:a]{m_filter}[m];[0:a]volume=0.35[o];[m][o]amix=inputs=2:duration=first[a]"
    elif keep_audio:
        af = "[0:a]aformat=sample_rates=44100:channel_layouts=stereo[a]"
    else:
        af = f"[1:a]{m_filter}[a]"
    _run([*args, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]",
          "-t", f"{seconds:.2f}", *_encode_args(), str(out)])


def _render_slides(files, out, music=None):
    from PIL import Image, ImageOps

    tmp = Path(tempfile.mkdtemp(prefix="slides-"))
    big = (int(W * 1.25), int(H * 1.25))  # ruimte om in te zoomen
    inputs, filters = [], []
    frames = int(SLIDE_SECONDS * FPS)
    for i, src in enumerate(files):
        img_path = tmp / f"{i}.jpg"
        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            ImageOps.fit(img, big, Image.LANCZOS, centering=(0.5, 0.45)).save(img_path, quality=92)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{SLIDE_SECONDS:.2f}", "-i", str(img_path)]
        zoom_in = i % 2 == 0  # afwisselend in- en uitzoomen
        z = (f"'min(1.0+0.12*on/{frames},1.12)'" if zoom_in
             else f"'max(1.12-0.12*on/{frames},1.0)'")
        filters.append(
            f"[{i}:v]zoompan=z={z}:x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=1:"
            f"s={W}x{H}:fps={FPS},setsar=1,format=yuv420p[s{i}]")
    # Zachte overgangen tussen de foto's
    last, offset = "s0", SLIDE_SECONDS - FADE
    for i in range(1, len(files)):
        nxt = f"x{i}"
        filters.append(f"[{last}][s{i}]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[{nxt}]")
        last, offset = nxt, offset + SLIDE_SECONDS - FADE
    total = SLIDE_SECONDS * len(files) - FADE * (len(files) - 1)
    filters.append(f"[{last}]fade=t=in:st=0:d=0.4,fade=t=out:st={total - 0.5:.2f}:d=0.5[v]")
    n = len(files)
    m_args, m_filter = _music_input(music, total)
    filters.append(f"[{n}:a]{m_filter}[a]")
    args = [*inputs, *m_args,
            "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
            "-t", f"{total:.2f}", *_encode_args(), str(out)]
    try:
        _run(args)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cleanup(path):
    """Tijdelijke video (en zijn map) weer opruimen."""
    if not path:
        return
    path = Path(path)
    folder = path.parent
    if folder.name.startswith("reel-"):
        shutil.rmtree(folder, ignore_errors=True)
    elif path.exists():
        path.unlink()
