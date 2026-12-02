import re
import json
import random
import asyncio
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from datetime import datetime, date
from typing import Optional

import aiohttp

from config_copy import (
    CURATED_LOCALITY_TRANSLATIONS,
    DAY_DEITY_FILENAMES,
    DAY_NAMES_LOWER,
    DAY_SHORT_LOWER,
    DEITIES_DIR,
    IST,
    LANGUAGES,
    LOCALIZED_CARD_DEFAULTS,
    SEVEN_DAY_DEITY_BLESSINGS,
    SMTP_APP_PASSWORD,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USER,
    SUPPORT_ALERT_EMAIL_TO,
)

logger = logging.getLogger("aura_bot.services")

# Locality translation cache in memory: (raw_locality, target_lang) -> localized_locality
LOCALITY_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}

_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")

# Basic phonetic transliteration maps for fallback when translation echoes Latin text
_TAMIL_PHONETIC = {
    "a": "அ", "aa": "ஆ", "i": "இ", "ee": "ஈ", "u": "உ", "oo": "ஊ",
    "e": "எ", "ai": "ஐ", "o": "ஒ", "au": "ஔ",
    "ka": "க", "ki": "கி", "ku": "கு", "ke": "கெ", "ko": "கொ",
    "cha": "ச", "chi": "சி", "chu": "சு",
    "ta": "ட", "ti": "டி", "tu": "டு", "tha": "த", "thi": "தி",
    "na": "ந", "pa": "ப", "pi": "பி", "pu": "பு", "ma": "ம", "mi": "மி",
    "ya": "ய", "ra": "ர", "la": "ல", "va": "வ", "vi": "வி", "zha": "ழ",
    "laa": "ள", "ra2": "ற", "na2": "ன", "sa": "ச", "sha": "ஷ", "ha": "ஹ",
    "k": "க்", "ch": "ச்", "t": "ட்", "th": "த்", "n": "ன்", "p": "ப்",
    "m": "ம்", "y": "ய்", "r": "ர்", "l": "ல்", "v": "வ்", "s": "ஸ்", "h": "ஹ்",
}

_DEVANAGARI_PHONETIC = {
    "a": "अ", "aa": "आ", "i": "इ", "ee": "ई", "u": "उ", "oo": "ऊ",
    "e": "ए", "ai": "ऐ", "o": "ओ", "au": "औ",
    "ka": "क", "kha": "ख", "ga": "ग", "gha": "घ",
    "cha": "च", "chha": "छ", "ja": "ज", "jha": "झ",
    "ta": "ट", "tha": "थ", "da": "द", "dha": "ध", "na": "न",
    "pa": "प", "pha": "फ", "ba": "ब", "bha": "भ", "ma": "म",
    "ya": "य", "ra": "र", "la": "ल", "va": "व", "wa": "व",
    "sha": "श", "sa": "स", "ha": "ह",
    "k": "क्", "g": "ग्", "j": "ज्", "t": "ट्", "d": "ड्", "n": "न्",
    "p": "प्", "b": "ब्", "m": "म्", "y": "य्", "r": "र्", "l": "ल्", "v": "व्", "s": "स्", "h": "ह्",
}

_TELUGU_PHONETIC = {
    "a": "అ", "aa": "ఆ", "i": "ఇ", "ee": "ఈ", "u": "ఉ", "oo": "ఊ",
    "e": "ఎ", "ai": "ఐ", "o": "ఒ", "au": "ఔ",
    "ka": "క", "kha": "ఖ", "ga": "గ", "gha": "ఘ",
    "cha": "చ", "ja": "జ", "ta": "ట", "da": "డ", "tha": "త", "dha": "ధ", "na": "న",
    "pa": "ప", "ba": "బ", "bha": "భ", "ma": "మ",
    "ya": "య", "ra": "ర", "la": "ల", "va": "వ", "sha": "శ", "sa": "స", "ha": "హ",
    "k": "క్", "g": "గ్", "n": "న్", "p": "ప్", "m": "మ్", "r": "ర్", "l": "ల్", "v": "వ్", "s": "స్",
}

_KANNADA_PHONETIC = {
    "a": "ಅ", "aa": "ಆ", "i": "ಇ", "ee": "ಈ", "u": "ಉ", "oo": "ಊ",
    "e": "ಎ", "ai": "ಐ", "o": "ಒ", "au": "ಔ",
    "ka": "ಕ", "kha": "ಖ", "ga": "ಗ", "gha": "ಘ",
    "cha": "ಚ", "ja": "ಜ", "ta": "ಟ", "da": "ಡ", "tha": "ತ", "dha": "ಧ", "na": "ನ",
    "pa": "ಪ", "ba": "ಬ", "bha": "ಭ", "ma": "ಮ",
    "ya": "ಯ", "ra": "ರ", "la": "ಲ", "va": "ವ", "sha": "ಶ", "sa": "ಸ", "ha": "ಹ",
    "k": "ಕ್", "g": "ಗ್", "n": "ನ್", "p": "ಪ್", "m": "ಮ್", "r": "ರ್", "l": "ಲ್", "v": "ವ್", "s": "ಸ್",
}

_MALAYALAM_PHONETIC = {
    "a": "അ", "aa": "ആ", "i": "ഇ", "ee": "ഈ", "u": "ഉ", "oo": "ഊ",
    "e": "എ", "ai": "ഐ", "o": "ഒ", "au": "ഔ",
    "ka": "ക", "kha": "ഖ", "ga": "ഗ", "gha": "ഘ",
    "cha": "ച", "ja": "ജ", "ta": "ട", "da": "ഡ", "tha": "ത", "dha": "ധ", "na": "ന",
    "pa": "പ", "ba": "ബ", "bha": "ഭ", "ma": "മ",
    "ya": "യ", "ra": "ര", "la": "ല", "va": "വ", "sha": "ശ", "sa": "സ", "ha": "ഹ",
    "k": "ക്", "g": "ഗ്", "n": "ൻ", "p": "പ്", "m": "മ്", "r": "ർ", "l": "ൽ", "v": "വ്", "s": "സ്",
}

_PHONETIC_MAPS = {
    "ta": _TAMIL_PHONETIC,
    "hi": _DEVANAGARI_PHONETIC,
    "te": _TELUGU_PHONETIC,
    "kn": _KANNADA_PHONETIC,
    "ml": _MALAYALAM_PHONETIC,
}


def _looks_like_echoed_latin(candidate: str, source_text: str, target_lang: str) -> bool:
    if (target_lang or "en").lower() == "en":
        return False
    cand = (candidate or "").strip()
    if not cand:
        return True
    if cand.strip().lower() == (source_text or "").strip().lower():
        return True
    if _LATIN_WORD_RE.search(cand):
        return True
    return False


def _phonetic_transliterate_token(token: str, target_lang: str) -> str:
    mapping = _PHONETIC_MAPS.get(target_lang)
    if not mapping:
        return token
    s = re.sub(r"[^a-z0-9]", "", (token or "").lower())
    if not s:
        return token
    keys = sorted(mapping.keys(), key=len, reverse=True)
    out: list[str] = []
    i = 0
    while i < len(s):
        matched = False
        for k in keys:
            if s.startswith(k, i):
                out.append(mapping[k])
                i += len(k)
                matched = True
                break
        if not matched:
            out.append(s[i])
            i += 1
    return "".join(out) or token


def phonetic_fallback_script(text: str, target_lang: str) -> str:
    tgt = (target_lang or "en").split("-")[0].lower()
    if tgt == "en" or tgt not in _PHONETIC_MAPS:
        return text
    words = (text or "").strip().split()
    converted = [_phonetic_transliterate_token(w, tgt) for w in words]
    result = " ".join(w for w in converted if w).strip()
    return result or text


def _split_text_chunks(text: str, max_len: int = 350) -> list[str]:
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current = ""
    for part in text.split(" "):
        candidate = f"{current} {part}".strip() if current else part
        if len(candidate) <= max_len:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = part
    if current:
        chunks.append(current)
    return chunks or [text]


async def _single_endpoint_translate(
    session: aiohttp.ClientSession,
    chunk: str,
    src: str,
    tgt: str,
) -> Optional[str]:
    try:
        params = {"client": "gtx", "sl": src, "tl": tgt, "dt": "t", "q": chunk}
        async with session.get(
            "https://translate.googleapis.com/translate_a/single",
            params=params,
            timeout=aiohttp.ClientTimeout(total=8),
        ) as resp:
            if resp.status == 200:
                data = await resp.json(content_type=None)
                if isinstance(data, list) and data and isinstance(data[0], list):
                    translated = "".join(part[0] for part in data[0] if part and part[0]).strip()
                    if translated:
                        return translated
    except Exception as exc:
        logger.debug("Primary translation endpoint failed (%s -> %s): %s", src, tgt, exc)

    try:
        langpair = f"{'en' if src == 'auto' else src}|{tgt}"
        async with session.get(
            "https://api.mymemory.translated.net/get",
            params={"q": chunk, "langpair": langpair},
            timeout=aiohttp.ClientTimeout(total=8),
        ) as resp2:
            if resp2.status == 200:
                payload2 = await resp2.json(content_type=None)
                match_txt = ((payload2 or {}).get("responseData") or {}).get("translatedText")
                if isinstance(match_txt, str) and match_txt.strip():
                    return match_txt.strip()
    except Exception as exc2:
        logger.debug("Secondary translation endpoint failed (%s -> %s): %s", src, tgt, exc2)

    return None


async def translate_text_resilient(
    text: str,
    source_lang: str,
    target_lang: str,
    reject_echoed_latin: bool = False,
) -> str:
    """Resilient translation helper with auto language detection, retries, backoff & cross-language check."""
    src = (source_lang or "auto").split("-")[0].lower()
    tgt = (target_lang or "en").split("-")[0].lower()
    cleaned_input = (text or "").strip()
    if not cleaned_input:
        return text
    if src != "auto" and src == tgt:
        return text

    chunks = _split_text_chunks(cleaned_input, max_len=350)
    translated_chunks: list[str] = []

    async with aiohttp.ClientSession() as session:
        for chunk in chunks:
            out_chunk: Optional[str] = None
            for attempt in range(3):
                cand = await _single_endpoint_translate(session, chunk, src, tgt)
                if cand and cand.strip():
                    if reject_echoed_latin and _looks_like_echoed_latin(cand, chunk, tgt):
                        # Retry with contextual locality/phrase framing before giving up on endpoint
                        framed = await _single_endpoint_translate(session, f"{chunk} area", src, tgt)
                        if framed and not _looks_like_echoed_latin(framed, f"{chunk} area", tgt):
                            out_chunk = framed.strip()
                            break
                    else:
                        out_chunk = cand.strip()
                        break
                await asyncio.sleep(0.4 * (2 ** attempt) + random.uniform(0.05, 0.2))
            if not out_chunk:
                out_chunk = phonetic_fallback_script(chunk, tgt) if reject_echoed_latin else chunk
            translated_chunks.append(out_chunk.strip())

    combined = " ".join(translated_chunks).strip()
    if reject_echoed_latin and _looks_like_echoed_latin(combined, cleaned_input, tgt):
        return phonetic_fallback_script(cleaned_input, tgt)
    return combined or text


async def translate_text_via_google(text: str, source_lang: str, target_lang: str) -> str:
    """Resilient translation helper for two-way support forwarding/replies and locality rendering."""
    return await translate_text_resilient(text, source_lang=source_lang, target_lang=target_lang)


def _lookup_curated_locality_part(part: str, target_lang: str) -> Optional[str]:
    normalized = re.sub(r"\s+", " ", (part or "").strip().lower())
    if not normalized:
        return None
    entry = CURATED_LOCALITY_TRANSLATIONS.get(normalized)
    if entry:
        return entry.get(target_lang) or entry.get("en")
    return None


async def render_localized_locality(raw_locality: Optional[str], target_lang: str) -> str:
    """Renders locality/city cleanly in target_lang with curated lookup, no-echo check & phonetic fallback."""
    base_val = (raw_locality or "Chennai").strip() or "Chennai"
    tgt = (target_lang or "en").split("-")[0].lower()
    if tgt not in LANGUAGES:
        tgt = "en"

    cache_key = (base_val, tgt)
    if cache_key in LOCALITY_TRANSLATION_CACHE:
        return LOCALITY_TRANSLATION_CACHE[cache_key]

    parts = [p.strip() for p in base_val.split(",") if p.strip()]
    if not parts:
        curated_full = _lookup_curated_locality_part(base_val, tgt)
        if curated_full:
            result = curated_full
        elif tgt == "en":
            result = base_val.title() if base_val.islower() else base_val
        else:
            translated = await translate_text_resilient(base_val, "auto", tgt, reject_echoed_latin=True)
            result = phonetic_fallback_script(translated, tgt) if _looks_like_echoed_latin(translated, base_val, tgt) else translated
        LOCALITY_TRANSLATION_CACHE[cache_key] = result
        return result

    localized_parts: list[str] = []
    for part in parts:
        part_key = (part, tgt)
        if part_key in LOCALITY_TRANSLATION_CACHE:
            localized_parts.append(LOCALITY_TRANSLATION_CACHE[part_key])
            continue

        curated = _lookup_curated_locality_part(part, tgt)
        if curated:
            LOCALITY_TRANSLATION_CACHE[part_key] = curated
            localized_parts.append(curated)
            continue

        if tgt == "en":
            clean_part = part.title() if part.islower() else part
        else:
            translated = await translate_text_resilient(part, "auto", tgt, reject_echoed_latin=True)
            if _looks_like_echoed_latin(translated, part, tgt):
                clean_part = phonetic_fallback_script(part, tgt)
            else:
                clean_part = (translated or part).strip() or phonetic_fallback_script(part, tgt)

        LOCALITY_TRANSLATION_CACHE[part_key] = clean_part
        localized_parts.append(clean_part)

    rendered = ", ".join(localized_parts)
    LOCALITY_TRANSLATION_CACHE[cache_key] = rendered
    return rendered


async def geocode_locality_open_meteo(query_place: str) -> Optional[tuple[float, float, str]]:
    """Geocodes a locality/city string via Open-Meteo geocoding API."""
    q = (query_place or "").strip()
    if not q:
        return None
    candidates = [q]
    if "," in q:
        candidates.append(q.split(",")[-1].strip())

    async with aiohttp.ClientSession() as session:
        for candidate in candidates:
            if not candidate:
                continue
            try:
                async with session.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": candidate, "count": 1, "language": "en", "format": "json"},
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        results = (data or {}).get("results") or []
                        if results:
                            top = results[0]
                            lat = float(top["latitude"])
                            lon = float(top["longitude"])
                            resolved_name = str(top.get("name") or candidate)
                            return lat, lon, resolved_name
            except Exception as exc:
                logger.debug("Open-Meteo geocode failed for %r: %s", candidate, exc)
    return None


async def fetch_weather_open_meteo(lat: float, lon: float) -> Optional[dict]:
    """Fetches current temperature & weather code from Open-Meteo forecast API."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,weather_code",
                    "timezone": "Asia/Kolkata",
                },
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    current = (data or {}).get("current") or {}
                    if "temperature_2m" in current:
                        return {
                            "temp_c": current.get("temperature_2m"),
                            "weather_code": current.get("weather_code"),
                        }
    except Exception as exc:
        logger.debug("Open-Meteo weather fetch failed (%s, %s): %s", lat, lon, exc)
    return None


def resolve_deity_image_path(target_date: Optional[date] = None) -> Optional[Path]:
    ref_date = target_date or datetime.now(IST).date()
    weekday = ref_date.weekday()
    if not DEITIES_DIR.is_dir():
        return None

    for fname in DAY_DEITY_FILENAMES.get(weekday, []):
        candidate = DEITIES_DIR / fname
        if candidate.is_file():
            return candidate

    day_prefixes = {
        0: "mon_",
        1: "tue_",
        2: "wed_",
        3: "thu_",
        4: "fri_",
        5: "sat_",
        6: "sun_",
    }
    prefix = day_prefixes.get(weekday, "")
    image_exts = {".png", ".jpg", ".jpeg", ".webp"}
    files = sorted([p for p in DEITIES_DIR.iterdir() if p.is_file() and p.suffix.lower() in image_exts])
    if prefix:
        for p in files:
            if p.name.lower().startswith(prefix):
                return p
    return files[0] if files else None


def resolve_deity_day_blessing(cache: dict, lang: str, target_date: Optional[date] = None) -> str:
    """Resolves DEITY_DAY blessing text aligned strictly to target_date's IST weekday across all 6 languages."""
    ref_date = target_date or datetime.now(IST).date()
    weekday = ref_date.weekday()
    day_long = DAY_NAMES_LOWER.get(weekday, "")
    day_short = DAY_SHORT_LOWER.get(weekday, "") or "mon"
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    fallback_7day = (SEVEN_DAY_DEITY_BLESSINGS.get(day_short) or {}).get(lang) or defaults["deity"]

    candidate_keys = [
        f"TODAY_{day_short.upper()}" if day_short else "",
        f"TODAY_{day_long.upper()}" if day_long else "",
        str(weekday),
        day_short,
        day_long,
        "TODAY",
    ]

    for b_key in candidate_keys:
        if not b_key:
            continue
        deity_dict = cache.get(("DEITY_DAY", b_key))
        if isinstance(deity_dict, dict):
            for day_subkey in (str(weekday), day_short, day_long):
                if day_subkey and isinstance(deity_dict.get(day_subkey), dict):
                    val = deity_dict[day_subkey].get(lang) or deity_dict[day_subkey].get("en")
                    if val:
                        return val
            val = deity_dict.get(lang)
            if isinstance(val, str) and val.strip():
                stamped_day = str(deity_dict.get("weekday") or deity_dict.get("day") or "").strip().lower()
                if not stamped_day or stamped_day in (str(weekday), day_short, day_long):
                    return val

    return fallback_7day


async def _send_support_email_smtp(
    ticket_id: str,
    telegram_id: int,
    username: str,
    lang: str,
    message_text: str,
    english_translation: str,
) -> bool:
    if not (SMTP_HOST and SMTP_USER and SMTP_APP_PASSWORD and SUPPORT_ALERT_EMAIL_TO):
        return False

    def _send_sync() -> None:
        msg = EmailMessage()
        msg["Subject"] = f"[AURA Support] {ticket_id} | Lang={lang}"
        msg["From"] = SMTP_USER
        msg["To"] = SUPPORT_ALERT_EMAIL_TO
        body_lines = [
            f"Ticket ID: {ticket_id}",
            f"Telegram ID: {telegram_id}",
            f"Username/Name: {username or 'N/A'}",
            f"Preferred Language: {lang}",
            "",
            "Message:",
            message_text,
        ]
        if lang != "en" and english_translation:
            body_lines.extend(["", "English Translation:", english_translation])
        msg.set_content("\n".join(body_lines))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_USER, SMTP_APP_PASSWORD)
            server.send_message(msg)

    try:
        await asyncio.to_thread(_send_sync)
        return True
    except Exception as exc:
        logger.warning("Gmail SMTP dispatch failed for ticket %s: %s", ticket_id, exc)
        return False
