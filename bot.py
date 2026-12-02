import os
import re
import json
import time
import signal
import asyncio
import logging
from datetime import datetime, date, timedelta
from typing import Optional

from aiohttp import web

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    TypeHandler,
    ContextTypes,
    filters,
)

from config_copy import (
    ADMIN_SUPPORT_CHAT_ID,
    BOT_TOKEN,
    CARD_HEADERS,
    DOB,
    EDIT_VALUE,
    FEEDBACK_TEXT,
    IST,
    LANG,
    LANGUAGES,
    LANG_NAMES_ENGLISH,
    LOCALIZED_CARD_DEFAULTS,
    LOCATION,
    POST_EDIT_CONFIRM_DELAY_SEC,
    PORT,
    RASIS,
    RASI,
    TICKET_ID_PATTERN,
    UPI_GATEWAY_CHECKOUT_URL,
    WELCOME_COPY,
    WELCOME_VIDEO_HEIGHT,
    WELCOME_VIDEO_PATH,
    WELCOME_VIDEO_WIDTH,
    _parse_admin_support_chat_id,
    _parse_bool_flag,
    bold_btn,
    copy_for,
    generate_ticket_id,
    get_blessing_with_label,
    get_card_header,
    get_gold_rate_label,
    get_quote_label,
    get_rasi_button_label,
    get_rasi_display,
    get_rasi_symbol_header,
    get_silver_rate_label,
    get_wow_label,
    normalize_city_key,
    parse_and_validate_adult_dob,
    parse_payload_dict,
    record_to_dict,
)
from db import (
    _erase_subscriber_data,
    _get_subscriber_row,
    _get_user_lang_and_row,
    _insert_support_ticket_record,
    _lookup_ticket_in_db,
    _mark_ticket_replied_in_db,
    _resolve_gold_weather_flags,
    cleanup_prior_daily_deliveries,
    ensure_subscribers_schema,
    fetch_gold_cache_for_locality,
    fetch_shared_cache_with_fallback,
    get_cached_geocode,
    get_db_pool,
    record_daily_delivery_with_message_id,
    update_single_field,
    upsert_cached_geocode,
    upsert_subscriber_profile,
)
from services import (
    _send_support_email_smtp,
    fetch_weather_open_meteo,
    geocode_locality_open_meteo,
    render_localized_locality,
    resolve_deity_day_blessing,
    resolve_deity_image_path,
    translate_text_resilient,
    translate_text_via_google,
)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("aura_bot")


def _format_weather_code(code: Optional[int], lang: str) -> str:
    w_map = {
        0: {"en": "Clear sky", "ta": "தெளிவான வானம்", "hi": "साफ आसमान", "te": "నిర్మల ఆకాశం", "kn": "ಸ್ಪಷ್ಟ ಆಕಾಶ", "ml": "തെളിഞ്ഞ ആകാശം"},
        1: {"en": "Mainly clear", "ta": "பெரும்பாலும் தெளிவு", "hi": "अधिकतर साफ", "te": "చాలావరకు నిర్మలం", "kn": "ಹೆಚ್ಚಾಗಿ ಸ್ಪಷ್ಟ", "ml": "പ്രധാനമായും തെളിഞ്ഞത്"},
        2: {"en": "Partly cloudy", "ta": "பகுதி மேகமூட்டம்", "hi": "आंशिक बादल", "te": "పాక్షిక మేఘావృతం", "kn": "ಭಾಗಶಃ ಮೋಡ ಕವಿದ", "ml": "ഭാഗികമായി മേഘാവൃതം"},
        3: {"en": "Overcast", "ta": "மேகமூட்டம்", "hi": "घने बादल", "te": "మేఘావృతం", "kn": "ಮೋಡ ಕವಿದ", "ml": "മേഘാവൃതം"},
        45: {"en": "Mist / Fog", "ta": "பனிமூட்டம்", "hi": "कोहरा / धुंध", "te": "పొగమంచు", "kn": "ಮಂಜು", "ml": "കോടമഞ്ഞ്"},
        61: {"en": "Light rain", "ta": "லேசான மழை", "hi": "हल्की बारिश", "te": "తేలికపాటి వర్షం", "kn": "ಸಾಧಾರಣ ಮಳೆ", "ml": "നേരിയ മഴ"},
        63: {"en": "Moderate rain", "ta": "மிதமான மழை", "hi": "मध्यम बारिश", "te": "మధ్యస్థ వర్షం", "kn": "ಮಧ್ಯಮ ಮಳೆ", "ml": "മിതമായ മഴ"},
        80: {"en": "Rain showers", "ta": "மழைச் சாரல்", "hi": "बारिश की बौछारें", "te": "వర్షపు జల్లులు", "kn": "ಮಳೆಯ ಸಿಂಚನ", "ml": "മഴച്ചാറൽ"},
        95: {"en": "Thunderstorm", "ta": "இடியுடன் கூடிய மழை", "hi": "आंधी-तूफान", "te": "ఉరుములతో కూడిన వర్షం", "kn": "ಗುಡುಗು ಸಹಿತ ಮಳೆ", "ml": "ഇടിമിന്നലോട് കൂടിയ മഴ"},
    }
    entry = w_map.get(int(code)) if code is not None else None
    if entry:
        return entry.get(lang) or entry["en"]
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    return defaults["weather"]


async def _resolve_live_or_cached_weather(
    target_date: date,
    raw_locality: Optional[str],
    lang: str,
) -> str:
    loc_label = await render_localized_locality(raw_locality or "Chennai", lang)
    city_key = normalize_city_key(raw_locality)
    loc_key = re.sub(r"[^a-z0-9]+", "_", (raw_locality or "chennai").strip().lower()).strip("_") or "chennai"

    cached_weather = await fetch_shared_cache_with_fallback(
        target_date=target_date,
        category="WEATHER",
        candidate_keys=[loc_key, city_key, "chennai", "TODAY"],
        allow_previous_day=True,
    )
    if cached_weather:
        if isinstance(cached_weather.get(lang), str) and cached_weather[lang].strip():
            return f"🌦 <b>Weather [{loc_label}]:</b> {cached_weather[lang].strip()}"
        summary = cached_weather.get("summary") or cached_weather.get("en")
        temp = cached_weather.get("temp_c")
        if summary and temp is not None:
            return f"🌦 <b>Weather [{loc_label}]:</b> {temp}°C, {summary}"
        if summary:
            return f"🌦 <b>Weather [{loc_label}]:</b> {summary}"

    geo = await get_cached_geocode(loc_key)
    if not geo:
        geocoded = await geocode_locality_open_meteo(raw_locality or "Chennai")
        if geocoded:
            lat, lon, resolved_name = geocoded
            await upsert_cached_geocode(loc_key, raw_locality or "Chennai", lat, lon, resolved_name)
            geo = (lat, lon, resolved_name)

    if geo:
        lat, lon, _ = geo
        wx = await fetch_weather_open_meteo(lat, lon)
        if wx and wx.get("temp_c") is not None:
            cond_text = _format_weather_code(wx.get("weather_code"), lang)
            temp_val = wx.get("temp_c")
            return f"🌦 <b>Weather [{loc_label}]:</b> {temp_val}°C · {cond_text}"

    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    return f"{defaults['weather']} ({loc_label})"


def _format_gold_silver_line(
    gold_payload: dict,
    lang: str,
    target_date: date,
    loc_label: str,
) -> str:
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    gold_lbl = get_gold_rate_label(lang)
    silver_lbl = get_silver_rate_label(lang)
    date_str = target_date.strftime("%d-%m-%Y")

    if not gold_payload:
        return f"🟡 <b>{gold_lbl}</b> ⚪️ <b>{silver_lbl}</b> [{loc_label} · {date_str}]: Updating shortly"

    if isinstance(gold_payload.get(lang), str) and gold_payload[lang].strip():
        return f"🟡 <b>{gold_lbl}</b> ⚪️ <b>{silver_lbl}</b> [{loc_label}]: {gold_payload[lang].strip()}"

    g24 = gold_payload.get("gold_24k") or gold_payload.get("24k") or gold_payload.get("gold_24k_10g") or gold_payload.get("gold_24k_per_gram")
    g22 = gold_payload.get("gold_22k") or gold_payload.get("22k") or gold_payload.get("gold_22k_10g") or gold_payload.get("gold_22k_per_gram")
    silver = gold_payload.get("silver") or gold_payload.get("silver_1kg") or gold_payload.get("silver_per_gram")
    as_of = gold_payload.get("as_of") or gold_payload.get("date") or date_str

    pieces: list[str] = []
    if g24:
        pieces.append(f"{gold_lbl} 24K: ₹{g24}")
    if g22:
        pieces.append(f"22K: ₹{g22}")
    if silver:
        pieces.append(f"{silver_lbl}: ₹{silver}")

    if pieces:
        return f"🟡 ⚪️ <b>[{loc_label} · {as_of}]:</b> " + " | ".join(pieces)

    raw_en = gold_payload.get("en") or gold_payload.get("summary")
    if isinstance(raw_en, str) and raw_en.strip():
        return f"🟡 <b>{gold_lbl}</b> ⚪️ <b>{silver_lbl}</b> [{loc_label}]: {raw_en.strip()}"

    return defaults["gold"].format(date=date_str)


async def _build_card_message_from_cache(
    rasi_code: str,
    raw_city: Optional[str],
    lang: str = "en",
    show_gold_silver: bool = True,
    show_weather: bool = True,
) -> str:
    today_ist = datetime.now(IST).date()
    weekday = today_ist.weekday()
    day_long = {0: "monday", 1: "tuesday", 2: "wednesday", 3: "thursday", 4: "friday", 5: "saturday", 6: "sunday"}.get(weekday, "")
    day_short = {0: "mon", 1: "tue", 2: "wed", 3: "thu", 4: "fri", 5: "sat", 6: "sun"}.get(weekday, "")

    r_code = (rasi_code or "mesham").lower()
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]

    cache: dict[tuple[str, str], dict] = {}
    for cat, keys in [
        ("DEITY_DAY", [f"TODAY_{day_short.upper()}" if day_short else "", f"TODAY_{day_long.upper()}" if day_long else "", str(weekday), day_short, day_long, "TODAY"]),
        ("RASI", [r_code, "TODAY"]),
        ("AUSPICIOUS", ["TODAY"]),
        ("QUOTE", ["TODAY"]),
    ]:
        payload = await fetch_shared_cache_with_fallback(today_ist, cat, keys, allow_previous_day=True)
        if payload:
            for k in keys:
                if k:
                    cache[(cat, k)] = payload

    deity_text = resolve_deity_day_blessing(cache, lang, target_date=today_ist)

    rasi_payload = cache.get(("RASI", r_code)) or cache.get(("RASI", "TODAY")) or {}
    rasi_header = get_rasi_symbol_header(r_code, lang)
    if isinstance(rasi_payload.get(lang), str) and rasi_payload[lang].strip():
        rasi_body = rasi_payload[lang].strip()
    elif isinstance(rasi_payload.get(r_code), dict):
        rasi_body = (
            rasi_payload[r_code].get(lang)
            or rasi_payload[r_code].get("en")
            or f"Steady progress and mindful focus in {get_rasi_display(r_code, lang)} today."
        )
    elif isinstance(rasi_payload.get("en"), str) and rasi_payload["en"].strip():
        rasi_body = rasi_payload["en"].strip()
    else:
        rasi_body = f"Steady progress and mindful focus in {get_rasi_display(r_code, lang)} today."

    rasi_line = f"{rasi_header}\n{rasi_body}"

    wow_lbl = get_wow_label(lang)
    ausp_payload = cache.get(("AUSPICIOUS", "TODAY")) or {}
    if isinstance(ausp_payload.get("wow"), dict) and ausp_payload["wow"].get(lang):
        wow_line = f"✨ <b>{wow_lbl}:</b> {ausp_payload['wow'][lang]}"
    elif isinstance(ausp_payload.get(f"wow_{lang}"), str) and ausp_payload[f"wow_{lang}"].strip():
        wow_line = f"✨ <b>{wow_lbl}:</b> {ausp_payload[f'wow_{lang}'].strip()}"
    else:
        wow_line = defaults["wow"]

    if isinstance(ausp_payload.get(lang), str) and ausp_payload[lang].strip():
        ausp_line = ausp_payload[lang].strip()
    elif isinstance(ausp_payload.get("en"), str) and ausp_payload["en"].strip():
        ausp_line = ausp_payload["en"].strip()
    else:
        ausp_line = defaults["ausp"]

    loc_localized = await render_localized_locality(raw_city or "Chennai", lang)

    gold_line = ""
    if show_gold_silver:
        gold_payload = await fetch_gold_cache_for_locality(today_ist, raw_city)
        gold_line = _format_gold_silver_line(gold_payload, lang, today_ist, loc_localized)

    weather_line = ""
    if show_weather:
        weather_line = await _resolve_live_or_cached_weather(today_ist, raw_city, lang)

    quote_lbl = get_quote_label(lang)
    quote_payload = cache.get(("QUOTE", "TODAY")) or {}
    if isinstance(quote_payload.get(lang), str) and quote_payload[lang].strip():
        quote_line = f"🌟 <b>{quote_lbl}:</b>\n{quote_payload[lang].strip()}"
    elif isinstance(quote_payload.get("en"), str) and quote_payload["en"].strip():
        quote_line = f"🌟 <b>{quote_lbl}:</b>\n{quote_payload['en'].strip()}"
    else:
        quote_line = defaults["quote"]

    lines = [
        get_card_header(lang).rstrip(),
        "",
        f"🪔 {deity_text}",
        "",
        rasi_line,
        "",
        wow_line,
        "",
        ausp_line,
    ]
    if gold_line:
        lines.extend(["", gold_line])
    if weather_line:
        lines.extend(["", weather_line])
    lines.extend(["", quote_line])
    return "\n".join(lines)


def build_language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(bold_btn("English"), callback_data="lang:en"),
                InlineKeyboardButton(bold_btn("தமிழ்"), callback_data="lang:ta"),
            ],
            [
                InlineKeyboardButton(bold_btn("हिन्दी"), callback_data="lang:hi"),
                InlineKeyboardButton(bold_btn("తెలుగు"), callback_data="lang:te"),
            ],
            [
                InlineKeyboardButton(bold_btn("ಕನ್ನಡ"), callback_data="lang:kn"),
                InlineKeyboardButton(bold_btn("മലയാളം"), callback_data="lang:ml"),
            ],
        ]
    )


def build_language_prompt_text(first_name: str) -> str:
    safe_name = first_name or "Friend"
    return (
        f"Namaskaram, <b>{safe_name}</b> 🙏\n"
        f"நமஸ்காரம், <b>{safe_name}</b> 🙏\n"
        f"नमस्कार, <b>{safe_name}</b> 🙏\n"
        f"నమస్కారం, <b>{safe_name}</b> 🙏\n"
        f"ನಮಸ್ಕಾರ, <b>{safe_name}</b> 🙏\n"
        f"നമസ്കാരം, <b>{safe_name}</b> 🙏\n\n"
        "Please select your preferred language:\n"
        "உங்கள் விருப்ப மொழியைத் தேர்ந்தெடுக்கவும்:\n"
        "कृपया अपनी पसंदीदा भाषा चुनें:\n"
        "దయచేసి మీ ఇష్టమైన భాషను ఎంచుకోండి:\n"
        "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಆದ್ಯತೆಯ ಭಾಷೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ:\n"
        "ദയവായി നിങ്ങളുടെ ഇഷ്ട ഭാഷ തിരഞ്ഞെടുക്കുക:"
    )


def build_welcome_dob_text(first_name: str, lang: str) -> str:
    c = copy_for(lang)
    blessing_with = get_blessing_with_label(lang)
    wow_lbl = get_wow_label(lang)
    gold_lbl = get_gold_rate_label(lang)
    silver_lbl = get_silver_rate_label(lang)
    quote_lbl = get_quote_label(lang)
    return "\n".join(
        [
            c["greeting"].format(name=first_name or "Friend"),
            c["schedule"],
            c["b1"].format(blessing_with=blessing_with),
            c["b2"].format(wow=wow_lbl),
            c["b3"],
            c["b4"].format(gold_rate=gold_lbl, silver_rate=silver_lbl),
            c["b5"],
            c["b6"].format(quote=quote_lbl),
            "",
            c["step1"],
        ]
    )


def build_location_step_text(lang: str) -> str:
    return copy_for(lang)["step2"]


def build_rasi_step_text(lang: str) -> str:
    return copy_for(lang)["step3"]


def build_rasi_keyboard(lang: str = "en", include_back: bool = True) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(RASIS), 2):
        row: list[InlineKeyboardButton] = []
        for r_code, _, _ in RASIS[i : i + 2]:
            row.append(
                InlineKeyboardButton(
                    bold_btn(get_rasi_button_label(r_code, lang)),
                    callback_data=f"rasi:{r_code}",
                )
            )
        rows.append(row)
    if include_back:
        rows.append([InlineKeyboardButton(bold_btn(c["back_loc"]), callback_data="nav:back_loc")])
    return InlineKeyboardMarkup(rows)


def _build_checkout_url(telegram_id: int) -> str:
    base = (UPI_GATEWAY_CHECKOUT_URL or "https://example.com/upi").strip()
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}uid={telegram_id}"


def build_daily_action_keyboard(
    lang: str = "en",
    telegram_id: Optional[int] = None,
    include_translate: bool = False,
    translation_open: bool = False,
) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    shop_url = _build_checkout_url(telegram_id or 0)
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(bold_btn(c["btn_profile"]), callback_data="card:profile"),
            InlineKeyboardButton(bold_btn(c["btn_other"]), callback_data="card:other"),
        ],
        [
            InlineKeyboardButton(bold_btn(c["btn_pay"]), url=shop_url),
            InlineKeyboardButton(bold_btn(c["btn_help"]), callback_data="card:help"),
        ],
    ]
    if include_translate:
        t_label = c["btn_close_translation"] if translation_open else c["btn_translate"]
        t_cb = "card:close_translation" if translation_open else "card:translate"
        rows.append([InlineKeyboardButton(bold_btn(t_label), callback_data=t_cb)])
    return InlineKeyboardMarkup(rows)


async def build_confirmation_payload(
    telegram_id: int,
    first_name: str,
    lang: str,
    dob: Optional[str],
    raw_location: Optional[str],
    rasi_code: Optional[str],
    show_gold_silver: bool = True,
    show_weather: bool = True,
) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    lang_label = LANGUAGES.get(lang, lang)
    loc_display = await render_localized_locality(raw_location or "Chennai", lang)
    rasi_display = get_rasi_symbol_header(rasi_code or "mesham", lang).rstrip(":")
    on_txt = c["status_on"]
    off_txt = c["status_off"]
    gw_status = (
        f"{get_gold_rate_label(lang)}/{get_silver_rate_label(lang)}: {on_txt if show_gold_silver else off_txt} | "
        f"{c['lbl_weather_toggle']}: {on_txt if show_weather else off_txt}"
    )

    text = "\n".join(
        [
            c["confirmed_title"],
            "",
            f"• <b>{c['lbl_name']}:</b> {first_name or 'Friend'}",
            f"• <b>{c['lbl_lang']}:</b> {lang_label}",
            f"• <b>{c['lbl_dob']}:</b> {dob or '—'}",
            f"• <b>{c['lbl_loc']}:</b> {loc_display}",
            f"• <b>{c['lbl_rasi']}:</b> {rasi_display}",
            f"• <b>{c['lbl_gold_weather']}:</b> {gw_status}",
            "",
            c["lbl_time"],
        ]
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_sample"]), callback_data="card:sample")],
            [
                InlineKeyboardButton(bold_btn(c["btn_profile"]), callback_data="card:profile"),
                InlineKeyboardButton(bold_btn(c["btn_other"]), callback_data="card:other"),
            ],
            [
                InlineKeyboardButton(bold_btn(c["btn_pay"]), url=_build_checkout_url(telegram_id)),
                InlineKeyboardButton(bold_btn(c["btn_help"]), callback_data="card:help"),
            ],
        ]
    )
    return text, keyboard


async def build_profile_view_payload(telegram_id: int, lang: str, row_dict: dict) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    first_name = row_dict.get("first_name") or "Friend"
    dob = row_dict.get("dob") or "—"
    raw_loc = row_dict.get("locality") or row_dict.get("city") or row_dict.get("location") or "Chennai"
    loc_display = await render_localized_locality(raw_loc, lang)
    rasi_code = row_dict.get("rasi") or "mesham"
    rasi_display = get_rasi_symbol_header(rasi_code, lang).rstrip(":")
    show_gold, show_weather = await _resolve_gold_weather_flags(telegram_id, row_dict)

    on_txt = c["status_on"]
    off_txt = c["status_off"]
    gw_status = (
        f"{get_gold_rate_label(lang)}/{get_silver_rate_label(lang)}: {on_txt if show_gold else off_txt} | "
        f"{c['lbl_weather_toggle']}: {on_txt if show_weather else off_txt}"
    )

    text = "\n".join(
        [
            c["profile_title"],
            "",
            f"• <b>{c['lbl_name']}:</b> {first_name}",
            f"• <b>{c['lbl_lang']}:</b> {LANGUAGES.get(lang, lang)}",
            f"• <b>{c['lbl_dob']}:</b> {dob}",
            f"• <b>{c['lbl_loc']}:</b> {loc_display}",
            f"• <b>{c['lbl_rasi']}:</b> {rasi_display}",
            f"• <b>{c['lbl_gold_weather']}:</b> {gw_status}",
            "",
            c["lbl_time"],
        ]
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(bold_btn(c["btn_edit_name"]), callback_data="edit:first_name"),
                InlineKeyboardButton(bold_btn(c["btn_edit_dob"]), callback_data="edit:dob"),
            ],
            [
                InlineKeyboardButton(bold_btn(c["btn_edit_lang"]), callback_data="edit:preferred_language"),
                InlineKeyboardButton(bold_btn(c["btn_edit_loc"]), callback_data="edit:location"),
            ],
            [
                InlineKeyboardButton(bold_btn(c["btn_edit_rasi"]), callback_data="edit:rasi"),
                InlineKeyboardButton(bold_btn(c["btn_gold_weather"]), callback_data="edit:gold_weather"),
            ],
            [
                InlineKeyboardButton(bold_btn(c["btn_privacy"]), callback_data="card:privacy"),
                InlineKeyboardButton(bold_btn(c["btn_delete"]), callback_data="card:delete_prompt"),
            ],
            [InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="nav:back_card")],
        ]
    )
    return text, keyboard


def build_gold_weather_menu(lang: str, show_gold: bool, show_weather: bool) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    gold_btn = c["btn_toggle_gold_on"] if show_gold else c["btn_toggle_gold_off"]
    weather_btn = c["btn_toggle_weather_on"] if show_weather else c["btn_toggle_weather_off"]
    text = f"{c['gw_menu_title']}\n\n{c['gw_menu_desc']}"
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(gold_btn), callback_data="gw:toggle_gold")],
            [InlineKeyboardButton(bold_btn(weather_btn), callback_data="gw:toggle_weather")],
            [InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="nav:back_profile")],
        ]
    )
    return text, kb


def _track_bot_message(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: Optional[int]) -> None:
    if not message_id:
        return
    tracked = context.user_data.setdefault("bot_msg_ids", [])
    if message_id not in tracked:
        tracked.append(message_id)
    context.user_data["last_bot_chat_id"] = chat_id
    context.user_data["last_bot_msg_id"] = message_id


def _record_card_message_id(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: Optional[int]) -> None:
    if not message_id:
        return
    card_ids = context.user_data.setdefault("card_msg_ids", [])
    if message_id not in card_ids:
        card_ids.append(message_id)
    context.user_data["last_card_chat_id"] = chat_id
    context.user_data["last_card_msg_id"] = message_id


async def _delete_message_safe(bot, chat_id: int, message_id: Optional[int]) -> None:
    if not message_id:
        return
    try:
        await bot.delete_message(chat_id=chat_id, message_id=int(message_id))
    except Exception:
        pass


async def clear_previous_cards(context: ContextTypes.DEFAULT_TYPE, chat_id: int, keep_message_id: Optional[int] = None) -> None:
    card_ids = list(context.user_data.get("card_msg_ids") or [])
    for mid in card_ids:
        if keep_message_id and int(mid) == int(keep_message_id):
            continue
        await _delete_message_safe(context.bot, chat_id, mid)
    context.user_data["card_msg_ids"] = [keep_message_id] if keep_message_id else []


async def safe_edit_or_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    prefer_edit: bool = True,
) -> Optional[int]:
    chat_id = update.effective_chat.id if update.effective_chat else None
    if not chat_id:
        return None
    if prefer_edit and update.callback_query and update.callback_query.message:
        try:
            msg = await update.callback_query.message.edit_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
            mid = getattr(msg, "message_id", None) or update.callback_query.message.message_id
            _track_bot_message(context, chat_id, mid)
            return mid
        except BadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return update.callback_query.message.message_id
        except Exception:
            pass

    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )
    mid = getattr(sent, "message_id", None)
    _track_bot_message(context, chat_id, mid)
    return mid


async def edit_existing_card_in_place(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    message_id: Optional[int],
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> bool:
    if not message_id:
        return False
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=int(message_id),
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
        return True
    except BadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return True
        return False
    except Exception:
        return False


async def send_card_with_deity_image(
    bot,
    chat_id: int,
    caption: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    target_date: Optional[date] = None,
) -> Optional[int]:
    ref_date = target_date or datetime.now(IST).date()
    img_path = resolve_deity_image_path(ref_date)
    if img_path and img_path.is_file() and len(caption) <= 1024:
        try:
            with open(img_path, "rb") as fh:
                sent = await bot.send_photo(
                    chat_id=chat_id,
                    photo=fh,
                    caption=caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                return getattr(sent, "message_id", None)
        except Exception as exc:
            logger.debug("send_photo failed for %s, falling back to text: %s", img_path, exc)

    sent_msg = await bot.send_message(
        chat_id=chat_id,
        text=caption,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )
    return getattr(sent_msg, "message_id", None)


async def deliver_card_to_chat(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    rasi_code: str,
    raw_city: Optional[str],
    lang: str = "en",
    show_gold_silver: bool = True,
    show_weather: bool = True,
    include_translate: bool = False,
    translation_open: bool = False,
    status_label: str = "sent_on_demand",
) -> Optional[int]:
    today_ist = datetime.now(IST).date()
    card_text = await _build_card_message_from_cache(
        rasi_code=rasi_code,
        raw_city=raw_city,
        lang=lang,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
    )
    kb = build_daily_action_keyboard(
        lang=lang,
        telegram_id=chat_id,
        include_translate=include_translate,
        translation_open=translation_open,
    )
    await clear_previous_cards(context, chat_id)
    mid = await send_card_with_deity_image(
        bot=context.bot,
        chat_id=chat_id,
        caption=card_text,
        reply_markup=kb,
        target_date=today_ist,
    )
    if mid:
        _record_card_message_id(context, chat_id, mid)
        await record_daily_delivery_with_message_id(
            telegram_id=chat_id,
            message_id=mid,
            delivery_date=today_ist,
            slot_no=1,
            status=status_label,
        )
        await cleanup_prior_daily_deliveries(context.bot, chat_id, keep_message_id=mid)
    return mid


async def send_welcome_video_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else None
    if not chat_id or not WELCOME_VIDEO_PATH.is_file():
        return
    try:
        with open(WELCOME_VIDEO_PATH, "rb") as vf:
            sent = await context.bot.send_video(
                chat_id=chat_id,
                video=vf,
                width=WELCOME_VIDEO_WIDTH,
                height=WELCOME_VIDEO_HEIGHT,
                supports_streaming=True,
            )
            _track_bot_message(context, chat_id, getattr(sent, "message_id", None))
    except Exception as exc:
        logger.debug("Welcome video skipped/failed: %s", exc)


async def log_incoming_update_trace(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    uid = user.id if user else None
    if update.message and update.message.text:
        logger.info("Incoming text uid=%s text_len=%d", uid, len(update.message.text))
    elif update.callback_query:
        logger.info("Incoming callback uid=%s data=%s", uid, update.callback_query.data)


async def start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not user:
        return LANG
    chat_id = update.effective_chat.id
    first_name = user.first_name or "Friend"
    context.user_data["first_name"] = first_name

    await upsert_subscriber_profile(
        telegram_id=user.id,
        first_name=first_name,
        username=user.username,
        is_active=True,
    )
    await send_welcome_video_top(update, context)
    prompt_text = build_language_prompt_text(first_name)
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=prompt_text,
        parse_mode=ParseMode.HTML,
        reply_markup=build_language_keyboard(),
    )
    _track_bot_message(context, chat_id, getattr(sent, "message_id", None))
    return LANG


async def set_language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return LANG
    await query.answer()
    lang = query.data.split(":", 1)[-1]
    if lang not in LANGUAGES:
        lang = "en"

    user = update.effective_user
    first_name = context.user_data.get("first_name") or (user.first_name if user else "Friend")
    context.user_data["lang"] = lang
    if user:
        await upsert_subscriber_profile(
            telegram_id=user.id,
            first_name=first_name,
            username=user.username,
            preferred_language=lang,
        )

    dob_text = build_welcome_dob_text(first_name, lang)
    await safe_edit_or_reply(update, context, dob_text, reply_markup=None, prefer_edit=True)
    return DOB


async def set_dob_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return DOB
    user = update.effective_user
    lang = context.user_data.get("lang") or "en"
    c = copy_for(lang)
    raw = update.message.text.strip()
    norm_dob, status = parse_and_validate_adult_dob(raw)
    if status == "invalid":
        await update.message.reply_text(c["invalid_dob"], parse_mode=ParseMode.HTML)
        return DOB
    if status == "underage":
        await update.message.reply_text(c["underage_18"], parse_mode=ParseMode.HTML)
        return ConversationHandler.END

    context.user_data["dob"] = norm_dob
    if user:
        await upsert_subscriber_profile(telegram_id=user.id, dob=norm_dob, preferred_language=lang)

    back_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_dob"]), callback_data="nav:back_dob")]]
    )
    await update.message.reply_text(
        build_location_step_text(lang),
        parse_mode=ParseMode.HTML,
        reply_markup=back_kb,
    )
    return LOCATION


async def set_location_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return LOCATION
    user = update.effective_user
    lang = context.user_data.get("lang") or "en"
    c = copy_for(lang)
    raw_loc = re.sub(r"\s+", " ", update.message.text.strip())
    if len(raw_loc) < 2 or re.fullmatch(r"[\d\W_]+", raw_loc):
        await update.message.reply_text(c["invalid_loc"], parse_mode=ParseMode.HTML)
        return LOCATION

    city_only = raw_loc.split(",")[-1].strip() if "," in raw_loc else raw_loc
    context.user_data["locality"] = raw_loc
    context.user_data["city"] = city_only

    if user:
        await upsert_subscriber_profile(
            telegram_id=user.id,
            locality=raw_loc,
            city=city_only,
            preferred_language=lang,
        )

    await update.message.reply_text(
        build_rasi_step_text(lang),
        parse_mode=ParseMode.HTML,
        reply_markup=build_rasi_keyboard(lang=lang, include_back=True),
    )
    return RASI


async def _sync_pre_card_profile_and_confirmation(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    telegram_id: int,
    first_name: str,
    lang: str,
    dob: Optional[str],
    raw_location: Optional[str],
    rasi_code: str,
) -> None:
    show_gold, show_weather = await _resolve_gold_weather_flags(telegram_id)
    conf_text, conf_kb = await build_confirmation_payload(
        telegram_id=telegram_id,
        first_name=first_name,
        lang=lang,
        dob=dob,
        raw_location=raw_location,
        rasi_code=rasi_code,
        show_gold_silver=show_gold,
        show_weather=show_weather,
    )
    chat_id = update.effective_chat.id if update.effective_chat else telegram_id
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=conf_text,
        parse_mode=ParseMode.HTML,
        reply_markup=conf_kb,
        disable_web_page_preview=True,
    )
    _track_bot_message(context, chat_id, getattr(sent, "message_id", None))


async def set_rasi_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return RASI
    await query.answer()
    rasi_code = query.data.split(":", 1)[-1].strip().lower()
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    first_name = context.user_data.get("first_name") or row.get("first_name") or user.first_name or "Friend"
    dob = context.user_data.get("dob") or row.get("dob")
    raw_loc = (
        context.user_data.get("locality")
        or context.user_data.get("city")
        or row.get("locality")
        or row.get("city")
        or row.get("location")
        or "Chennai"
    )
    city_only = raw_loc.split(",")[-1].strip() if "," in raw_loc else raw_loc

    context.user_data["rasi"] = rasi_code
    await upsert_subscriber_profile(
        telegram_id=user.id,
        first_name=first_name,
        username=user.username,
        preferred_language=lang,
        dob=dob,
        locality=raw_loc,
        city=city_only,
        rasi=rasi_code,
        is_active=True,
    )
    await _sync_pre_card_profile_and_confirmation(
        update=update,
        context=context,
        telegram_id=user.id,
        first_name=first_name,
        lang=lang,
        dob=dob,
        raw_location=raw_loc,
        rasi_code=rasi_code,
    )
    return ConversationHandler.END


async def _refresh_card_after_profile_change(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    telegram_id: int,
) -> None:
    lang, row = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang") or "en")
    rasi_code = row.get("rasi") or context.user_data.get("rasi") or "mesham"
    raw_loc = row.get("locality") or row.get("city") or row.get("location") or context.user_data.get("locality") or "Chennai"
    show_gold, show_weather = await _resolve_gold_weather_flags(telegram_id, row)

    last_card_chat = context.user_data.get("last_card_chat_id")
    last_card_msg = context.user_data.get("last_card_msg_id")
    if last_card_chat and int(last_card_chat) == int(chat_id) and last_card_msg:
        card_text = await _build_card_message_from_cache(
            rasi_code=rasi_code,
            raw_city=raw_loc,
            lang=lang,
            show_gold_silver=show_gold,
            show_weather=show_weather,
        )
        kb = build_daily_action_keyboard(lang=lang, telegram_id=telegram_id, include_translate=False)
        edited = await edit_existing_card_in_place(context, chat_id, last_card_msg, card_text, kb)
        if edited:
            return


async def open_profile_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    text, kb = await build_profile_view_payload(user.id, lang, row)
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)


async def open_gold_weather_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    show_gold, show_weather = await _resolve_gold_weather_flags(user.id, row)
    text, kb = build_gold_weather_menu(lang, show_gold, show_weather)
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)


async def toggle_gold_weather_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()
    user = update.effective_user
    if not user:
        return
    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    show_gold, show_weather = await _resolve_gold_weather_flags(user.id, row)

    action = query.data.split(":", 1)[-1]
    if action == "toggle_gold":
        show_gold = not show_gold
        await update_single_field(user.id, "show_gold_silver", show_gold)
    elif action == "toggle_weather":
        show_weather = not show_weather
        await update_single_field(user.id, "show_weather", show_weather)

    text, kb = build_gold_weather_menu(lang, show_gold, show_weather)
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)
    chat_id = update.effective_chat.id if update.effective_chat else user.id
    await _refresh_card_after_profile_change(context, chat_id, user.id)


async def open_other_services_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    text = f"{c['other_title']}\n\n{c['other_body']}"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="nav:back_card")]]
    )
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)


async def open_help_feedback_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not user:
        return ConversationHandler.END
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    context.user_data["awaiting_feedback"] = True
    context.user_data["lang"] = lang
    text = f"{c['help_title']}\n\n{c['help_prompt']}"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="nav:back_card")]]
    )
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)
    return FEEDBACK_TEXT


def _build_admin_support_keyboard(ticket_id: str, telegram_id: int, lang: str) -> InlineKeyboardMarkup:
    safe_lang = (lang or "en")[:8]
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    bold_btn("🌐 Translate Original"),
                    callback_data=f"sup_tr:{ticket_id}:{telegram_id}:{safe_lang}",
                ),
                InlineKeyboardButton(
                    bold_btn("✍️ Reply to User"),
                    callback_data=f"sup_rp:{ticket_id}:{telegram_id}:{safe_lang}",
                ),
            ]
        ]
    )


async def save_help_feedback_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return FEEDBACK_TEXT
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    msg_text = update.message.text.strip()
    ticket_id = generate_ticket_id()

    english_translation = ""
    if lang != "en":
        translated = await translate_text_resilient(msg_text, source_lang="auto", target_lang="en")
        if translated and translated.strip().lower() != msg_text.strip().lower():
            english_translation = translated.strip()
    else:
        detected_en = await translate_text_resilient(msg_text, source_lang="auto", target_lang="en")
        if detected_en and detected_en.strip() and detected_en.strip().lower() != msg_text.strip().lower():
            english_translation = detected_en.strip()

    email_sent = await _send_support_email_smtp(
        ticket_id=ticket_id,
        telegram_id=user.id,
        username=user.username or user.full_name or "",
        lang=lang,
        message_text=msg_text,
        english_translation=english_translation,
    )

    try:
        await _insert_support_ticket_record(
            telegram_id=user.id,
            lang=lang,
            message_text=msg_text,
            email_dispatched=email_sent,
            ticket_id=ticket_id,
            category="help_feedback",
        )
    except Exception as exc:
        logger.error("Could not persist support ticket %s to DB: %s", ticket_id, exc)

    admin_chat_id, admin_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    if admin_chat_id:
        admin_lines = [
            f"📩 <b>New Support Ticket:</b> <code>{ticket_id}</code>",
            f"• <b>User:</b> {user.full_name or 'User'} (<code>{user.id}</code>) @{user.username or '—'}",
            f"• <b>Profile Lang:</b> <code>{lang}</code> ({LANG_NAMES_ENGLISH.get(lang, lang)})",
            "",
            f"<b>Original Message:</b>\n{msg_text}",
        ]
        if english_translation:
            admin_lines.extend(["", f"<b>Auto-Translated (EN):</b>\n{english_translation}"])
        admin_lines.extend(["", f"<i>Fallback:</i> <code>/reply {user.id} &lt;message&gt;</code>"])

        try:
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text="\n".join(admin_lines),
                parse_mode=ParseMode.HTML,
                reply_markup=_build_admin_support_keyboard(ticket_id, user.id, lang),
            )
        except Exception as exc:
            logger.error("Failed forwarding support ticket %s to admin chat %s: %s", ticket_id, admin_chat_id, exc)
    elif admin_err:
        logger.warning("Admin support forwarding skipped: %s", admin_err)

    context.user_data["awaiting_feedback"] = False
    await update.message.reply_text(
        c["help_received"].format(ticket_id=ticket_id),
        parse_mode=ParseMode.HTML,
    )
    return ConversationHandler.END


async def admin_support_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()

    parts = query.data.split(":")
    action = parts[0]

    if action == "sup_tr" and len(parts) >= 4:
        ticket_id = parts[1]
        try:
            target_uid = int(parts[2])
        except ValueError:
            target_uid = 0
        user_lang = parts[3] if len(parts) > 3 else "en"

        original_text = ""
        if query.message:
            raw_msg = query.message.text or query.message.caption or ""
            marker = "Original Message:"
            if marker in raw_msg:
                after = raw_msg.split(marker, 1)[1]
                for stop_hdr in ("Auto-Translated (EN):", "Translation:", "Fallback:"):
                    if stop_hdr in after:
                        after = after.split(stop_hdr, 1)[0]
                original_text = after.strip()

        if not original_text:
            ticket_row = await _lookup_ticket_in_db(ticket_id)
            if ticket_row:
                original_text = (ticket_row.get("message_text") or "").strip()
                target_uid = int(ticket_row.get("telegram_id") or target_uid or 0)
                user_lang = ticket_row.get("preferred_language") or user_lang

        if not original_text:
            await query.message.reply_text(f"⚠️ Could not find original text for ticket <code>{ticket_id}</code>.", parse_mode=ParseMode.HTML)
            return

        target_for_admin = "en" if user_lang != "en" else "ta"
        translated = await translate_text_resilient(original_text, source_lang="auto", target_lang=target_for_admin)
        if not translated or translated.strip().lower() == original_text.strip().lower():
            translated = await translate_text_resilient(original_text, source_lang="auto", target_lang="en")

        if not translated or translated.strip().lower() == original_text.strip().lower():
            await query.message.reply_text(
                f"ℹ️ Ticket <code>{ticket_id}</code> text is already in English / untranslated match:\n\n{original_text}",
                parse_mode=ParseMode.HTML,
            )
            return

        await query.message.reply_text(
            f"🌐 <b>Translation [{ticket_id} · uid {target_uid}]:</b>\n\n{translated.strip()}",
            parse_mode=ParseMode.HTML,
        )
        return

    if action == "sup_rp" and len(parts) >= 4:
        ticket_id = parts[1]
        try:
            target_uid = int(parts[2])
        except ValueError:
            target_uid = 0
        user_lang = parts[3] if len(parts) > 3 else "en"

        if not target_uid:
            ticket_row = await _lookup_ticket_in_db(ticket_id)
            if ticket_row:
                target_uid = int(ticket_row.get("telegram_id") or 0)
                user_lang = ticket_row.get("preferred_language") or user_lang

        context.user_data["pending_admin_reply"] = {
            "ticket_id": ticket_id,
            "target_uid": target_uid,
            "user_lang": user_lang,
            "stage": "awaiting_draft",
        }
        lang_name = LANG_NAMES_ENGLISH.get(user_lang, user_lang)
        await query.message.reply_text(
            f"✍️ <b>Reply to User</b> — Ticket <code>{ticket_id}</code> (User <code>{target_uid}</code> · Lang: <b>{lang_name}</b>)\n\n"
            "Type your English reply now and I will show a translation preview before sending.",
            parse_mode=ParseMode.HTML,
        )
        return

    if action == "sup_send" and len(parts) >= 2:
        mode = parts[1]
        draft_state = context.user_data.get("pending_admin_reply") or {}
        target_uid = int(draft_state.get("target_uid") or 0)
        ticket_id = draft_state.get("ticket_id") or "SUPPORT"
        user_lang = draft_state.get("user_lang") or "en"
        en_reply = (draft_state.get("en_text") or "").strip()
        tr_reply = (draft_state.get("tr_text") or "").strip()

        if not target_uid or not en_reply:
            await query.message.reply_text("⚠️ Reply draft expired or missing. Tap <b>✍️ Reply to User</b> again.", parse_mode=ParseMode.HTML)
            return

        final_msg = tr_reply if (mode == "tr" and tr_reply) else en_reply
        await _deliver_bilingual_support_reply(
            context=context,
            target_uid=target_uid,
            reply_text=final_msg,
            ticket_id=ticket_id,
            user_lang=user_lang,
        )
        context.user_data.pop("pending_admin_reply", None)
        await query.message.edit_text(
            f"✅ <b>Sent ({'Translated' if mode == 'tr' and tr_reply else 'English'})</b> for <code>{ticket_id}</code> → User <code>{target_uid}</code>:\n\n{final_msg}",
            parse_mode=ParseMode.HTML,
        )
        return

    if action == "sup_edit":
        draft_state = context.user_data.get("pending_admin_reply") or {}
        draft_state["stage"] = "awaiting_draft"
        context.user_data["pending_admin_reply"] = draft_state
        await query.message.reply_text("✏️ Type your updated English reply now:", parse_mode=ParseMode.HTML)


async def _handle_admin_draft_preview(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    draft = context.user_data.get("pending_admin_reply")
    if not draft or draft.get("stage") != "awaiting_draft":
        return False
    if not update.message or not update.message.text:
        return False

    en_text = update.message.text.strip()
    target_uid = int(draft.get("target_uid") or 0)
    ticket_id = draft.get("ticket_id") or "SUPPORT"
    user_lang = draft.get("user_lang") or "en"
    lang_name = LANG_NAMES_ENGLISH.get(user_lang, user_lang)

    tr_text = en_text
    if user_lang != "en":
        translated = await translate_text_resilient(en_text, source_lang="en", target_lang=user_lang)
        if translated and translated.strip() and translated.strip().lower() != en_text.strip().lower():
            tr_text = translated.strip()

    draft["en_text"] = en_text
    draft["tr_text"] = tr_text
    draft["stage"] = "preview"
    context.user_data["pending_admin_reply"] = draft

    preview_lines = [
        f"🔎 <b>Reply Preview</b> — Ticket <code>{ticket_id}</code> → User <code>{target_uid}</code>",
        "",
        f"<b>Original English:</b>\n{en_text}",
        "",
        f"<b>Translated ({lang_name}):</b>\n{tr_text}",
    ]
    preview_kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(bold_btn("✅ Confirm & Send"), callback_data=f"sup_send:tr:{ticket_id}"),
                InlineKeyboardButton(bold_btn("✏️ Edit Reply"), callback_data=f"sup_edit:{ticket_id}"),
            ],
            [
                InlineKeyboardButton(bold_btn("🌐 Send English Only"), callback_data=f"sup_send:en:{ticket_id}"),
            ],
        ]
    )
    await update.message.reply_text("\n".join(preview_lines), parse_mode=ParseMode.HTML, reply_markup=preview_kb)
    return True


async def _deliver_bilingual_support_reply(
    context: ContextTypes.DEFAULT_TYPE,
    target_uid: int,
    reply_text: str,
    ticket_id: Optional[str] = None,
    user_lang: str = "en",
) -> None:
    prefix = f"💬 <b>Support Reply</b>" + (f" (<code>{ticket_id}</code>)" if ticket_id else "") + ":\n\n"
    await context.bot.send_message(
        chat_id=target_uid,
        text=f"{prefix}{reply_text}",
        parse_mode=ParseMode.HTML,
    )
    if ticket_id:
        await _mark_ticket_replied_in_db(ticket_id)


async def _extract_ticket_and_uid_from_admin_reply(update: Update) -> tuple[Optional[str], Optional[int], str]:
    msg = update.message
    if not msg:
        return None, None, ""
    raw_text = (msg.text or "").strip()
    parts = raw_text.split(maxsplit=2)
    ticket_id: Optional[str] = None
    target_uid: Optional[int] = None
    body_text = ""

    if len(parts) >= 2:
        token = parts[1].strip()
        if TICKET_ID_PATTERN.match(token):
            ticket_id = token.upper()
            row = await _lookup_ticket_in_db(ticket_id)
            if row:
                target_uid = int(row["telegram_id"])
            body_text = parts[2].strip() if len(parts) >= 3 else ""
        else:
            try:
                target_uid = int(token)
                body_text = parts[2].strip() if len(parts) >= 3 else ""
            except ValueError:
                body_text = raw_text.split(maxsplit=1)[1].strip() if " " in raw_text else ""

    if not target_uid and msg.reply_to_message:
        ref_src = msg.reply_to_message.text or msg.reply_to_message.caption or ""
        t_match = re.search(r"\b(TKT-\d{8}-[A-Z0-9]{4})\b", ref_src, re.IGNORECASE)
        if t_match:
            ticket_id = t_match.group(1).upper()
        u_match = re.search(r"\b(\d{6,14})\b", ref_src)
        if u_match:
            target_uid = int(u_match.group(1))
        if not body_text and len(parts) >= 2 and not TICKET_ID_PATTERN.match(parts[1]):
            body_text = raw_text.split(maxsplit=1)[1].strip()

    return ticket_id, target_uid, body_text


async def admin_reply_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    ticket_id, target_uid, body_text = await _extract_ticket_and_uid_from_admin_reply(update)
    if not target_uid or not body_text:
        await update.message.reply_text(
            "Usage: <code>/reply &lt;TELEGRAM_ID_OR_TICKET_ID&gt; &lt;message&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    user_lang, _ = await _get_user_lang_and_row(target_uid, "en")
    await _deliver_bilingual_support_reply(context, target_uid, body_text, ticket_id=ticket_id, user_lang=user_lang)
    await update.message.reply_text(f"✅ Delivered reply to user <code>{target_uid}</code>.", parse_mode=ParseMode.HTML)


async def admin_reply_to_forwarded_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.reply_to_message:
        return
    ref_msg = update.message.reply_to_message
    target_uid: Optional[int] = None
    if ref_msg.forward_from:
        target_uid = ref_msg.forward_from.id
    else:
        txt = ref_msg.text or ref_msg.caption or ""
        m = re.search(r"\b(\d{6,14})\b", txt)
        if m:
            target_uid = int(m.group(1))
    if not target_uid or not update.message.text:
        return
    await _deliver_bilingual_support_reply(context, target_uid, update.message.text.strip())
    await update.message.reply_text(f"✅ Sent to user <code>{target_uid}</code>.", parse_mode=ParseMode.HTML)


async def open_dpdpa_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    text = f"{c['dpdpa_title']}\n\n{c['dpdpa_body']}"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="nav:back_profile")]]
    )
    await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)


async def prompt_delete_data_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_confirm_delete"]), callback_data="dpdpa:confirm_delete")],
            [InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="nav:back_profile")],
        ]
    )
    await safe_edit_or_reply(update, context, c["confirm_delete_body"], reply_markup=kb, prefer_edit=True)


async def confirm_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    await _erase_subscriber_data(user.id)
    context.user_data.clear()
    await safe_edit_or_reply(update, context, c["erased_msg"], reply_markup=None, prefer_edit=True)


async def delete_data_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_confirm_delete"]), callback_data="dpdpa:confirm_delete")],
            [InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data="nav:back_card")],
        ]
    )
    await update.message.reply_text(c["confirm_delete_body"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def start_edit_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ConversationHandler.END
    await query.answer()
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    field = query.data.split(":", 1)[-1]
    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    context.user_data["edit_field"] = field
    context.user_data["lang"] = lang

    if field == "gold_weather":
        await open_gold_weather_panel(update, context)
        return ConversationHandler.END

    if field == "preferred_language":
        await safe_edit_or_reply(update, context, build_language_prompt_text(user.first_name or "Friend"), reply_markup=build_language_keyboard(), prefer_edit=True)
        return EDIT_VALUE

    if field == "rasi":
        await safe_edit_or_reply(update, context, build_rasi_step_text(lang), reply_markup=build_rasi_keyboard(lang=lang, include_back=False), prefer_edit=True)
        return EDIT_VALUE

    prompts = {
        "first_name": "Enter your new Name:",
        "dob": c["step1"],
        "location": c["step2"],
    }
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="nav:back_profile")]])
    await safe_edit_or_reply(update, context, prompts.get(field, "Enter new value:"), reply_markup=kb, prefer_edit=True)
    return EDIT_VALUE


async def finish_edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return EDIT_VALUE
    await query.answer()
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    field = context.user_data.get("edit_field")
    data = query.data
    lang = context.user_data.get("lang") or "en"
    c = copy_for(lang)

    if data.startswith("lang:"):
        new_lang = data.split(":", 1)[-1]
        context.user_data["lang"] = new_lang
        await update_single_field(user.id, "preferred_language", new_lang)
        c_new = copy_for(new_lang)
        await safe_edit_or_reply(update, context, c_new["saved_msg"].format(val=LANGUAGES.get(new_lang, new_lang)), prefer_edit=True)
    elif data.startswith("rasi:"):
        new_rasi = data.split(":", 1)[-1]
        context.user_data["rasi"] = new_rasi
        await update_single_field(user.id, "rasi", new_rasi)
        await safe_edit_or_reply(update, context, c["saved_msg"].format(val=get_rasi_display(new_rasi, lang)), prefer_edit=True)

    context.user_data.pop("edit_field", None)
    await asyncio.sleep(POST_EDIT_CONFIRM_DELAY_SEC)
    chat_id = update.effective_chat.id if update.effective_chat else user.id
    await _refresh_card_after_profile_change(context, chat_id, user.id)
    await open_profile_panel(update, context)
    return ConversationHandler.END


async def handle_free_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    if await _handle_admin_draft_preview(update, context):
        return

    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)

    edit_field = context.user_data.get("edit_field")
    if edit_field:
        raw_val = update.message.text.strip()
        if edit_field == "dob":
            norm_dob, status = parse_and_validate_adult_dob(raw_val)
            if status == "invalid":
                await update.message.reply_text(c["invalid_dob"], parse_mode=ParseMode.HTML)
                return
            if status == "underage":
                await update.message.reply_text(c["underage_18"], parse_mode=ParseMode.HTML)
                context.user_data.pop("edit_field", None)
                return
            await update_single_field(user.id, "dob", norm_dob)
            display_val = norm_dob
        elif edit_field == "location":
            if len(raw_val) < 2:
                await update.message.reply_text(c["invalid_loc"], parse_mode=ParseMode.HTML)
                return
            await update_single_field(user.id, "location", raw_val)
            display_val = await render_localized_locality(raw_val, lang)
        else:
            await update_single_field(user.id, "first_name", raw_val)
            display_val = raw_val

        context.user_data.pop("edit_field", None)
        await update.message.reply_text(c["saved_msg"].format(val=display_val), parse_mode=ParseMode.HTML)
        await asyncio.sleep(POST_EDIT_CONFIRM_DELAY_SEC)
        chat_id = update.effective_chat.id if update.effective_chat else user.id
        await _refresh_card_after_profile_change(context, chat_id, user.id)
        return

    if context.user_data.get("awaiting_feedback"):
        await save_help_feedback_message(update, context)


async def back_navigation_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Optional[int]:
    query = update.callback_query
    if not query or not query.data:
        return None
    await query.answer()
    user = update.effective_user
    if not user:
        return None

    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    c = copy_for(lang)
    nav = query.data.split(":", 1)[-1]

    if nav == "back_lang":
        await safe_edit_or_reply(update, context, build_language_prompt_text(user.first_name or "Friend"), reply_markup=build_language_keyboard(), prefer_edit=True)
        return LANG
    if nav == "back_dob":
        await safe_edit_or_reply(update, context, build_welcome_dob_text(user.first_name or "Friend", lang), reply_markup=None, prefer_edit=True)
        return DOB
    if nav == "back_loc":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_dob"]), callback_data="nav:back_dob")]])
        await safe_edit_or_reply(update, context, build_location_step_text(lang), reply_markup=kb, prefer_edit=True)
        return LOCATION
    if nav == "back_profile":
        text, kb = await build_profile_view_payload(user.id, lang, row)
        await safe_edit_or_reply(update, context, text, reply_markup=kb, prefer_edit=True)
        return ConversationHandler.END
    if nav == "back_card":
        rasi_code = row.get("rasi") or context.user_data.get("rasi") or "mesham"
        raw_loc = row.get("locality") or row.get("city") or row.get("location") or "Chennai"
        show_gold, show_weather = await _resolve_gold_weather_flags(user.id, row)
        chat_id = update.effective_chat.id if update.effective_chat else user.id
        await deliver_card_to_chat(
            context=context,
            chat_id=chat_id,
            rasi_code=rasi_code,
            raw_city=raw_loc,
            lang=lang,
            show_gold_silver=show_gold,
            show_weather=show_weather,
        )
        return ConversationHandler.END
    return None


async def send_sample_card_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    user = update.effective_user
    if not user:
        return
    lang, row = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    rasi_code = row.get("rasi") or context.user_data.get("rasi") or "mesham"
    raw_loc = row.get("locality") or row.get("city") or row.get("location") or "Chennai"
    show_gold, show_weather = await _resolve_gold_weather_flags(user.id, row)
    chat_id = update.effective_chat.id if update.effective_chat else user.id
    await deliver_card_to_chat(
        context=context,
        chat_id=chat_id,
        rasi_code=rasi_code,
        raw_city=raw_loc,
        lang=lang,
        show_gold_silver=show_gold,
        show_weather=show_weather,
        include_translate=(lang != "en"),
        translation_open=False,
        status_label="sent_on_demand",
    )


async def translate_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    base_txt = query.message.text or query.message.caption or ""
    translated = await translate_text_via_google(base_txt, source_lang=lang, target_lang="en")
    kb = build_daily_action_keyboard(lang=lang, telegram_id=user.id, include_translate=True, translation_open=True)
    combined = f"{base_txt}\n\n🌐 <b>English Translation:</b>\n{translated}"
    try:
        if query.message.caption:
            await query.message.edit_caption(caption=combined[:1024], parse_mode=ParseMode.HTML, reply_markup=kb)
        else:
            await query.message.edit_text(text=combined, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
    except Exception as exc:
        logger.debug("translate_callback edit skipped: %s", exc)


async def close_translation_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()
    user = update.effective_user
    if not user:
        return
    lang, _ = await _get_user_lang_and_row(user.id, context.user_data.get("lang") or "en")
    base_txt = query.message.text or query.message.caption or ""
    clean_txt = base_txt.split("\n\n🌐 <b>English Translation:</b>", 1)[0]
    kb = build_daily_action_keyboard(lang=lang, telegram_id=user.id, include_translate=True, translation_open=False)
    try:
        if query.message.caption:
            await query.message.edit_caption(caption=clean_txt[:1024], parse_mode=ParseMode.HTML, reply_markup=kb)
        else:
            await query.message.edit_text(text=clean_txt, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
    except Exception as exc:
        logger.debug("close_translation_callback edit skipped: %s", exc)


async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text="OK", status=200)


async def post_init(application: Application) -> None:
    await ensure_subscribers_schema()
    logger.info("AURA bot post_init completed.")


def build_application() -> Application:
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start_onboarding)],
        states={
            LANG: [CallbackQueryHandler(set_language_callback, pattern=r"^lang:")],
            DOB: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_dob_message),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"),
            ],
            LOCATION: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_location_message),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"),
            ],
            RASI: [
                CallbackQueryHandler(set_rasi_callback, pattern=r"^rasi:"),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"),
            ],
            EDIT_VALUE: [
                CallbackQueryHandler(finish_edit_callback, pattern=r"^(lang|rasi):"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_free_text_input),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"),
            ],
            FEEDBACK_TEXT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_help_feedback_message),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"),
            ],
        },
        fallbacks=[
            CommandHandler("start", start_onboarding),
            CommandHandler("delete_data", delete_data_command),
        ],
        allow_reentry=True,
    )

    app.add_handler(TypeHandler(Update, log_incoming_update_trace), group=-1)
    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("reply", admin_reply_command))
    app.add_handler(CommandHandler("delete_data", delete_data_command))

    app.add_handler(CallbackQueryHandler(send_sample_card_callback, pattern=r"^card:sample$"))
    app.add_handler(CallbackQueryHandler(open_profile_panel, pattern=r"^card:profile$"))
    app.add_handler(CallbackQueryHandler(open_other_services_panel, pattern=r"^card:other$"))
    app.add_handler(CallbackQueryHandler(open_help_feedback_panel, pattern=r"^card:help$"))
    app.add_handler(CallbackQueryHandler(open_dpdpa_panel, pattern=r"^card:privacy$"))
    app.add_handler(CallbackQueryHandler(prompt_delete_data_callback, pattern=r"^card:delete_prompt$"))
    app.add_handler(CallbackQueryHandler(confirm_delete_callback, pattern=r"^dpdpa:confirm_delete$"))
    app.add_handler(CallbackQueryHandler(translate_callback, pattern=r"^card:translate$"))
    app.add_handler(CallbackQueryHandler(close_translation_callback, pattern=r"^card:close_translation$"))

    app.add_handler(CallbackQueryHandler(start_edit_field, pattern=r"^edit:"))
    app.add_handler(CallbackQueryHandler(toggle_gold_weather_callback, pattern=r"^gw:"))
    app.add_handler(CallbackQueryHandler(back_navigation_callback, pattern=r"^nav:back_"))

    app.add_handler(CallbackQueryHandler(admin_support_callback, pattern=r"^sup_(tr|rp|send|edit):"))
    app.add_handler(MessageHandler(filters.REPLY & filters.TEXT & ~filters.COMMAND, admin_reply_to_forwarded_message))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_free_text_input))
    return app


async def _run_async() -> None:
    app = build_application()
    runner = web.AppRunner(web.Application())
    runner.app.router.add_get("/", health_handler)
    runner.app.router.add_get("/health", health_handler)
    runner.app.router.add_get("/healthz", health_handler)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("Health server listening on 0.0.0.0:%s", PORT)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)
    logger.info("AURA bot polling started.")
    try:
        await stop_event.wait()
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        await runner.cleanup()


def main() -> None:
    asyncio.run(_run_async())


if __name__ == "__main__":
    main()
