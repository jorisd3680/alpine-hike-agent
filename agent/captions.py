"""Schrijft tweetalige captions (Engels + Nederlands) met Claude."""
import json
import re
from datetime import datetime

import requests

from . import config

SYSTEM = """You are the social media editor of an Instagram account about hiking in the
Alps: Austria, Switzerland, the Italian Dolomites and Slovenia's Julian Alps. The audience is active people aged 20-50 who love the
outdoors, travel and photography, and who plan weekend trips and summer holidays in the Alps.

Voice: warm, inspiring, practical, a little adventurous. No clichés like "breathtaking" in
every post, no cringe. Emojis sparingly (2-4 total).

Accuracy rules (very important):
- Only use the facts you are given about the hike. Do NOT invent distances, elevation,
  walking times, prices, opening dates or current conditions.
- Never promise that a trail is safe or open. Do not give technical route instructions.

Respond with JSON only, no other text."""

TEMPLATE = """Write an Instagram post about this hike.

Hike facts:
{facts}

Current month: {month}. If the hike is out of season now, frame it as inspiration
to save and plan for the right season.

Recent opening lines (do not repeat their style or wording):
{recent}

Return JSON with these keys:
- "caption_en": English caption, 70-140 words. First line is a scroll-stopping hook
  (max 12 words). Include one practical tip based only on the facts, and end with a
  question or a call to save/share the post.
- "caption_nl": Dutch version, natural Dutch (not a literal translation), 40-90 words.
  Use the usual Dutch/Flemish names for places, e.g. Vierwoudstedenmeer (not Lake Lucerne),
  Meer van Genève, Bodenmeer, Thunermeer, Brienzermeer, Gardameer, Comomeer,
  Lago Maggiore, meer van Bled. In the English caption use the English names.
- "hashtags": list of exactly {n_tags} relevant hashtags without the # sign, mixing one
  broad tag (e.g. hiking, alps) with specific ones (place, region, country).
"""


def generate(hike, recent_hooks=(), own_photo=False, reel=False):
    facts = "\n".join([
        f"- Name: {hike['name']}",
        f"- Country: {hike['country']}",
        f"- Region: {hike['region']}",
        f"- Level: {hike['level']}",
        f"- Best season: {hike['season']}",
        *[f"- {h}" for h in hike.get("highlights", [])],
    ])
    if hike.get("notes"):
        facts += f"\n- Personal notes from the account owners: {hike['notes']}"
    if own_photo:
        facts += ("\n- The photo was taken by the account owners themselves on this hike. "
                  "You may write from a 'we' perspective (we hiked this), but do not invent "
                  "anecdotes beyond the personal notes.")
    if reel:
        facts += ("\n- Format: this post is a short vertical video (Instagram Reel) made from the "
                  "account owners' own footage/photos of this hike. Keep the English caption to "
                  "50-100 words, with a very short, punchy hook; viewers watch first, read second.")
    prompt = TEMPLATE.format(
        facts=facts,
        month=datetime.now().strftime("%B"),
        recent="\n".join(f"- {h}" for h in recent_hooks) or "- (none yet)",
        n_tags=config.MAX_HASHTAGS,
    )
    data = _ask_claude(prompt)
    return {
        "caption_en": data["caption_en"].strip(),
        "caption_nl": data["caption_nl"].strip(),
        "hashtags": _clean_tags(data.get("hashtags", [])),
    }


def assemble(draft, hike):
    """Bouwt de uiteindelijke Instagram-caption."""
    parts = [
        draft["caption_en"],
        "",
        "🇳🇱 " + draft["caption_nl"],
        "",
        f"📍 {hike['name']}, {hike['region']}, {hike['country']}",
    ]
    if draft.get("credit"):
        parts.append(f"📷 Photo: {draft['credit']}")
    parts += [
        "⚠️ Check weather & trail conditions before you go / Check altijd weer en route vooraf.",
        "",
        " ".join("#" + t for t in draft["hashtags"]),
    ]
    caption = "\n".join(parts)
    return caption[:2200]  # Instagram-limiet


def hook_of(caption_en):
    return caption_en.strip().splitlines()[0][:120]


def _clean_tags(tags):
    out = []
    for t in tags:
        t = re.sub(r"[^\w]", "", str(t).lstrip("#"), flags=re.UNICODE)
        if t and t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out[: config.MAX_HASHTAGS]


def _ask_claude(prompt):
    if config.DRY_RUN:
        return {
            "caption_en": "Dry-run hook line\nThis is a test caption. Save it for later!",
            "caption_nl": "Dit is een testcaption. Bewaar hem!",
            "hashtags": ["hiking", "alps", "#Test Tag", "switzerland", "austria", "extra"],
        }
    last_error = None
    for attempt in range(3):  # bij een afgebroken of onleesbaar antwoord opnieuw proberen
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.secret("ANTHROPIC_API_KEY"),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.CLAUDE_MODEL,
                "max_tokens": 4000,
                "system": SYSTEM,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=180,
        )
        resp.raise_for_status()
        body = resp.json()
        text = "".join(b.get("text", "") for b in body["content"] if b["type"] == "text")
        match = re.search(r"\{.*\}", text, re.S)
        try:
            if not match:
                raise ValueError("geen JSON")
            data = json.loads(match.group(0))
            if data.get("caption_en") and data.get("caption_nl"):
                return data
            raise ValueError("caption ontbreekt")
        except ValueError as exc:
            last_error = f"{exc} (stop: {body.get('stop_reason')}): {text[:200]}"
    raise ValueError(f"Claude gaf 3 keer geen bruikbaar antwoord: {last_error}")
