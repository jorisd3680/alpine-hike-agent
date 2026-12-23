"""Plaatst foto's via de officiële Instagram API.

Standaard: "Instagram API with Unified Login" (graph.facebook.com), de opzet die Meta
sinds eind 2026 voor nieuwe apps gebruikt. Oudere apps met "Instagram Login" zetten
IG_API_HOST op graph.instagram.com.
"""
import time

import requests

from . import config


def _base():
    return f"https://{config.IG_API_HOST}/{config.IG_GRAPH_VERSION}"


def _check(resp):
    try:
        body = resp.json()
    except ValueError:
        resp.raise_for_status()
        raise
    if resp.status_code >= 400 or "error" in body:
        raise RuntimeError(f"Instagram-fout: {body.get('error', body)}")
    return body


def publish(image_url, caption):
    """Geeft de permalink van de geplaatste post terug."""
    if config.DRY_RUN:
        print(f"[instagram dry-run] publish {image_url}")
        return "https://www.instagram.com/p/dry-run/"
    if not image_url:
        raise RuntimeError("Geen publieke foto-URL; zie README (repo moet publiek zijn).")
    token = config.secret("IG_ACCESS_TOKEN")
    user = config.secret("IG_USER_ID")

    # 1. Container aanmaken (Instagram downloadt de foto zelf)
    container = _check(requests.post(
        f"{_base()}/{user}/media",
        data={"image_url": image_url, "caption": caption, "access_token": token},
        timeout=60,
    ))["id"]

    # 2. Wachten tot de foto verwerkt is
    for _ in range(20):
        status = _check(requests.get(
            f"{_base()}/{container}",
            params={"fields": "status_code", "access_token": token}, timeout=30,
        )).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram kon de foto niet verwerken ({status}): {image_url}")
        time.sleep(3)

    # 3. Publiceren
    media_id = _check(requests.post(
        f"{_base()}/{user}/media_publish",
        data={"creation_id": container, "access_token": token}, timeout=60,
    ))["id"]

    try:
        return _check(requests.get(
            f"{_base()}/{media_id}",
            params={"fields": "permalink", "access_token": token}, timeout=30,
        )).get("permalink", media_id)
    except RuntimeError:
        return media_id


def refresh_token():
    """Verlengt een Instagram Login-token. Unified Login-tokens hoeven dit niet:
    geeft dan None terug."""
    if config.IG_API_HOST != "graph.instagram.com":
        return None
    if config.DRY_RUN:
        return "dry-new-token"
    body = _check(requests.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token",
                "access_token": config.secret("IG_ACCESS_TOKEN")},
        timeout=30,
    ))
    return body["access_token"]


def check_token():
    """Controleert of token en account werken. Geeft de gebruikersnaam terug."""
    body = _check(requests.get(
        f"{_base()}/{config.secret('IG_USER_ID')}",
        params={"fields": "username", "access_token": config.secret("IG_ACCESS_TOKEN")},
        timeout=30,
    ))
    return body.get("username", "?")


# ---------------- Reels ----------------

def upload_reel(video_path, caption):
    """Maakt een Reel-container en uploadt de video rechtstreeks (geen publieke URL nodig).
    Geeft het container-id terug."""
    import os
    if config.DRY_RUN:
        print(f"[instagram dry-run] upload reel {video_path} ({os.path.getsize(video_path)} bytes)")
        return "dry-container"
    token = config.secret("IG_ACCESS_TOKEN")
    user = config.secret("IG_USER_ID")
    body = _check(requests.post(
        f"{_base()}/{user}/media",
        data={"media_type": "REELS", "upload_type": "resumable", "caption": caption,
              "share_to_feed": "true", "access_token": token},
        timeout=60,
    ))
    container = body["id"]
    upload_url = body.get("uri") or (
        f"https://rupload.facebook.com/ig-api-upload/{config.IG_GRAPH_VERSION}/{container}")
    size = os.path.getsize(video_path)
    with open(video_path, "rb") as f:
        resp = requests.post(upload_url, data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    try:
        result = resp.json()
    except ValueError:
        result = {}
    if resp.status_code >= 400 or not result.get("success", resp.ok):
        raise RuntimeError(f"Uploaden van de Reel mislukt: {resp.status_code} {resp.text[:300]}")
    return container


def finish_reel(container, wait_seconds=0):
    """Controleert de verwerking en publiceert als die klaar is.
    Geeft de permalink terug, of None als Instagram nog bezig is."""
    if config.DRY_RUN:
        print(f"[instagram dry-run] publish reel {container}")
        return "https://www.instagram.com/reel/dry-run/"
    token = config.secret("IG_ACCESS_TOKEN")
    user = config.secret("IG_USER_ID")
    deadline = time.time() + wait_seconds
    while True:
        info = _check(requests.get(
            f"{_base()}/{container}",
            params={"fields": "status_code,status", "access_token": token}, timeout=30,
        ))
        status = info.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram kon de Reel niet verwerken ({status}): {info.get('status', '')}")
        if time.time() >= deadline:
            return None  # volgende run opnieuw kijken
        time.sleep(10)
    media_id = _check(requests.post(
        f"{_base()}/{user}/media_publish",
        data={"creation_id": container, "access_token": token}, timeout=60,
    ))["id"]
    try:
        return _check(requests.get(
            f"{_base()}/{media_id}",
            params={"fields": "permalink", "access_token": token}, timeout=30,
        )).get("permalink", media_id)
    except RuntimeError:
        return media_id
