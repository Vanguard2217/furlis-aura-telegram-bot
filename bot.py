import asyncio
import json
import logging
import os
import random
import re
import signal
import smtplib
import time
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

import aiohttp
import asyncpg
from aiohttp import web
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

# ---------------------------------------------------------------------------
# Logging & Configuration
# ---------------------------------------------------------------------------
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("aura_bot")


def _get_required_env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"{name} environment variable is required.")
    return val


BOT_TOKEN = _get_required_env("TELEGRAM_BOT_TOKEN")
DATABASE_URL = _get_required_env("DATABASE_URL")
PORT = int(os.environ.get("PORT", "10000"))

UPI_GATEWAY_CHECKOUT_URL = os.environ.get("UPI_GATEWAY_CHECKOUT_URL", "https://example.com/upi").strip()
ADMIN_SUPPORT_CHAT_ID = os.environ.get("ADMIN_SUPPORT_CHAT_ID", "").strip()

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_APP_PASSWORD = os.environ.get("SMTP_APP_PASSWORD", "").strip()
SUPPORT_ALERT_EMAIL_TO = os.environ.get("SUPPORT_ALERT_EMAIL_TO", "").strip()

WELCOME_VIDEO_PATH = Path(
    os.environ.get("WELCOME_VIDEO_PATH", "assets/welcome_aura_is_here_to_serve_6s.mp4")
)
WELCOME_VIDEO_WIDTH = int(os.environ.get("WELCOME_VIDEO_WIDTH", "1280"))
WELCOME_VIDEO_HEIGHT = int(os.environ.get("WELCOME_VIDEO_HEIGHT", "720"))
DEITIES_DIR = Path(os.environ.get("DEITIES_DIR", "assets/deities"))

DAY_DEITY_FILENAMES = {
    0: ["mon_shiva.png", "mon_shiva.jpg", "mon_shiva.jpeg", "mon_shiva.webp"],
    1: ["tue_murugan.png", "tue_hanuman.png", "tue_deity.png"],
    2: ["wed_vinayagar.png", "wed_vinayagar.jpg", "wed_vinayagar.jpeg", "wed_vinayagar.webp"],
    3: ["thu_guru.png", "thu_raghavendra.png", "thu_deity.png"],
    4: ["fri_amman.png", "fri_amman.jpg", "fri_amman.jpeg", "fri_amman.webp"],
    5: ["sat_thirumal.png", "sat_thirumal.jpg", "sat_thirumal.jpeg", "sat_thirumal.webp"],
    6: ["sun_surya.png", "sun_deity.png"],
}

DAY_NAMES_LOWER = {
    0: "monday",
    1: "tuesday",
    2: "wednesday",
    3: "thursday",
    4: "friday",
    5: "saturday",
    6: "sunday",
}

DAY_SHORT_LOWER = {
    0: "mon",
    1: "tue",
    2: "wed",
    3: "thu",
    4: "fri",
    5: "sat",
    6: "sun",
}

IST = timezone(timedelta(hours=5, minutes=30))
POST_EDIT_CONFIRM_DELAY_SEC = 1.2
MIN_AGE_YEARS = 18
TICKET_ID_PATTERN = re.compile(r"^TKT-\d{8}-[A-Z0-9]{4}$", re.IGNORECASE)

# Conversation states
LANG, DOB, LOCATION, RASI, EDIT_VALUE, FEEDBACK_TEXT, FOLLOWUP_TEXT = range(7)

DIVIDER_LINE = "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"

CARD_HEADERS = {
    "en": f"<b>ॐ AURA | Daily Morning Grace & Divine Blessings ॐ</b>\n{DIVIDER_LINE}",
    "ta": f"<b>ॐ AURA | காலை அருளும் தெய்வீக ஆசீர்வாதங்களும் ॐ</b>\n{DIVIDER_LINE}",
    "hi": f"<b>ॐ AURA | प्रातः की कृपा और दिव्य आशीर्वाद ॐ</b>\n{DIVIDER_LINE}",
    "te": f"<b>ॐ AURA | ఉదయ కృప మరియు దివ్య ఆశీర్వాదాలు ॐ</b>\n{DIVIDER_LINE}",
    "kn": f"<b>ॐ AURA | ಮುಂಜಾನೆಯ ಕೃಪೆ ಮತ್ತು ದಿವ್ಯ ಆಶೀರ್ವಾದಗಳು ॐ</b>\n{DIVIDER_LINE}",
    "ml": f"<b>ॐ AURA | പ്രഭാത കൃപയും ദിവ്യ അനുഗ്രഹങ്ങളും ॐ</b>\n{DIVIDER_LINE}",
}

CARD_HEADER = CARD_HEADERS["en"]

LANGUAGES = {
    "en": "English",
    "ta": "தமிழ் (Tamil)",
    "hi": "हिन्दी (Hindi)",
    "te": "తెలుగు (Telugu)",
    "kn": "ಕನ್ನಡ (Kannada)",
    "ml": "മലയാളം (Malayalam)",
}

LANG_NAMES_ENGLISH = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
}

# Curated locality/city map (lowercase key -> {lang_code: localized_name})
CURATED_LOCALITY_TRANSLATIONS: dict[str, dict[str, str]] = {
    "chennai": {
        "en": "Chennai",
        "ta": "சென்னை",
        "hi": "चेन्नई",
        "te": "చెన్నై",
        "kn": "ಚೆನ್ನೈ",
        "ml": "ചെന്നൈ",
    },
    "madras": {
        "en": "Chennai",
        "ta": "சென்னை",
        "hi": "चेन्नई",
        "te": "చెన్నై",
        "kn": "ಚೆನ್ನೈ",
        "ml": "ചെന്നൈ",
    },
    "mumbai": {
        "en": "Mumbai",
        "ta": "மும்பை",
        "hi": "मुंबई",
        "te": "ముంబై",
        "kn": "ಮುಂಬೈ",
        "ml": "മുംബൈ",
    },
    "bombay": {
        "en": "Mumbai",
        "ta": "மும்பை",
        "hi": "मुंबई",
        "te": "ముంబై",
        "kn": "ಮುಂಬೈ",
        "ml": "മുംബൈ",
    },
    "delhi": {
        "en": "Delhi",
        "ta": "டெல்லி",
        "hi": "दिल्ली",
        "te": "ఢిల్లీ",
        "kn": "ದೆಹಲಿ",
        "ml": "ഡൽഹി",
    },
    "new delhi": {
        "en": "New Delhi",
        "ta": "புது தில்லி",
        "hi": "नई दिल्ली",
        "te": "న్యూ ఢిల్లీ",
        "kn": "ನವದೆಹಲಿ",
        "ml": "ന്യൂഡൽഹി",
    },
    "bengaluru": {
        "en": "Bengaluru",
        "ta": "பெங்களூரு",
        "hi": "बेंगलुरु",
        "te": "బెంగళూరు",
        "kn": "ಬೆಂಗಳೂರು",
        "ml": "ബെംഗളൂരു",
    },
    "bangalore": {
        "en": "Bengaluru",
        "ta": "பெங்களூரு",
        "hi": "बेंगलुरु",
        "te": "బెంగళూరు",
        "kn": "ಬೆಂಗಳೂರು",
        "ml": "ബെംഗളൂരു",
    },
    "hyderabad": {
        "en": "Hyderabad",
        "ta": "ஹைதராபாத்",
        "hi": "हैदराबाद",
        "te": "హైదరాబాద్",
        "kn": "ಹೈದರಾಬಾದ್",
        "ml": "ഹൈദരാബാദ്",
    },
    "kolkata": {
        "en": "Kolkata",
        "ta": "கொல்கத்தா",
        "hi": "कोलकाता",
        "te": "కోల్‌కతా",
        "kn": "ಕೊಲ್ಕತ್ತಾ",
        "ml": "കൊൽക്കത്ത",
    },
    "pune": {
        "en": "Pune",
        "ta": "புனே",
        "hi": "पुणे",
        "te": "పూణే",
        "kn": "ಪುಣೆ",
        "ml": "പൂനെ",
    },
    "ahmedabad": {
        "en": "Ahmedabad",
        "ta": "அகமதாபாத்",
        "hi": "अहमदाबाद",
        "te": "అహ్మదాబాద్",
        "kn": "ಅಹಮದಾಬಾದ್",
        "ml": "അഹമ്മദാബാദ്",
    },
    "kochi": {
        "en": "Kochi",
        "ta": "கொச்சி",
        "hi": "कोच्चि",
        "te": "కొచ్చి",
        "kn": "ಕೊಚ್ಚಿ",
        "ml": "കൊച്ചി",
    },
    "cochin": {
        "en": "Kochi",
        "ta": "கொச்சி",
        "hi": "कोच्चि",
        "te": "కొచ్చి",
        "kn": "ಕೊಚ್ಚಿ",
        "ml": "കൊച്ചി",
    },
    "coimbatore": {
        "en": "Coimbatore",
        "ta": "கோயம்புத்தூர்",
        "hi": "कोयंबटूर",
        "te": "కోయంబత్తూర్",
        "kn": "ಕೊಯಮತ್ತೂರು",
        "ml": "കോയമ്പത്തൂർ",
    },
    "madurai": {
        "en": "Madurai",
        "ta": "மதுரை",
        "hi": "मदुरै",
        "te": "మదురై",
        "kn": "ಮಧುರೈ",
        "ml": "മധുരൈ",
    },
    "trichy": {
        "en": "Trichy",
        "ta": "திருச்சி",
        "hi": "त्रिची",
        "te": "తిరుచ్చి",
        "kn": "ತಿರುಚ್ಚಿ",
        "ml": "തിരുച്ചി",
    },
    "tiruchirappalli": {
        "en": "Tiruchirappalli",
        "ta": "திருச்சிராப்பள்ளி",
        "hi": "तिरुचिरापल्ली",
        "te": "తిరుచిరాపల్లి",
        "kn": "ತಿರುಚಿರಾಪಳ್ಳಿ",
        "ml": "തിരുച്ചിറപ്പള്ളി",
    },
    "salem": {
        "en": "Salem",
        "ta": "சேலம்",
        "hi": "सलेम",
        "te": "సేలం",
        "kn": "ಸೇಲಂ",
        "ml": "സേലം",
    },
    "tirunelveli": {
        "en": "Tirunelveli",
        "ta": "திருநெல்வேலி",
        "hi": "तिरुनेलवेली",
        "te": "తిరునెల్వేలి",
        "kn": "ತಿರುನಲ್ವೇಲಿ",
        "ml": "തിരുനെൽവേലി",
    },
    "avadi": {
        "en": "Avadi",
        "ta": "ஆவடி",
        "hi": "आवडी",
        "te": "ఆవడి",
        "kn": "ಆವಡಿ",
        "ml": "ആവഡി",
    },
    "ambattur": {
        "en": "Ambattur",
        "ta": "அம்பத்தூர்",
        "hi": "अंबत्तूर",
        "te": "అంబత్తూరు",
        "kn": "ಅಂಬತ್ತೂರು",
        "ml": "അമ്പത്തൂർ",
    },
    "tambaram": {
        "en": "Tambaram",
        "ta": "தாம்பரம்",
        "hi": "तांबरम",
        "te": "తాంబరం",
        "kn": "ತಾಂಬರಂ",
        "ml": "താംബരം",
    },
    "velachery": {
        "en": "Velachery",
        "ta": "வேளச்சேரி",
        "hi": "वेलाचेरी",
        "te": "వేళచ్చేరి",
        "kn": "ವೇಲಚೇರಿ",
        "ml": "വേളച്ചേരി",
    },
    "anna nagar": {
        "en": "Anna Nagar",
        "ta": "அண்ணா நகர்",
        "hi": "अन्ना नगर",
        "te": "అన్నా నగర్",
        "kn": "ಅಣ್ಣಾ ನಗರ",
        "ml": "അണ്ണാ നഗർ",
    },
    "t nagar": {
        "en": "T. Nagar",
        "ta": "தி. நகர்",
        "hi": "टी. नगर",
        "te": "టి. నగర్",
        "kn": "ಟಿ. ನಗರ",
        "ml": "ടി. നഗർ",
    },
    "t. nagar": {
        "en": "T. Nagar",
        "ta": "தி. நகர்",
        "hi": "टी. नगर",
        "te": "టి. నగర్",
        "kn": "ಟಿ. ನಗರ",
        "ml": "ടി. നഗർ",
    },
    "mylapore": {
        "en": "Mylapore",
        "ta": "மயிலாப்பூர்",
        "hi": "मायलापुर",
        "te": "మైలాపూర్",
        "kn": "ಮೈಲಾಪುರ",
        "ml": "മൈലാപ്പൂർ",
    },
    "porur": {
        "en": "Porur",
        "ta": "போரூர்",
        "hi": "पोरूर",
        "te": "పోరూర్",
        "kn": "ಪೊರೂರ್",
        "ml": "പോരൂർ",
    },
    "chromepet": {
        "en": "Chromepet",
        "ta": "குரோம்பேட்டை",
        "hi": "क्रोमपेट",
        "te": "క్రోంపేట",
        "kn": "ಕ್ರೋಂಪೇಟೆ",
        "ml": "ക്രോംപേട്ട്",
    },
    "guindy": {
        "en": "Guindy",
        "ta": "கிண்டி",
        "hi": "गिंडी",
        "te": "గిండి",
        "kn": "ಗಿಂಡಿ",
        "ml": "ഗിണ്ടി",
    },
    "jones rd": {
        "en": "Jones Rd",
        "ta": "ஜோன்ஸ் சாலை",
        "hi": "जोन्स रोड",
        "te": "జోన్స్ రోడ్",
        "kn": "ಜೋನ್ಸ್ ರೋಡ್",
        "ml": "ജോൺസ് റോഡ്",
    },
    "jones road": {
        "en": "Jones Road",
        "ta": "ஜோன்ஸ் சாலை",
        "hi": "जोन्स रोड",
        "te": "జోన్స్ రోడ్",
        "kn": "ಜೋನ್ಸ್ ರೋಡ್",
        "ml": "ജോൺസ് റോഡ്",
    },
    "adyar": {
        "en": "Adyar",
        "ta": "அடையாறு",
        "hi": "अड्यार",
        "te": "అడయార్",
        "kn": "ಅಡ್ಯಾರ್",
        "ml": "അഡയാർ",
    },
    "bandra": {
        "en": "Bandra",
        "ta": "பாந்த்ரா",
        "hi": "बांद्रा",
        "te": "బాంద్రా",
        "kn": "ಬಾಂದ್ರಾ",
        "ml": "ബാന്ദ്ര",
    },
    "connaught place": {
        "en": "Connaught Place",
        "ta": "கன்னாட் பிளேஸ்",
        "hi": "कनॉट प्लेस",
        "te": "కన్నాట్ ప్లేస్",
        "kn": "ಕನ್ನಾಟ್ ಪ್ಲೇಸ್",
        "ml": "കൊണാട്ട് പ്ലേസ്",
    },
    "indiranagar": {
        "en": "Indiranagar",
        "ta": "இந்திரா நகர்",
        "hi": "इंदिरानगर",
        "te": "ఇందిరానగర్",
        "kn": "ಇಂದಿರಾನಗರ",
        "ml": "ഇന്ദിരാനഗർ",
    },
}

CITY_BULLION_REGION_MAP: dict[str, str] = {
    "chennai": "TAMIL_NADU",
    "madras": "TAMIL_NADU",
    "coimbatore": "TAMIL_NADU",
    "madurai": "TAMIL_NADU",
    "trichy": "TAMIL_NADU",
    "tiruchirappalli": "TAMIL_NADU",
    "salem": "TAMIL_NADU",
    "tirunelveli": "TAMIL_NADU",
    "avadi": "TAMIL_NADU",
    "ambattur": "TAMIL_NADU",
    "tambaram": "TAMIL_NADU",
    "velachery": "TAMIL_NADU",
    "anna nagar": "TAMIL_NADU",
    "t nagar": "TAMIL_NADU",
    "t. nagar": "TAMIL_NADU",
    "mylapore": "TAMIL_NADU",
    "porur": "TAMIL_NADU",
    "chromepet": "TAMIL_NADU",
    "guindy": "TAMIL_NADU",
    "jones rd": "TAMIL_NADU",
    "jones road": "TAMIL_NADU",
    "adyar": "TAMIL_NADU",
    "mumbai": "MAHARASHTRA",
    "bombay": "MAHARASHTRA",
    "pune": "MAHARASHTRA",
    "bandra": "MAHARASHTRA",
    "delhi": "DELHI",
    "new delhi": "DELHI",
    "connaught place": "DELHI",
    "bengaluru": "KARNATAKA",
    "bangalore": "KARNATAKA",
    "indiranagar": "KARNATAKA",
    "hyderabad": "TELANGANA",
    "kolkata": "WEST_BENGAL",
    "ahmedabad": "GUJARAT",
    "kochi": "KERALA",
    "cochin": "KERALA",
}

WOW_LABELS = {
    "en": "WoW [Words of Wisdom]",
    "ta": "WoW [ஞான மொழிகள்]",
    "hi": "WoW [ज्ञान की बातें]",
    "te": "WoW [జ్ఞాన వాక్కులు]",
    "kn": "WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]",
    "ml": "WoW [ജ്ഞാനവാക്കുകൾ]",
}

QUOTE_LABELS = {
    "en": "Quote",
    "ta": "பொன்மொழி",
    "hi": "अनमोल वचन",
    "te": "సూక్తి",
    "kn": "ನುಡಿಮುತ್ತು",
    "ml": "സന്ദേശം",
}

BLESSING_WITH_LABELS = {
    "en": "Daily Blessing",
    "ta": "தினசரி ஆசீர்வாதம்",
    "hi": "दैनिक आशीर्वाद",
    "te": "రోజువారీ ఆశీర్వాదం",
    "kn": "ದೈನಂದಿನ ಆಶೀರ್ವಾದ",
    "ml": "ദൈനംദിന അനുഗ്രഹം",
}

GOLD_RATE_LABELS = {
    "en": "Gold Rate",
    "ta": "தங்கம் விலை",
    "hi": "सोना भाव",
    "te": "బంగారం ధర",
    "kn": "ಚಿನ್ನ ದರ",
    "ml": "സ്വർണ്ണ നിരക്ക്",
}

SILVER_RATE_LABELS = {
    "en": "Silver Rate",
    "ta": "வெள்ளி விலை",
    "hi": "चांदी भाव",
    "te": "వెండి ధర",
    "kn": "ಬೆಳ್ಳಿ ದರ",
    "ml": "വെള്ളി നിരക്ക്",
}

RASI_SYMBOLS = {
    "mesham": ("🐏", "♈"),
    "rishabam": ("🐂", "♉"),
    "mithunam": ("👯", "♊"),
    "kadagam": ("🦀", "♋"),
    "simmam": ("🦁", "♌"),
    "kanni": ("🌾", "♍"),
    "thulam": ("⚖️", "♎"),
    "vrischikam": ("🦂", "♏"),
    "dhanusu": ("🏹", "♐"),
    "magaram": ("🐐", "♑"),
    "kumbam": ("🏺", "♒"),
    "meenam": ("🐟", "♓"),
}

BUILT_IN_DEITY_7DAY: dict[str, dict[str, str]] = {
    "mon": {
        "en": "🪔 <b>Monday: 🔱 Lord Shiva Blessing 🔱</b>\n<i>🙏 Om Namah Shivaya 🙏</i> May Lord Chandrashekhara bless your mind with stillness, clarity, and inner strength today.",
        "ta": "🪔 <b>திங்கள்: 🔱 சிவபெருமான் அருள் 🔱</b>\n<i>🙏 ஓம் நம சிவாய 🙏</i> சந்திரசேகரப் பெருமான் இன்று உங்கள் மனதில் அமைதியும் தெளிவும் ஆற்றலும் பெருக அருளட்டும்.",
        "hi": "🪔 <b>सोमवार: 🔱 भगवान शिव आशीर्वाद 🔱</b>\n<i>🙏 ॐ नमः शिवाय 🙏</i> भगवान चंद्रशेखर आज आपके मन को शांति, स्पष्टता और आंतरिक शक्ति प्रदान करें।",
        "te": "🪔 <b>సోమవారం: 🔱 పరమశివుని ఆశీస్సులు 🔱</b>\n<i>🙏 ఓం నమః శివాయ 🙏</i> చంద్రశేఖర స్వామి నేడు మీ మనస్సుకు ప్రశాంతత, స్పష్టత మరియు ఆత్మబలం ప్రసాదించాలి.",
        "kn": "🪔 <b>ಸೋಮವಾರ: 🔱 ಶಿವನ ಆಶೀರ್ವಾದ 🔱</b>\n<i>🙏 ಓಂ ನಮಃ ಶಿವಾಯ 🙏</i> ಭಗವಾನ್ ಚಂದ್ರಶೇಖರ ಇಂದು ನಿಮ್ಮ ಮನಸ್ಸಿಗೆ ಶಾಂತಿ, ಸ್ಪಷ್ಟತೆ ಮತ್ತು ಆತ್ಮಬಲ ನೀಡಲಿ.",
        "ml": "🪔 <b>തിങ്കൾ: 🔱 പരമശിവന്റെ അനുഗ്രഹം 🔱</b>\n<i>🙏 ഓം നമഃ ശിവായ 🙏</i> ഭഗവാൻ ചന്ദ്രശേഖരൻ ഇന്ന് നിങ്ങളുടെ മനസ്സിന് സമാധാനവും വ്യക്തതയും ശക്തിയും നൽകട്ടെ.",
    },
    "tue": {
        "en": "🪔 <b>Tuesday: 🦚 Lord Murugan Blessing 🦚 \❗️/ Hanuman Blessing \❗️/</b>\n<i>🙏 Om Saravanabhava 🙏 || 🙏 Om Hanumate Namaha 🙏</i> May courage, protection, and decisive energy remove every obstacle in your path.",
        "ta": "🪔 <b>செவ்வாய்: 🦚 முருகப்பெருமான் அருள் 🦚 \❗️/ அனுமன் அருள் \❗️/</b>\n<i>🙏 ஓம் சரவணபவ 🙏 || 🙏 ஓம் ஹனுமதே நமஹ 🙏</i> துணிச்சலும் பாதுகாப்பும் வெற்றியும் உங்கள் பாதையில் உள்ள அனைத்து தடைகளையும் நீக்கட்டும்.",
        "hi": "🪔 <b>मंगलवार: 🦚 भगवान मुरुगन आशीर्वाद 🦚 \❗️/ हनुमान आशीर्वाद \❗️/</b>\n<i>🙏 ॐ शरवणभव 🙏 || 🙏 ॐ हनुमते नमः 🙏</i> साहस, सुरक्षा और निर्णायक ऊर्जा आपके मार्ग की हर बाधा को दूर करे।",
        "te": "🪔 <b>మంగళవారం: 🦚 సుబ్రహ్మణ్య స్వామి ఆశీస్సులు 🦚 \❗️/ హనుమాన్ ఆశీస్సులు \❗️/</b>\n<i>🙏 ఓం శరవణభవ 🙏 || 🙏 ఓం హనుమతే నమః 🙏</i> ధైర్యం, రక్షణ మరియు నిర్ణయాత్మక శక్తి మీ మార్గంలోని ప్రతి అడ్డంకిని తొలగించాలి.",
        "kn": "🪔 <b>ಮಂಗಳವಾರ: 🦚 ಸುಬ್ರಹ್ಮಣ್ಯ ಆಶೀರ್ವಾದ 🦚 \❗️/ ಹನುಮಾನ್ ಆಶೀರ್ವಾದ \❗️/</b>\n<i>🙏 ಓಂ ಶರವಣಭವ 🙏 || 🙏 ಓಂ ಹನುಮತೇ ನಮಃ 🙏</i> ಧೈರ್ಯ, ರಕ್ಷಣೆ ಮತ್ತು ದೃಢ ಶಕ್ತಿ ನಿಮ್ಮ ಹಾದಿಯ ಪ್ರತಿಯೊಂದು ಅಡೆತಡೆಯನ್ನು ನಿವಾರಿಸಲಿ.",
        "ml": "🪔 <b>ചൊവ്വ: 🦚 സുബ്രഹ്മണ്യ സ്വാമി അനുഗ്രഹം 🦚 \❗️/ ഹനുമാൻ അനുഗ്രഹം \❗️/</b>\n<i>🙏 ഓം ശരവണഭവ 🙏 || 🙏 ഓം ഹനുമതേ നമഃ 🙏</i> ധൈര്യവും സംരക്ഷണവും നിശ്ചയദാർഢ്യവും നിങ്ങളുടെ പാതയിലെ എല്ലാ തടസ്സങ്ങളും നീക്കട്ടെ.",
    },
    "wed": {
        "en": "🪔 <b>Wednesday: 🥟 Lord Vinayagar Blessing 🥟 🪈 Krishna Blessing 🪈</b>\n<i>🙏 Om Gam Ganapataye Namaha 🙏 || 🙏 Om Namo Bhagavate Vasudevaya 🙏</i> May wisdom, harmony, and prosperous progress guide every decision today.",
        "ta": "🪔 <b>புதன்: 🥟 விநாயகப் பெருமான் அருள் 🥟 🪈 கிருஷ்ணர் அருள் 🪈</b>\n<i>🙏 ஓம் கம் கணபதயே நமஹ 🙏 || 🙏 ஓம் நமோ பகவதே வாசுதேவாய 🙏</i> விவேகமும் நல்லிணக்கமும் வளமான முன்னேற்றமும் இன்று உங்கள் ஒவ்வொரு முடிவையும் வழிநடத்தட்டும்.",
        "hi": "🪔 <b>बुधवार: 🥟 भगवान विनायक आशीर्वाद 🥟 🪈 श्रीकृष्ण आशीर्वाद 🪈</b>\n<i>🙏 ॐ गं गणपतये नमः 🙏 || 🙏 ॐ नमो भगवते वासुदेवाय 🙏</i> विवेक, सामंजस्य और समृद्ध प्रगति आज आपके हर निर्णय का मार्गदर्शन करे।",
        "te": "🪔 <b>బుధవారం: 🥟 వినాయక స్వామి ఆశీస్సులు 🥟 🪈 శ్రీకృష్ణుని ఆశీస్సులు 🪈</b>\n<i>🙏 ఓం గం గణపతయే నమః 🙏 || 🙏 ఓం నమో భగవతే వాసుదేవాయ 🙏</i> వివేకం, సామరస్యం మరియు శ్రేయస్సు నేడు మీ ప్రతి నిర్ణయాన్ని నడిపించాలి.",
        "kn": "🪔 <b>ಬುಧವಾರ: 🥟 ವಿನಾಯಕ ಆಶೀರ್ವಾದ 🥟 🪈 ಶ್ರೀಕೃಷ್ಣ ಆಶೀರ್ವಾದ 🪈</b>\n<i>🙏 ಓಂ ಗಂ ಗಣಪತಯೇ ನಮಃ 🙏 || 🙏 ಓಂ ನಮೋ ಭಗವತೇ ವಾಸುದೇವಾಯ 🙏</i> ವಿವೇಕ, ಸಾಮರಸ್ಯ ಮತ್ತು ಸಮೃದ್ಧ ಪ್ರಗತಿ ಇಂದು ನಿಮ್ಮ ಪ್ರತಿಯೊಂದು ನಿರ್ಧಾರವನ್ನು ಮುನ್ನಡೆಸಲಿ.",
        "ml": "🪔 <b>ബുധൻ: 🥟 വിനായക അനുഗ്രഹം 🥟 🪈 ശ്രീകൃഷ്ണ അനുഗ്രഹം 🪈</b>\n<i>🙏 ഓം ഗം ഗണപതയേ നമഃ 🙏 || 🙏 ഓം നമോ ഭഗവതേ വാസുദേവായ 🙏</i> വിവേകവും ഐക്യവും ഐശ്വര്യപൂർണ്ണമായ പുരോഗതിയും ഇന്ന് നിങ്ങളുടെ ഓരോ തീരുമാനത്തെയും നയിക്കട്ടെ.",
    },
    "thu": {
        "en": "🪔 <b>Thursday: \❗️/ Lord Vishnu Blessing \❗️/ 📜 Sri Dakshinamurthy Blessing 📜</b>\n<i>🙏 Om Namo Narayanaya 🙏 || 🙏 Om Dakshinamurtaye Namaha 🙏</i> May divine grace illuminate your intellect and bring wise counsel into your day.",
        "ta": "🪔 <b>வியாழன்: \❗️/ மகாவிஷ்ணு அருள் \❗️/ 📜 ஸ்ரீ தட்சிணாமூர்த்தி அருள் 📜</b>\n<i>🙏 ஓம் நமோ நாராயணாய 🙏 || 🙏 ஓம் தட்சிணாமூர்த்தயே நமஹ 🙏</i> தெய்வீக அருள் உங்கள் அறிவை ஒளிரச் செய்து இன்று நல்வழி காட்டட்டும்.",
        "hi": "🪔 <b>गुरुवार: \❗️/ भगवान विष्णु आशीर्वाद \❗️/ 📜 श्री दक्षिणामूर्ति आशीर्वाद 📜</b>\n<i>🙏 ॐ नमो नारायणाय 🙏 || 🙏 ॐ दक्षिणामूर्तये नमः 🙏</i> दिव्य कृपा आपकी बुद्धि को प्रकाशित करे और आपके दिन में सद्बुद्धि लाए।",
        "te": "🪔 <b>గురువారం: \❗️/ శ్రీ మహావిష్ణువు ఆశీస్సులు \❗️/ 📜 శ్రీ దక్షిణామూర్తి ఆశీస్సులు 📜</b>\n<i>🙏 ఓం నమో నారాయణాయ 🙏 || 🙏 ఓం దక్షిణామూర్తయే నమః 🙏</i> దైవ కృప మీ బుద్ధిని ప్రకాశింపజేసి నేడు సద్బుద్ధిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಗುರುವಾರ: \❗️/ ಶ್ರೀ ಮಹಾವಿಷ್ಣು ಆಶೀರ್ವಾದ \❗️/ 📜 ಶ್ರೀ ದಕ್ಷಿಣಾಮೂರ್ತಿ ಆಶೀರ್ವಾದ 📜</b>\n<i>🙏 ಓಂ ನಮೋ ನಾರಾಯಣಾಯ 🙏 || 🙏 ಓಂ ದಕ್ಷಿಣಾಮೂರ್ತಯೇ ನಮಃ 🙏</i> ದೈವ ಕೃಪೆ ನಿಮ್ಮ ಬುದ್ಧಿಯನ್ನು ಬೆಳಗಿಸಿ ಇಂದು ಸನ್ಮಾರ್ಗ ತೋರಲಿ.",
        "ml": "🪔 <b>വ്യാഴം: \❗️/ മഹാവിഷ്ണു അനുഗ്രഹം \❗️/ 📜 ശ്രീ ദക്ഷിണാമൂർത്തി അനുഗ്രഹം 📜</b>\n<i>🙏 ഓം നമോ നാരായണായ 🙏 || 🙏 ഓം ദക്ഷിണാമൂർത്തയേ നമഃ 🙏</i> ദിവ്യാനുഗ്രഹം നിങ്ങളുടെ ബുദ്ധിയെ പ്രകാശിപ്പിക്കുകയും ഇന്ന് നല്ല ഉപദേശം നൽകുകയും ചെയ്യട്ടെ.",
    },
    "fri": {
        "en": "🪔 <b>Friday: 🪷 Goddess Mahalakshmi Blessing 🪷 🔱 Parashakti Blessing 🔱</b>\n<i>🙏 Om Dum Durgayei Namaha 🙏 || 🙏 Om Shreem Mahalakshmyai Namaha 🙏</i> May abundance, grace, and family well-being fill your home today.",
        "ta": "🪔 <b>வெள்ளி: 🪷 ஸ்ரீ மகாலட்சுமி அருள் 🪷 🔱 பராசக்தி அருள் 🔱</b>\n<i>🙏 ஓம் தும் துர்காயை நமஹ 🙏 || 🙏 ஓம் ஸ்ரீம் மகாலட்சுமியை நமஹ 🙏</i> ஐஸ்வர்யமும் அருளும் குடும்ப நலமும் இன்று உங்கள் இல்லத்தில் நிறையட்டும்.",
        "hi": "🪔 <b>शुक्रवार: 🪷 देवी महालक्ष्मी आशीर्वाद 🪷 🔱 पराशक्ति आशीर्वाद 🔱</b>\n<i>🙏 ॐ दुं दुर्गायै नमः 🙏 || 🙏 ॐ श्रीं महालक्ष्म्यै नमः 🙏</i> समृद्धि, कृपा और पारिवारिक कल्याण आज आपके घर को आलोकित करें।",
        "te": "🪔 <b>శుక్రవారం: 🪷 శ్రీ మహాలక్ష్మి ఆశీస్సులు 🪷 🔱 పరాశక్తి ఆశీస్సులు 🔱</b>\n<i>🙏 ఓం దుం దుర్గాయై నమః 🙏 || 🙏 ఓం శ్రీం మహాలక్ష్మ్యై నమః 🙏</i> ఐశ్వర్యం, అనుగ్రహం మరియు కుటుంబ శ్రేయస్సు నేడు మీ ఇంట నిండాలి.",
        "kn": "🪔 <b>ಶುಕ್ರವಾರ: 🪷 ಶ್ರೀ ಮಹಾಲಕ್ಷ್ಮಿ ಆಶೀರ್ವಾದ 🪷 🔱 ಪರಾಶಕ್ತಿ ಆಶೀರ್ವಾದ 🔱</b>\n<i>🙏 ಓಂ ದುಂ ದುರ್ಗಾಯೈ ನಮಃ 🙏 || 🙏 ಓಂ ಶ್ರೀಂ ಮಹಾಲಕ್ಷ್ಮ್ಯೈ ನಮಃ 🙏</i> ಸಮೃದ್ಧಿ, ಅನುಗ್ರಹ ಮತ್ತು ಕುಟುಂಬದ ಯೋಗಕ್ಷೇಮ ಇಂದು ನಿಮ್ಮ ಮನೆಯನ್ನು ತುಂಬಲಿ.",
        "ml": "🪔 <b>വെള്ളി: 🪷 ശ്രീ മഹാലക്ഷ്മി അനുഗ്രഹം 🪷 🔱 പരാശക്തി അനുഗ്രഹം 🔱</b>\n<i>🙏 ഓം ദും ദുർഗ്ഗായൈ നമഃ 🙏 || 🙏 ഓം ശ്രീം മഹാലക്ഷ്മ്യൈ നമഃ 🙏</i> ഐശ്വര്യവും അനുഗ്രഹവും കുടുംബക്ഷേമവും ഇന്ന് നിങ്ങളുടെ ഭവനത്തിൽ നിറയട്ടെ.",
    },
    "sat": {
        "en": "🪔 <b>Saturday: \❗️/ Lord Venkateswara Blessing \❗️/</b>\n<i>🙏 Om Namo Venkatesaya 🙏</i> May Govinda's compassion steady your efforts and bless your perseverance with lasting peace.",
        "ta": "🪔 <b>சனி: \❗️/ ஸ்ரீ வெங்கடேசப் பெருமாள் அருள் \❗️/</b>\n<i>🙏 ஓம் நமோ வெங்கடேசாய 🙏</i> கோவிந்தனின் கருணை உங்கள் முயற்சிகளை உறுதிப்படுத்தி நிலையான அமைதியைத் தரட்டும்.",
        "hi": "🪔 <b>शनिवार: \❗️/ भगवान वेंकटेश्वर आशीर्वाद \❗️/</b>\n<i>🙏 ॐ नमो वेंकटेशाय 🙏</i> गोविंद की करुणा आपके प्रयासों को स्थिरता दे और आपके धैर्य को स्थायी शांति प्रदान करे।",
        "te": "🪔 <b>శనివారం: \❗️/ శ్రీ వేంకటేశ్వర స్వామి ఆశీస్సులు \❗️/</b>\n<i>🙏 ఓం నమో వేంకటేశాయ 🙏</i> గోవిందుని కరుణ మీ ప్రయత్నాలకు స్థిరత్వాన్ని ఇచ్చి శాశ్వత శాంతిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಶನಿವಾರ: \❗️/ ಶ್ರೀ ವೆಂಕಟೇಶ್ವರ ಆಶೀರ್ವಾದ \❗️/</b>\n<i>🙏 ಓಂ ನಮೋ ವೆಂಕಟೇಶಾಯ 🙏</i> ಗೋವಿಂದನ ಕರುಣೆ ನಿಮ್ಮ ಪ್ರಯತ್ನಗಳನ್ನು ಸ್ಥಿರಗೊಳಿಸಿ ಶಾಶ್ವತ ಶಾಂತಿಯನ್ನು ನೀಡಲಿ.",
        "ml": "🪔 <b>ശനി: \❗️/ ശ്രീ വെങ്കടേശ്വര അനുഗ്രഹം \❗️/</b>\n<i>🙏 ഓം നമോ വെങ്കടേശായ 🙏</i> ഗോവിന്ദന്റെ കരുണ നിങ്ങളുടെ പരിശ്രമങ്ങൾക്ക് സ്ഥിരതയും ശാശ്വത സമാധാനവും നൽകട്ടെ.",
    },
    "sun": {
        "en": "🪔 <b>Sunday: ☀️ 🙏 Lord Surya Narayana Blessing 🙏 ☀️</b>\n<i>🙏 Om Suryaya Namaha 🙏</i> May the radiant grace of Surya Narayana bless you with vitality, good health, and clarity.",
        "ta": "🪔 <b>ஞாயிறு: ☀️ 🙏 ஸ்ரீ சூரிய நாராயணர் அருள் 🙏 ☀️</b>\n<i>🙏 ஓம் சூர்யாய நமஹ 🙏</i> சூரிய நாராயணரின் ஒளிமயமான அருள் உங்களுக்கு ஆரோக்கியமும் புத்துணர்ச்சியும் தெளிவும் தரட்டும்.",
        "hi": "🪔 <b>रविवार: ☀️ 🙏 भगवान सूर्यनारायण आशीर्वाद 🙏 ☀️</b>\n<i>🙏 ॐ सूर्याय नमः 🙏</i> भगवान सूर्यनारायण की तेजस्वी कृपा आपको स्फूर्ति, उत्तम स्वास्थ्य और स्पष्टता प्रदान करे।",
        "te": "🪔 <b>ఆదివారం: ☀️ 🙏 శ్రీ సూర్యనారాయణ ఆశీస్సులు 🙏 ☀️</b>\n<i>🙏 ఓం సూర్యాయ నమః 🙏</i> సూర్యనారాయణుని తేజోమయ అనుగ్రహం మీకు ఉత్సాహం, ఆరోగ్యం మరియు స్పష్టతను ప్రసాదించాలి.",
        "kn": "🪔 <b>ಭಾನುವಾರ: ☀️ 🙏 ಶ್ರೀ ಸೂರ್ಯನಾರಾಯಣ ಆಶೀರ್ವಾದ 🙏 ☀️</b>\n<i>🙏 ಓಂ ಸೂರ್ಯಾಯ ನಮಃ 🙏</i> ಸೂರ್ಯನಾರಾಯಣನ ತೇಜಸ್ವಿ ಕೃಪೆ ನಿಮಗೆ ಚೈತನ್ಯ, ಉತ್ತಮ ಆರೋಗ್ಯ ಮತ್ತು ಸ್ಪಷ್ಟತೆಯನ್ನು ನೀಡಲಿ.",
        "ml": "🪔 <b>ഞായർ: ☀️ 🙏 ശ്രീ സൂര്യനാരായണ അനുഗ്രഹം 🙏 ☀️</b>\n<i>🙏 ഓം സൂര്യായ നമഃ 🙏</i> സൂര്യനാരായണന്റെ തേജസ്സാർന്ന അനുഗ്രഹം നിങ്ങൾക്ക് ഊർജ്ജവും ആരോഗ്യവും വ്യക്തതയും നൽകട്ടെ.",
    },
}

LOCALIZED_CARD_DEFAULTS = {
    "en": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["en"],
        "wow": "✨ <b>WoW [Words of Wisdom]:</b> Stay steady and focused today.",
        "ausp": "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b> Morning 06:00–07:30 AM",
        "gold": "🟡 <b>Gold Rate ⚪️ Silver Rate [As of {date}]:</b> Updating shortly",
        "weather": "🌦 <b>Weather [Plan Your Day]:</b> Pleasant morning breeze",
        "quote": '🌟 <b>Quote:</b>\n"You have a right to perform your prescribed duty, but never to its fruits." — <i>Bhagavad Gita (2.47)</i>',
    },
    "ta": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["ta"],
        "wow": "✨ <b>WoW [ஞான மொழிகள்]:</b> இன்று அமைதியுடனும் தெளிவான கவனத்துடனும் செயல்படுங்கள்.",
        "ausp": "⏰ <b>நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]:</b> காலை 06:00–07:30 AM",
        "gold": "🟡 <b>தங்கம் விலை ⚪️ வெள்ளி விலை [{date} நிலவரப்படி]:</b> விரைவில் புதுப்பிக்கப்படும்",
        "weather": "🌦 <b>வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]:</b> இனிமையான காலை தென்றல்",
        "quote": '🌟 <b>பொன்மொழி:</b>\n"கடமையைச் செய்வதற்கே உனக்கு அதிகாரம் உண்டு; அதன் பலன்களில் ஒருபோதும் இல்லை." — <i>பகவத் கீதை (2.47)</i>',
    },
    "hi": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["hi"],
        "wow": "✨ <b>WoW [ज्ञान की बातें]:</b> आज शांत मन और एकाग्रता के साथ आगे बढ़ें।",
        "ausp": "⏰ <b>शुभ समय [अपने निर्णयों की योजना बनाएं]:</b> प्रातः 06:00–07:30 AM",
        "gold": "🟡 <b>सोना भाव ⚪️ चांदी भाव [{date} तक]:</b> शीघ्र अपडेट हो रहा है",
        "weather": "🌦 <b>मौसम [दिन की योजना]:</b> सुहावनी सुबह की हवा",
        "quote": '🌟 <b>अनमोल वचन:</b>\n"कर्म करने में ही तुम्हारा अधिकार है, उसके फलों में कभी नहीं।" — <i>भगवद्गीता (2.47)</i>',
    },
    "te": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["te"],
        "wow": "✨ <b>WoW [జ్ఞాన వాక్కులు]:</b> నేడు ప్రశాంతంగా మరియు స్పష్టమైన దృష్టితో ముందుకు సాగండి.",
        "ausp": "⏰ <b>శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]:</b> ఉదయం 06:00–07:30 AM",
        "gold": "🟡 <b>బంగారం ధర ⚪️ వెండి ధర [{date} నాటికి]:</b> త్వరలో నవీకరించబడుతుంది",
        "weather": "🌦 <b>వాతావరణం [రోజు ప్రణాళిక]:</b> ఆహ్లాదకరమైన ఉదయపు గాలి",
        "quote": '🌟 <b>సూక్తి:</b>\n"నీ విధిని నిర్వర్తించే హక్కు మాత్రమే నీకు ఉంది, ఫలితాలపై ఎన్నడూ లేదు." — <i>భగవద్గీత (2.47)</i>',
    },
    "kn": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["kn"],
        "wow": "✨ <b>WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]:</b> ಇಂದು ಶಾಂತವಾಗಿ ಮತ್ತು ಸ್ಪಷ್ಟ ಗಮನದಿಂದ ಮುನ್ನಡೆಯಿರಿ.",
        "ausp": "⏰ <b>ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]:</b> ಬೆಳಿಗ್ಗೆ 06:00–07:30 AM",
        "gold": "🟡 <b>ಚಿನ್ನ ದರ ⚪️ ಬೆಳ್ಳಿ ದರ [{date} ರಂತೆ]:</b> ಶೀಘ್ರದಲ್ಲೇ ನವೀಕರಿಸಲಾಗುವುದು",
        "weather": "🌦 <b>ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]:</b> ಆಹ್ಲಾದಕರ ಮುಂಜಾನೆಯ ಗಾಳಿ",
        "quote": '🌟 <b>ನುಡಿಮುತ್ತು:</b>\n"ನಿನ್ನ ಕರ್ತವ್ಯವನ್ನು ಮಾಡಲು ಮಾತ್ರ ನಿನಗೆ ಹಕ್ಕಿದೆ, ಅದರ ಫಲಗಳ ಮೇಲೆ ಎಂದಿಗೂ ಇಲ್ಲ." — <i>ಭಗವದ್ಗೀತೆ (2.47)</i>',
    },
    "ml": {
        "deity": BUILT_IN_DEITY_7DAY["mon"]["ml"],
        "wow": "✨ <b>WoW [ജ്ഞാനവാക്കുകൾ]:</b> ഇന്ന് ശാന്തമായും വ്യക്തമായ ശ്രദ്ധയോടെയും മുന്നോട്ട് പോകുക.",
        "ausp": "⏰ <b>ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]:</b> രാവിലെ 06:00–07:30 AM",
        "gold": "🟡 <b>സ്വർണ്ണ നിരക്ക് ⚪️ വെള്ളി നിരക്ക് [{date} പ്രകാരം]:</b> ഉടൻ അപ്‌ഡേറ്റ് ചെയ്യുന്നതാണ്",
        "weather": "🌦 <b>കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]:</b> പ്രസന്നമായ പ്രഭാത കാറ്റ്",
        "quote": '🌟 <b>സന്ദേശം:</b>\n"കർമ്മം ചെയ്യാൻ മാത്രമേ നിനക്ക് അധികാരമുള്ളൂ, അതിന്റെ ഫലങ്ങളിലൊരിക്കലുമില്ല." — <i>ഭഗവദ്ഗീത (2.47)</i>',
    },
}

RASIS = [
    ("mesham", "Aries", {"en": "Aries", "ta": "மேஷம்", "hi": "मेष", "te": "మేషం", "kn": "ಮೇಷ", "ml": "മേടം"}),
    ("rishabam", "Taurus", {"en": "Taurus", "ta": "ரிஷபம்", "hi": "वृषभ", "te": "వృషభం", "kn": "ವೃಷಭ", "ml": "ഇടവം"}),
    ("mithunam", "Gemini", {"en": "Gemini", "ta": "மிதுனம்", "hi": "मिथुन", "te": "మిథునం", "kn": "ಮಿಥುನ", "ml": "മിഥുനം"}),
    ("kadagam", "Cancer", {"en": "Cancer", "ta": "கடகம்", "hi": "कर्क", "te": "కర్కాటకం", "kn": "ಕಟಕ", "ml": "കർക്കിടകം"}),
    ("simmam", "Leo", {"en": "Leo", "ta": "சிம்மம்", "hi": "सिंह", "te": "సింహం", "kn": "ಸಿಂಹ", "ml": "ചിങ്ങം"}),
    ("kanni", "Virgo", {"en": "Virgo", "ta": "கன்னி", "hi": "कन्या", "te": "కన్య", "kn": "ಕನ್ಯಾ", "ml": "കന്നി"}),
    ("thulam", "Libra", {"en": "Libra", "ta": "துலாம்", "hi": "तुला", "te": "తుల", "kn": "ತುಲಾ", "ml": "തുലാം"}),
    ("vrischikam", "Scorpio", {"en": "Scorpio", "ta": "விருச்சிகம்", "hi": "वृश्चिक", "te": "వృశ్చికం", "kn": "ವೃಶ್ಚಿಕ", "ml": "വൃശ്ചികം"}),
    ("dhanusu", "Sagittarius", {"en": "Sagittarius", "ta": "தனுசு", "hi": "धनु", "te": "ధనుస్సు", "kn": "ಧನುಸ್ಸು", "ml": "ധനു"}),
    ("magaram", "Capricorn", {"en": "Capricorn", "ta": "மகரம்", "hi": "मकर", "te": "మకరం", "kn": "ಮಕರ", "ml": "മകരം"}),
    ("kumbam", "Aquarius", {"en": "Aquarius", "ta": "கும்பம்", "hi": "कुंभ", "te": "కుంభం", "kn": "ಕುಂಭ", "ml": "കുംഭം"}),
    ("meenam", "Pisces", {"en": "Pisces", "ta": "மீனம்", "hi": "मीन", "te": "మీనం", "kn": "ಮೀನ", "ml": "മീനം"}),
]

WELCOME_COPY = {
    "en": {
        "greeting": "Namaskaram, <b>{name}</b> 🙏",
        "schedule": "Every morning at <b>04:30 AM IST</b>, receive one calm and divine message to start your day with <b>Ashirvad:</b>",
        "b1": "• 🪔 {blessing_with} 🛕 Temple & Occasion Alerts",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ Auspicious Timing [Plan Your Decisions]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 Weather [Plan Your Day]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>Step 1 of 3</b> — Enter your Date of Birth (e.g., <code>15-08-1985</code>):",
        "invalid_dob": "Please enter a valid Date of Birth in <code>DD-MM-YYYY</code> format (e.g., <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.",
        "step2": (
            "<b>Step 2 of 3</b> — Enter your Locality & City (or just your City):\n"
            "<i>Example: <code>Bandra, Mumbai</code> or <code>Connaught Place, Delhi</code> or <code>Indiranagar, Bangalore</code> or <code>Adyar, Chennai</code> (<code>Mumbai</code> or <code>Delhi</code> or <code>Bangalore</code> or <code>Chennai</code>).\n"
            "Why? Adding your locality gives sharper local weather & rain updates.</i>"
        ),
        "invalid_loc": "Please enter your Locality & City (e.g., <code>Bandra, Mumbai</code>, <code>Connaught Place, Delhi</code>, <code>Indiranagar, Bangalore</code>, or <code>Adyar, Chennai</code>):",
        "step3": "<b>Step 3 of 3</b> — Select your Zodiac / Rasi:",
        "back_lang": "⬅️ Back to Language",
        "back_dob": "⬅️ Back to Date of Birth",
        "back_loc": "⬅️ Back to Locality / City",
        "back_card": "⬅️ Back to Card",
        "back_simple": "⬅️ Back",
        "back_profile": "⬅️ Back to Profile",
        "confirmed_title": "🙏 <b>Subscription Confirmed — Ashirvad Active</b>",
        "lbl_name": "Name",
        "lbl_lang": "Language",
        "lbl_dob": "Date of Birth",
        "lbl_loc": "Locality / City",
        "lbl_rasi": "Zodiac / Rasi",
        "lbl_gold_weather": "Gold & Weather",
        "lbl_gold_silver_toggle": "Gold & Silver Rate",
        "lbl_weather_toggle": "Weather",
        "lbl_time": "<b>Daily Delivery:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 Send Today's Card Now",
        "btn_profile": "👤 Profile",
        "btn_other": "📣 Other Services",
        "btn_pay": "🛍 Shop",
        "btn_help": "💬 Help & Feedback",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 Privacy & Data",
        "btn_delete": "🗑️ Delete My Data",
        "btn_confirm_delete": "⚠️ Confirm Permanent Erasure",
        "btn_edit_name": "✏️ Edit Name",
        "btn_edit_dob": "🎂 Edit Date of Birth",
        "btn_edit_lang": "🌐 Edit Language",
        "btn_edit_loc": "📍 Edit Locality / City",
        "btn_edit_rasi": "✨ Edit Rasi",
        "btn_gold_weather": "🟡 Gold ⚪️ Silver | 🌦 Weather [ON/OFF]",
        "gw_menu_title": "<b>🟡 Gold ⚪️ Silver | 🌦 Weather [ON/OFF]</b>",
        "gw_menu_desc": "Choose which optional sections appear on your daily card:",
        "btn_toggle_gold_on": "🟡 Gold ⚪️ Silver: ON ✅",
        "btn_toggle_gold_off": "🟡 Gold ⚪️ Silver: OFF ⛔",
        "btn_toggle_weather_on": "🌦 Weather: ON ✅",
        "btn_toggle_weather_off": "🌦 Weather: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>Your Profile & Preferences</b>",
        "other_title": "📣 <b>Other Services</b>",
        "other_body": "• Daily Panchang, Rasi, Gold Rate / Silver Rate & Local Weather telemetry.\n• Tap below to return to your daily card.",
        "help_title": "💬 <b>Help & Feedback</b>",
        "help_prompt": "Type your feedback, question, or support request right here in chat and send it.",
        "help_received": "🙏 <b>Thank you!</b> Your message has been received and logged.\n\nTicket ID: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 Reply",
        "btn_user_resolved": "✅ Resolved",
        "followup_prompt": "💬 <b>Follow-Up on Ticket <code>{ticket_id}</code></b>\n\nType your reply below to send it directly to our support team:",
        "followup_sent": "🙏 <b>Follow-up sent!</b> Your reply has been added to Ticket <code>{ticket_id}</code> and reopened for our team.",
        "btn_edit_csat": "✏️ Edit Ratings",
        "csat_prompt": "🙏 <b>Thank you for confirming!</b>\n\nHow satisfied were you with our support on Ticket <code>{ticket_id}</code>? Tap a rating below (1 😞 = Poor, 5 🤩 = Excellent):",
        "csat_thanks_low": "🙏 <b>We appreciate your {rating}/5 feedback.</b>\n\nWe are sorry we fell short of your expectations on Ticket <code>{ticket_id}</code>. Our support team will review your feedback to improve our assistance.",
        "csat_thanks_mid": "🙏 <b>Thank you for your {rating}/5 rating!</b>\n\nTicket <code>{ticket_id}</code> is now marked as <b>Resolved</b>. We appreciate your input and will continue working to make our support even better.",
        "csat_thanks_high": "🌟 <b>Thank you so much for your {rating}/5 rating!</b>\n\nTicket <code>{ticket_id}</code> is now marked as <b>Resolved</b>. We are delighted we could assist you!",
        "dpdpa_title": "🔒 <b>Privacy & Data (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>Eligibility:</b> Strictly for adults aged <b>18 years and above (18+)</b>.\n"
            "• <b>Data Stored:</b> Name, Preferred Language, Date of Birth (18+ verified), Locality/City, Rasi, Gold/Weather display preferences, and any support messages you send.\n"
            "• <b>Purpose:</b> Personalizing your daily 04:30 AM IST AURA card and responding to support requests.\n"
            "• <b>Your Rights:</b> Edit details anytime in Profile, or erase all records permanently via <b>Delete My Data</b> or /delete_data."
        ),
        "confirm_delete_body": "⚠️ <b>Confirm Data Deletion (DPDPA 2023):</b>\nThis permanently removes your saved profile, preferences, and feedback records.",
        "erased_msg": "🗑️ Your profile, preferences, and records have been permanently erased under DPDPA 2023. Tap /start anytime to begin again.",
        "saved_msg": "✅ Updated: <b>{val}</b>",
    },
    "ta": {
        "greeting": "நமஸ்காரம், <b>{name}</b> 🙏",
        "schedule": "தினமும் காலை <b>04:30 AM IST</b> மணிக்கு, உங்கள் நாளை அமைதியுடனும் தெய்வீக அருளுடனும் தொடங்க <b>ஆசீர்வாதத்துடன்</b> ஒரு தெய்வீகச் செய்தி:",
        "b1": "• 🪔 {blessing_with} 🛕 கோவில் & விசேஷ அறிவிப்புகள்",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>படி 1 / 3</b> — உங்கள் பிறந்த தேதியை உள்ளிடவும் (உதா: <code>15-08-1985</code>):",
        "invalid_dob": "சரியான பிறந்த தேதியை <code>DD-MM-YYYY</code> வடிவில் உள்ளிடவும் (உதா: <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.\n⚠️ <b>18 வயது மற்றும் அதற்கு மேற்பட்டவர்களுக்கு மட்டுமே</b> இந்தச் சேவை கிடைக்கும்.",
        "step2": (
            "<b>படி 2 / 3</b> — உங்கள் பகுதி மற்றும் நகரத்தை உள்ளிடவும் (அல்லது நகரம் மட்டும்):\n"
            "<i>உதாரணம்: <code>பாந்த்ரா, மும்பை</code> அல்லது <code>கன்னாட் பிளேஸ், டெல்லி</code> அல்லது <code>இந்திரா நகர், பெங்களூரு</code> அல்லது <code>அடையாறு, சென்னை</code> (<code>மும்பை</code> அல்லது <code>டெல்லி</code> அல்லது <code>பெங்களூரு</code> அல்லது <code>சென்னை</code>).\n"
            "ஏன்? பகுதியைச் சேர்த்தால் அருகிலுள்ள மழை மற்றும் வானிலை தகவல் துல்லியமாக இருக்கும்.</i>"
        ),
        "invalid_loc": "உங்கள் பகுதி மற்றும் நகரத்தை உள்ளிடவும் (உதா: <code>பாந்த்ரா, மும்பை</code>, <code>கன்னாட் பிளேஸ், டெல்லி</code>, <code>இந்திரா நகர், பெங்களூரு</code>, அல்லது <code>அடையாறு, சென்னை</code>):",
        "step3": "<b>படி 3 / 3</b> — உங்கள் ராசியைத் தேர்ந்தெடுக்கவும்:",
        "back_lang": "⬅️ மொழிக்குத் திரும்புக",
        "back_dob": "⬅️ பிறந்த தேதிக்குத் திரும்புக",
        "back_loc": "⬅️ பகுதி / நகரத்திற்குத் திரும்புக",
        "back_card": "⬅️ அட்டைக்குத் திரும்புக",
        "back_simple": "⬅️ பின்செல்",
        "back_profile": "⬅️ சுயவிவரத்திற்குத் திரும்புக",
        "confirmed_title": "🙏 <b>பதிவு உறுதி செய்யப்பட்டது — ஆசீர்வாதம் செயலில் உள்ளது</b>",
        "lbl_name": "பெயர்",
        "lbl_lang": "மொழி",
        "lbl_dob": "பிறந்த தேதி",
        "lbl_loc": "பகுதி / நகரம்",
        "lbl_rasi": "ராசி",
        "lbl_gold_weather": "தங்கம் & வானிலை",
        "lbl_gold_silver_toggle": "தங்கம் & வெள்ளி விலை",
        "lbl_weather_toggle": "வானிலை",
        "lbl_time": "<b>தினசரி தகவல் பெரும் நேரம்:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 இன்றைய அட்டையை அனுப்புக",
        "btn_profile": "👤 சுயவிவரம்",
        "btn_other": "📣 மற்ற சேவைகள்",
        "btn_pay": "🛍 கடை",
        "btn_help": "💬 உதவி & கருத்து",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 தனியுரிமை & தரவு",
        "btn_delete": "🗑️ என் தரவை நீக்கு",
        "btn_confirm_delete": "⚠️ நிரந்தர நீக்கத்தை உறுதி செய்க",
        "btn_edit_name": "✏️ பெயரை மாற்றுக",
        "btn_edit_dob": "🎂 பிறந்த தேதியை மாற்றுக",
        "btn_edit_lang": "🌐 மொழியை மாற்றுக",
        "btn_edit_loc": "📍 பகுதி / நகரத்தை மாற்றுக",
        "btn_edit_rasi": "✨ ராசியை மாற்றுக",
        "btn_gold_weather": "🟡 தங்கம் ⚪️ வெள்ளி | 🌦 வானிலை [ON/OFF]",
        "gw_menu_title": "<b>🟡 தங்கம் ⚪️ வெள்ளி | 🌦 வானிலை [ON/OFF]</b>",
        "gw_menu_desc": "உங்கள் தினசரி அட்டையில் எந்தப் பகுதிகள் தோன்ற வேண்டும் என்பதைத் தேர்ந்தெடுக்கவும்:",
        "btn_toggle_gold_on": "🟡 தங்கம் ⚪️ வெள்ளி: ON ✅",
        "btn_toggle_gold_off": "🟡 தங்கம் ⚪️ வெள்ளி: OFF ⛔",
        "btn_toggle_weather_on": "🌦 வானிலை: ON ✅",
        "btn_toggle_weather_off": "🌦 வானிலை: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>உங்கள் சுயவிவரம் & விருப்பங்கள்</b>",
        "other_title": "📣 <b>மற்ற சேவைகள்</b>",
        "other_body": "• தினசரி பஞ்சாங்கம், ராசி, தங்கம் விலை / வெள்ளி விலை & உள்ளூர் வானிலை விவரங்கள்.\n• அட்டைக்குத் திரும்ப கீழே உள்ள பொத்தானைத் தட்டவும்.",
        "help_title": "💬 <b>உதவி & கருத்து</b>",
        "help_prompt": "உங்கள் கருத்து, கேள்வி அல்லது உதவி கோரிக்கையை இங்கே நேரடியாக தட்டச்சு செய்து அனுப்பவும்.",
        "help_received": "🙏 <b>நன்றி!</b> உங்கள் செய்தி பெறப்பட்டு பதிவு செய்யப்பட்டுள்ளது.\n\nடிக்கெட் எண்: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 பதில் அனுப்பு",
        "btn_user_resolved": "✅ தீர்வு காணப்பட்டது",
        "followup_prompt": "💬 <b>டிக்கெட் <code>{ticket_id}</code> — தொடர் பதில்</b>\n\nஉங்கள் பதிலை கீழே தட்டச்சு செய்து அனுப்பவும்:",
        "followup_sent": "🙏 <b>தொடர் பதில் அனுப்பப்பட்டது!</b> உங்கள் செய்தி டிக்கெட் <code>{ticket_id}</code> உடன் இணைக்கப்பட்டு மீண்டும் திறக்கப்பட்டுள்ளது.",
        "btn_edit_csat": "✏️ மதிப்பீட்டை மாற்று",
        "csat_prompt": "🙏 <b>உறுதிப்படுத்தியதற்கு நன்றி!</b>\n\nடிக்கெட் <code>{ticket_id}</code> சேவையில் உங்கள் திருப்தி நிலையைத் தேர்ந்தெடுக்கவும் (1 😞 = குறைவு, 5 🤩 = மிகச்சிறப்பு):",
        "csat_thanks_low": "🙏 <b>உங்கள் {rating}/5 மதிப்பீட்டிற்கு நன்றி.</b>\n\nடிக்கெட் <code>{ticket_id}</code> சேவையில் உங்கள் எதிர்பார்ப்பை பூர்த்தி செய்ய இயலாததற்கு வருந்துகிறோம். எங்கள் ஆதரவுக் குழு உங்கள் கருத்தை ஆய்வு செய்யும்.",
        "csat_thanks_mid": "🙏 <b>உங்கள் {rating}/5 மதிப்பீட்டிற்கு நன்றி!</b>\n\nடிக்கெட் <code>{ticket_id}</code> <b>தீர்க்கப்பட்டது</b> எனப் பதிவு செய்யப்பட்டது. எங்கள் சேவையை மேலும் மேம்படுத்த உங்கள் கருத்து உதவும்.",
        "csat_thanks_high": "🌟 <b>உங்கள் {rating}/5 சிறந்த மதிப்பீட்டிற்கு மிக்க நன்றி!</b>\n\nடிக்கெட் <code>{ticket_id}</code> இப்போது <b>தீர்க்கப்பட்டது</b> எனப் பதிவு செய்யப்பட்டது. உங்களுக்கு உதவ முடிந்ததில் நாங்கள் மகிழ்ச்சியடைகிறோம்!",
        "dpdpa_title": "🔒 <b>தனியுரிமை & தரவு (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>வயது தகுதி:</b> <b>18 வயது மற்றும் அதற்கு மேற்பட்டவர்களுக்கு (18+)</b> மட்டுமே.\n"
            "• <b>சேமிக்கப்படும் விவரங்கள்:</b> பெயர், விருப்ப மொழி, பிறந்த தேதி (18+ உறுதி), பகுதி/நகரம், ராசி, தங்கம்/வானிலை விருப்பங்கள் மற்றும் நீங்கள் அனுப்பும் கருத்துகள்.\n"
            "• <b>நோக்கம்:</b> காலை 04:30 AM IST AURA செய்தியைத் தனிப்பயனாக்கவும் உதவி வழங்கவும்.\n"
            "• <b>உங்கள் உரிமை:</b> சுயவிவரத்தில் விவரங்களை மாற்றலாம்; <b>என் தரவை நீக்கு</b> அல்லது /delete_data மூலம் நிரந்தரமாக நீக்கலாம்."
        ),
        "confirm_delete_body": "⚠️ <b>தரவு நீக்க உறுதி (DPDPA 2023):</b>\nஉங்கள் சுயவிவரம், விருப்பங்கள் மற்றும் பதிவுகள் நிரந்தரமாக நீக்கப்படும்.",
        "erased_msg": "🗑️ DPDPA 2023 விதிகளின்படி உங்கள் விவரங்கள் நிரந்தரமாக நீக்கப்பட்டன. மீண்டும் தொடங்க /start தட்டவும்.",
        "saved_msg": "✅ புதுப்பிக்கப்பட்டது: <b>{val}</b>",
    },
    "hi": {
        "greeting": "नमस्कार, <b>{name}</b> 🙏",
        "schedule": "हर सुबह <b>04:30 AM IST</b> पर, अपने दिन की शांत और दिव्य शुरुआत के लिए <b>आशीर्वाद</b> के साथ एक पावन संदेश प्राप्त करें:",
        "b1": "• 🪔 {blessing_with} 🛕 मंदिर व विशेष पर्व अलर्ट",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ शुभ समय [अपने निर्णयों की योजना बनाएं]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 मौसम [दिन की योजना]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>चरण 1 / 3</b> — अपनी जन्म तिथि दर्ज करें (उदा: <code>15-08-1985</code>):",
        "invalid_dob": "कृपया <code>DD-MM-YYYY</code> प्रारूप में मान्य जन्म तिथि दर्ज करें (उदा: <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.\n⚠️ यह सेवा केवल <b>18 वर्ष और उससे अधिक आयु</b> के उपयोगकर्ताओं के लिए उपलब्ध है।",
        "step2": (
            "<b>चरण 2 / 3</b> — अपना क्षेत्र और शहर दर्ज करें (या केवल शहर):\n"
            "<i>उदाहरण: <code>बांद्रा, मुंबई</code> या <code>कनॉट प्लेस, दिल्ली</code> या <code>इंदिरानगर, बेंगलुरु</code> या <code>अड्यार, चेन्नई</code> (<code>मुंबई</code> या <code>दिल्ली</code> या <code>बेंगलुरु</code> या <code>चेन्नई</code>).\n"
            "क्यों? क्षेत्र जोड़ने से आपके इलाके के अनुसार मौसम और बारिश की जानकारी अधिक सटीक मिलती है.</i>"
        ),
        "invalid_loc": "कृपया अपना क्षेत्र और शहर दर्ज करें (उदा: <code>बांद्रा, मुंबई</code>, <code>कनॉट प्लेस, दिल्ली</code>, <code>इंदिरानगर, बेंगलुरु</code>, या <code>अड्यार, चेन्नई</code>):",
        "step3": "<b>चरण 3 / 3</b> — अपनी राशि चुनें:",
        "back_lang": "⬅️ भाषा पर वापस जाएं",
        "back_dob": "⬅️ जन्म तिथि पर वापस जाएं",
        "back_loc": "⬅️ क्षेत्र / शहर पर वापस जाएं",
        "back_card": "⬅️ कार्ड पर वापस जाएं",
        "back_simple": "⬅️ वापस",
        "back_profile": "⬅️ प्रोफ़ाइल पर वापस जाएं",
        "confirmed_title": "🙏 <b>सदस्यता पुष्टि — आशीर्वाद सक्रिय</b>",
        "lbl_name": "नाम",
        "lbl_lang": "भाषा",
        "lbl_dob": "जन्म तिथि",
        "lbl_loc": "क्षेत्र / शहर",
        "lbl_rasi": "राशि",
        "lbl_gold_weather": "सोना & मौसम",
        "lbl_gold_silver_toggle": "सोना व चांदी भाव",
        "lbl_weather_toggle": "मौसम",
        "lbl_time": "<b>Daily Delivery:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 आज का कार्ड अभी भेजें",
        "btn_profile": "👤 प्रोफ़ाइल",
        "btn_other": "📣 अन्य सेवाएं",
        "btn_pay": "🛍 शॉप",
        "btn_help": "💬 सहायता व प्रतिक्रिया",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 गोपनीयता व डेटा",
        "btn_delete": "🗑️ मेरा डेटा हटाएं",
        "btn_confirm_delete": "⚠️ स्थायी रूप से हटाने की पुष्टि करें",
        "btn_edit_name": "✏️ नाम बदलें",
        "btn_edit_dob": "🎂 जन्म तिथि बदलें",
        "btn_edit_lang": "🌐 भाषा बदलें",
        "btn_edit_loc": "📍 क्षेत्र / शहर बदलें",
        "btn_edit_rasi": "✨ राशि बदलें",
        "btn_gold_weather": "🟡 सोना ⚪️ चांदी | 🌦 मौसम [ON/OFF]",
        "gw_menu_title": "<b>🟡 सोना ⚪️ चांदी | 🌦 मौसम [ON/OFF]</b>",
        "gw_menu_desc": "चुनें कि आपके दैनिक कार्ड पर कौन-से अनुभाग दिखें:",
        "btn_toggle_gold_on": "🟡 सोना ⚪️ चांदी: ON ✅",
        "btn_toggle_gold_off": "🟡 सोना ⚪️ चांदी: OFF ⛔",
        "btn_toggle_weather_on": "🌦 मौसम: ON ✅",
        "btn_toggle_weather_off": "🌦 मौसम: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>आपकी प्रोफ़ाइल व प्राथमिकताएं</b>",
        "other_title": "📣 <b>अन्य सेवाएं</b>",
        "other_body": "• दैनिक पंचांग, राशि, सोना भाव / चांदी भाव और स्थानीय मौसम जानकारी।",
        "help_title": "💬 <b>सहायता व प्रतिक्रिया</b>",
        "help_prompt": "अपनी प्रतिक्रिया, प्रश्न या सहायता अनुरोध यहीं चैट में टाइप करके भेजें।",
        "help_received": "🙏 <b>धन्यवाद!</b> आपका संदेश प्राप्त हो गया है और दर्ज कर लिया गया है।\n\nटिकट आईडी: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 उत्तर दें",
        "btn_user_resolved": "✅ हल हो गया",
        "followup_prompt": "💬 <b>टिकट <code>{ticket_id}</code> पर अनुवर्ती उत्तर</b>\n\nहमारी सहायता टीम को भेजने के लिए अपना संदेश नीचे लिखें:",
        "followup_sent": "🙏 <b>उत्तर भेज दिया गया!</b> आपका संदेश टिकट <code>{ticket_id}</code> में जोड़ दिया गया है और टिकट पुनः खोल दिया गया है।",
        "btn_edit_csat": "✏️ रेटिंग बदलें",
        "csat_prompt": "🙏 <b>पुष्टि करने के लिए धन्यवाद!</b>\n\nटिकट <code>{ticket_id}</code> पर हमारी सहायता से आप कितने संतुष्ट हैं? नीचे रेटिंग चुनें (1 😞 = खराब, 5 🤩 = उत्कृष्ट):",
        "csat_thanks_low": "🙏 <b>आपकी {rating}/5 प्रतिक्रिया के लिए धन्यवाद।</b>\n\nटिकट <code>{ticket_id}</code> पर आपकी अपेक्षाओं पर खरा न उतरने के लिए हमें खेद है। हमारी टीम इसमें सुधार के लिए आपकी प्रतिक्रिया की समीक्षा करेगी।",
        "csat_thanks_mid": "🙏 <b>आपकी {rating}/5 रेटिंग के लिए धन्यवाद!</b>\n\nटिकट <code>{ticket_id}</code> अब <b>हल (Resolved)</b> के रूप में चिह्नित है। हम अपनी सेवा को और बेहतर बनाने के लिए निरंतर प्रयासरत रहेंगे।",
        "csat_thanks_high": "🌟 <b>आपकी शानदार {rating}/5 रेटिंग के लिए बहुत-बहुत धन्यवाद!</b>\n\nटिकट <code>{ticket_id}</code> अब <b>हल (Resolved)</b> के रूप में चिह्नित है। आपकी सहायता करके हमें बेहद खुशी हुई!",
        "dpdpa_title": "🔒 <b>गोपनीयता व डेटा (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>पात्रता:</b> केवल <b>18 वर्ष और उससे अधिक आयु (18+)</b> के लिए।\n"
            "• <b>संग्रहीत विवरण:</b> नाम, भाषा, जन्म तिथि (18+ सत्यापित), क्षेत्र/शहर, राशि, सोना/मौसम प्राथमिकताएं और आपके सहायता संदेश।\n"
            "• <b>उद्देश्य:</b> प्रातः 04:30 AM IST AURA संदेश को व्यक्तिगत बनाने और सहायता के लिए।\n"
            "• <b>आपके अधिकार:</b> प्रोफ़ाइल में विवरण बदलें या <b>मेरा डेटा हटाएं</b> / /delete_data से स्थायी रूप से हटाएं।"
        ),
        "confirm_delete_body": "⚠️ <b>डेटा हटाने की पुष्टि (DPDPA 2023):</b>\nआपकी प्रोफ़ाइल, प्राथमिकताएं और रिकॉर्ड स्थायी रूप से हटा दिए जाएंगे।",
        "erased_msg": "🗑️ DPDPA 2023 के तहत आपका डेटा स्थायी रूप से हटा दिया गया है। दोबारा शुरू करने के लिए /start भेजें।",
        "saved_msg": "✅ सहेजा गया: <b>{val}</b>",
    },
    "te": {
        "greeting": "నమస్కారం, <b>{name}</b> 🙏",
        "schedule": "ప్రతిరోజూ ఉదయం <b>04:30 AM IST</b> గంటలకు, మీ రోజును ప్రశాంతంగా మరియు దైవికంగా ప్రారంభించడానికి <b>ఆశీర్వాదంతో</b> ఒక దివ్య సందేశం:",
        "b1": "• 🪔 {blessing_with} 🛕 ఆలయ & ప్రత్యేక విశేషాలు",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 వాతావరణం [రోజు ప్రణాళిక]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>దశ 1 / 3</b> — మీ పుట్టిన తేదీని నమోదు చేయండి (ఉదా: <code>15-08-1985</code>):",
        "invalid_dob": "దయచేసి <code>DD-MM-YYYY</code> రూపంలో సరైన పుట్టిన తేదీని నమోదు చేయండి (ఉదా: <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.\n⚠️ ఈ సేవ <b>18 సంవత్సరాలు మరియు అంతకంటే ఎక్కువ వయస్సు</b> ఉన్న వినియోగదారులకు మాత్రమే అందుబాటులో ఉంది.",
        "step2": (
            "<b>దశ 2 / 3</b> — మీ ప్రాంతం మరియు నగరాన్ని నమోదు చేయండి (లేదా నగరం మాత్రమే):\n"
            "<i>ఉదాహరణ: <code>బాంద్రా, ముంబై</code> లేదా <code>కన్నాట్ ప్లేస్, ఢిల్లీ</code> లేదా <code>ఇందిరానగర్, బెంగళూరు</code> లేదా <code>అడయార్, చెన్నై</code> (<code>ముంబై</code> లేదా <code>ఢిల్లీ</code> లేదా <code>బెంగళూరు</code> లేదా <code>చెన్నై</code>).\n"
            "ఎందుకు? ప్రాంతం చేరిస్తే స్థానిక వాతావరణ & వర్ష సమాచారం మరింత ఖచ్చితంగా ఉంటుంది.</i>"
        ),
        "invalid_loc": "దయచేసి మీ ప్రాంతం మరియు నగరాన్ని నమోదు చేయండి (ఉదా: <code>బాంద్రా, ముంబై</code>, <code>కన్నాట్ ప్లేస్, ఢిల్లీ</code>, <code>ఇందిరానగర్, బెంగళూరు</code>, లేదా <code>అడయార్, చెన్నై</code>):",
        "step3": "<b>దశ 3 / 3</b> — మీ రాశిని ఎంచుకోండి:",
        "back_lang": "⬅️ భాషకు తిరిగి వెళ్ళండి",
        "back_dob": "⬅️ పుట్టిన తేదీకి తిరిగి వెళ్ళండి",
        "back_loc": "⬅️ ప్రాంతం / నగరానికి తిరిగి వెళ్ళండి",
        "back_card": "⬅️ కార్డ్‌కి తిరిగి వెళ్ళండి",
        "back_simple": "⬅️ వెనుకకు",
        "back_profile": "⬅️ ప్రొఫైల్‌కి తిరిగి వెళ్ళండి",
        "confirmed_title": "🙏 <b>సబ్‌స్క్రిప్షన్ నిర్ధారించబడింది — ఆశీర్వాదం యాక్టివ్</b>",
        "lbl_name": "పేరు",
        "lbl_lang": "భాష",
        "lbl_dob": "పుట్టిన తేదీ",
        "lbl_loc": "ప్రాంతం / నగరం",
        "lbl_rasi": "రాశి",
        "lbl_gold_weather": "బంగారం & వాతావరణం",
        "lbl_gold_silver_toggle": "బంగారం & వెండి ధర",
        "lbl_weather_toggle": "వాతావరణం",
        "lbl_time": "<b>Daily Delivery:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 నేటి కార్డ్ ఇప్పుడే పంపండి",
        "btn_profile": "👤 ప్రొఫైల్",
        "btn_other": "📣 ఇతర సేవలు",
        "btn_pay": "🛍 షాప్",
        "btn_help": "💬 సహాయం & అభిప్రాయం",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 గోప్యత & డేటా",
        "btn_delete": "🗑️ నా డేటా తొలగించండి",
        "btn_confirm_delete": "⚠️ శాశ్వత తొలగింపును నిర్ధారించండి",
        "btn_edit_name": "✏️ పేరు మార్చండి",
        "btn_edit_dob": "🎂 పుట్టిన తేదీ మార్చండి",
        "btn_edit_lang": "🌐 భాష మార్చండి",
        "btn_edit_loc": "📍 ప్రాంతం / నగరం మార్చండి",
        "btn_edit_rasi": "✨ రాశి మార్చండి",
        "btn_gold_weather": "🟡 బంగారం ⚪️ వెండి | 🌦 వాతావరణం [ON/OFF]",
        "gw_menu_title": "<b>🟡 బంగారం ⚪️ వెండి | 🌦 వాతావరణం [ON/OFF]</b>",
        "gw_menu_desc": "మీ రోజువారీ కార్డ్‌లో ఏ విభాగాలు కనిపించాలో ఎంచుకోండి:",
        "btn_toggle_gold_on": "🟡 బంగారం ⚪️ వెండి: ON ✅",
        "btn_toggle_gold_off": "🟡 బంగారం ⚪️ వెండి: OFF ⛔",
        "btn_toggle_weather_on": "🌦 వాతావరణం: ON ✅",
        "btn_toggle_weather_off": "🌦 వాతావరణం: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>మీ ప్రొఫైల్ & ప్రాధాన్యతలు</b>",
        "other_title": "📣 <b>ఇతర సేవలు</b>",
        "other_body": "• రోజువారీ పంచాంగం, రాశి, బంగారం ధర / వెండి ధర & స్థానిక వాతావరణ సమాచారం.",
        "help_title": "💬 <b>సహాయం & అభిప్రాయం</b>",
        "help_prompt": "మీ అభిప్రాయం, ప్రశ్న లేదా సహాయ అభ్యర్థనను ఇక్కడే చాట్‌లో టైప్ చేసి పంపండి.",
        "help_received": "🙏 <b>ధన్యవాదాలు!</b> మీ సందేశం అందింది మరియు నమోదు చేయబడింది.\n\nటికెట్ ID: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 ప్రత్యుత్తరం",
        "btn_user_resolved": "✅ పరిష్కరించబడింది",
        "followup_prompt": "💬 <b>టికెట్ <code>{ticket_id}</code> — తదుపరి సందేశం</b>\n\nమా సపోర్ట్ టీమ్‌కు పంపడానికి మీ సందేశాన్ని క్రింద టైప్ చేయండి:",
        "followup_sent": "🙏 <b>మీ సందేశం పంపబడింది!</b> ఇది టికెట్ <code>{ticket_id}</code> కు జతచేయబడి తిరిగి తెరవబడింది.",
        "btn_edit_csat": "✏️ రేటింగ్‌ను మార్చు",
        "csat_prompt": "🙏 <b>ధృవీకరించినందుకు ధన్యవాదాలు!</b>\n\nటికెట్ <code>{ticket_id}</code> సపోర్ట్‌పై మీ సంతృప్తిని రేట్ చేయండి (1 😞 = అసంతృప్తి, 5 🤩 = అద్భుతం):",
        "csat_thanks_low": "🙏 <b>మీ {rating}/5 అభిప్రాయానికి ధన్యవాదాలు.</b>\n\nటికెట్ <code>{ticket_id}</code> సపోర్ట్ మీ అంచనాలకు తగ్గట్టుగా లేనందుకు విచారిస్తున్నాము. మా బృందం దీనిపై సమీక్ష చేస్తుంది.",
        "csat_thanks_mid": "🙏 <b>మీ {rating}/5 రేటింగ్‌కు ధన్యవాదాలు!</b>\n\nటికెట్ <code>{ticket_id}</code> ఇప్పుడు <b>పరిష్కరించబడింది (Resolved)</b>. మా సేవలను మరింత మెరుగుపరచడానికి మీ అభిప్రాయం ఉపయోగపడుతుంది.",
        "csat_thanks_high": "🌟 <b>మీ అద్భుతమైన {rating}/5 రేటింగ్‌కు ధన్యవాదాలు!</b>\n\nటికెట్ <code>{ticket_id}</code> ఇప్పుడు <b>పరిష్కరించబడింది (Resolved)</b>. మీకు సహాయం చేయగలిగినందుకు సంతోషిస్తున్నాము!",
        "dpdpa_title": "🔒 <b>గోప్యత & డేటా (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>అర్హత:</b> <b>18 సంవత్సరాలు మరియు అంతకంటే ఎక్కువ వయస్సు (18+)</b> ఉన్నవారికి మాత్రమే.\n"
            "• <b>నిల్వ చేసే వివరాలు:</b> పేరు, భాష, పుట్టిన తేదీ (18+ నిర్ధారిత), ప్రాంతం/నగరం, రాశి, బంగారం/వాతావరణ ప్రాధాన్యతలు మరియు మీ సహాయ సందేశాలు.\n"
            "• <b>ఉద్దేశం:</b> ఉదయం 04:30 AM IST AURA సందేశాన్ని వ్యక్తిగతీకరించడానికి మరియు సహాయం కోసం.\n"
            "• <b>మీ హక్కులు:</b> ప్రొఫైల్‌లో మార్చవచ్చు లేదా <b>నా డేటా తొలగించండి</b> / /delete_data ద్వారా శాశ్వతంగా తొలగించవచ్చు."
        ),
        "confirm_delete_body": "⚠️ <b>డేటా తొలగింపు నిర్ధారణ (DPDPA 2023):</b>\nమీ ప్రొఫైల్, ప్రాధాన్యతలు మరియు రికార్డులు శాశ్వతంగా తొలగించబడతాయి.",
        "erased_msg": "🗑️ DPDPA 2023 ప్రకారం మీ డేటా శాశ్వతంగా తొలగించబడింది. మళ్లీ ప్రారంభించడానికి /start నొక్కండి.",
        "saved_msg": "✅ నవీకరించబడింది: <b>{val}</b>",
    },
    "kn": {
        "greeting": "ನಮಸ್ಕಾರ, <b>{name}</b> 🙏",
        "schedule": "ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ <b>04:30 AM IST</b> ಗಂಟೆಗೆ, ನಿಮ್ಮ ದಿನವನ್ನು ಶಾಂತವಾಗಿ ಮತ್ತು ದೈವಿಕವಾಗಿ ಆರಂಭಿಸಲು <b>ಆಶೀರ್ವಾದದೊಂದಿಗೆ</b> ಒಂದು ದಿವ್ಯ ಸಂದೇಶ:",
        "b1": "• 🪔 {blessing_with} 🛕 ದೇವಾಲಯ & ವಿಶೇಷ ಮಾಹಿತಿ",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>ಹಂತ 1 / 3</b> — ನಿಮ್ಮ ಜನ್ಮ ದಿನಾಂಕವನ್ನು ನಮೂದಿಸಿ (ಉದಾ: <code>15-08-1985</code>):",
        "invalid_dob": "ದಯವಿಟ್ಟು <code>DD-MM-YYYY</code> ನಮೂನೆಯಲ್ಲಿ ಸರಿಯಾದ ಜನ್ಮ ದಿನಾಂಕವನ್ನು ನಮೂದಿಸಿ (ಉದಾ: <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.\n⚠️ ಈ ಸೇವೆಯು <b>18 ವರ್ಷ ಮತ್ತು ಅದಕ್ಕಿಂತ ಹೆಚ್ಚಿನ ವಯಸ್ಸಿನವರಿಗೆ</b> ಮಾತ್ರ ಲಭ್ಯವಿದೆ.",
        "step2": (
            "<b>ಹಂತ 2 / 3</b> — ನಿಮ್ಮ ಪ್ರದೇಶ ಮತ್ತು ನಗರವನ್ನು ನಮೂದಿಸಿ (ಅಥವಾ ನಗರ ಮಾತ್ರ):\n"
            "<i>ಉದಾಹರಣೆ: <code>ಬಾಂದ್ರಾ, ಮುಂಬೈ</code> ಅಥವಾ <code>ಕನ್ನಾಟ್ ಪ್ಲೇಸ್, ದೆಹಲಿ</code> ಅಥವಾ <code>ಇಂದಿರಾನಗರ, ಬೆಂಗಳೂರು</code> ಅಥವಾ <code>ಅಡ್ಯಾರ್, ಚೆನ್ನೈ</code> (<code>ಮುಂಬೈ</code> ಅಥವಾ <code>ದೆಹಲಿ</code> ಅಥವಾ <code>ಬೆಂಗಳೂರು</code> ಅಥವಾ <code>ಚೆನ್ನೈ</code>).\n"
            "ಏಕೆ? ಪ್ರದೇಶ ಸೇರಿಸಿದರೆ ಸ್ಥಳೀಯ ಹವಾಮಾನ ಮತ್ತು ಮಳೆ ಮಾಹಿತಿ ಹೆಚ್ಚು ನಿಖರವಾಗಿರುತ್ತದೆ.</i>"
        ),
        "invalid_loc": "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪ್ರದೇಶ ಮತ್ತು ನಗರವನ್ನು ನಮೂದಿಸಿ (ಉದಾ: <code>ಬಾಂದ್ರಾ, ಮುಂಬೈ</code>, <code>ಕನ್ನಾಟ್ ಪ್ಲೇಸ್, ದೆಹಲಿ</code>, <code>ಇಂದಿರಾನಗರ, ಬೆಂಗಳೂರು</code>, ಅಥವಾ <code>ಅಡ್ಯಾರ್, ಚೆನ್ನೈ</code>):",
        "step3": "<b>ಹಂತ 3 / 3</b> — ನಿಮ್ಮ ರಾಶಿಯನ್ನು ಆಯ್ಕೆಮಾಡಿ:",
        "back_lang": "⬅️ ಭಾಷೆಗೆ ಹಿಂತಿರುಗಿ",
        "back_dob": "⬅️ ಜನ್ಮ ದಿನಾಂಕಕ್ಕೆ ಹಿಂತಿರುಗಿ",
        "back_loc": "⬅️ ಪ್ರದೇಶ / ನಗರಕ್ಕೆ ಹಿಂತಿರುಗಿ",
        "back_card": "⬅️ ಕಾರ್ಡ್‌ಗೆ ಹಿಂತಿರುಗಿ",
        "back_simple": "⬅️ ಹಿಂದೆ",
        "back_profile": "⬅️ ಪ್ರೊಫೈಲ್‌ಗೆ ಹಿಂತಿರುಗಿ",
        "confirmed_title": "🙏 <b>ಚಂದಾದಾರಿಕೆ ದೃಢೀಕೃತ — ಆಶೀರ್ವಾದ ಸಕ್ರಿಯ</b>",
        "lbl_name": "ಹೆಸರು",
        "lbl_lang": "ಭಾಷೆ",
        "lbl_dob": "ಜನ್ಮ ದಿನಾಂಕ",
        "lbl_loc": "ಪ್ರದೇಶ / ನಗರ",
        "lbl_rasi": "ರಾಶಿ",
        "lbl_gold_weather": "ಚಿನ್ನ & ಹವಾಮಾನ",
        "lbl_gold_silver_toggle": "ಚಿನ್ನ & ಬೆಳ್ಳಿ ದರ",
        "lbl_weather_toggle": "ಹವಾಮಾನ",
        "lbl_time": "<b>Daily Delivery:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 ಇಂದಿನ ಕಾರ್ಡ್ ಈಗ ಕಳುಹಿಸಿ",
        "btn_profile": "👤 ಪ್ರೊಫೈಲ್",
        "btn_other": "📣 ಇತರೆ ಸೇವೆಗಳು",
        "btn_pay": "🛍 ಶಾಪ್",
        "btn_help": "💬 ಬೆಂಬಲ & ಪ್ರತಿಕ್ರಿಯೆ",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 ಗೌಪ್ಯತೆ ಮತ್ತು ಡೇಟಾ",
        "btn_delete": "🗑️ ನನ್ನ ಡೇಟಾ ಅಳಿಸಿ",
        "btn_confirm_delete": "⚠️ ಶಾಶ್ವತ ಅಳಿಸುವಿಕೆಯನ್ನು ದೃಢೀಕರಿಸಿ",
        "btn_edit_name": "✏️ ಹೆಸರು ಬದಲಿಸಿ",
        "btn_edit_dob": "🎂 ಜನ್ಮ ದಿನಾಂಕ ಬದಲಿಸಿ",
        "btn_edit_lang": "🌐 ಭಾಷೆ ಬದಲಿಸಿ",
        "btn_edit_loc": "📍 ಪ್ರದೇಶ / ನಗರ ಬದಲಿಸಿ",
        "btn_edit_rasi": "✨ ರಾಶಿ ಬದಲಿಸಿ",
        "btn_gold_weather": "🟡 ಚಿನ್ನ ⚪️ ಬೆಳ್ಳಿ | 🌦 ಹವಾಮಾನ [ON/OFF]",
        "gw_menu_title": "<b>🟡 ಚಿನ್ನ ⚪️ ಬೆಳ್ಳಿ | 🌦 ಹವಾಮಾನ [ON/OFF]</b>",
        "gw_menu_desc": "ನಿಮ್ಮ ದೈನಂದಿನ ಕಾರ್ಡ್‌ನಲ್ಲಿ ಯಾವ ವಿಭಾಗಗಳು ಕಾಣಿಸಬೇಕು ಎಂಬುದನ್ನು ಆಯ್ಕೆಮಾಡಿ:",
        "btn_toggle_gold_on": "🟡 ಚಿನ್ನ ⚪️ ಬೆಳ್ಳಿ: ON ✅",
        "btn_toggle_gold_off": "🟡 ಚಿನ್ನ ⚪️ ಬೆಳ್ಳಿ: OFF ⛔",
        "btn_toggle_weather_on": "🌦 ಹವಾಮಾನ: ON ✅",
        "btn_toggle_weather_off": "🌦 ಹವಾಮಾನ: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>ನಿಮ್ಮ ಪ್ರೊಫೈಲ್ ಮತ್ತು ಆದ್ಯತೆಗಳು</b>",
        "other_title": "📣 <b>ಇತರೆ ಸೇವೆಗಳು</b>",
        "other_body": "• ದೈನಂದಿನ ಪಂಚಾಂಗ, ರಾಶಿ, ಚಿನ್ನ ದರ / ಬೆಳ್ಳಿ ದರ ಮತ್ತು ಸ್ಥಳೀಯ ಹವಾಮಾನ ಮಾಹಿತಿ.",
        "help_title": "💬 <b>ಬೆಂಬಲ & ಪ್ರತಿಕ್ರಿಯೆ</b>",
        "help_prompt": "ನಿಮ್ಮ ಪ್ರತಿಕ್ರಿಯೆ, ಪ್ರಶ್ನೆ ಅಥವಾ ಸಹಾಯ ವಿನಂತಿಯನ್ನು ಇಲ್ಲಿಯೇ ಚಾಟ್‌ನಲ್ಲಿ ಟೈಪ್ ಮಾಡಿ ಕಳುಹಿಸಿ.",
        "help_received": "🙏 <b>ಧನ್ಯವಾದಗಳು!</b> ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಸ್ವೀಕರಿಸಲಾಗಿದೆ ಮತ್ತು ದಾಖಲಿಸಲಾಗಿದೆ.\n\nಟಿಕೆಟ್ ID: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 ಉತ್ತರಿಸಿ",
        "btn_user_resolved": "✅ ಪರಿಹರಿಸಲಾಗಿದೆ",
        "followup_prompt": "💬 <b>ಟಿಕೆಟ್ <code>{ticket_id}</code> — ಮುಂದುವರಿದ ಉತ್ತರ</b>\n\nನಮ್ಮ ಬೆಂಬಲ ತಂಡಕ್ಕೆ ಕಳುಹಿಸಲು ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಕೆಳಗೆ ಟೈಪ್ ಮಾಡಿ:",
        "followup_sent": "🙏 <b>ಉತ್ತರ ಕಳುಹಿಸಲಾಗಿದೆ!</b> ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಟಿಕೆಟ್ <code>{ticket_id}</code> ಗೆ ಸೇರಿಸಿ ಮತ್ತೆ ತೆರೆಯಲಾಗಿದೆ.",
        "btn_edit_csat": "✏️ ರೇಟಿಂಗ್ ಬದಲಾಯಿಸಿ",
        "csat_prompt": "🙏 <b>ದೃಢೀಕರಿಸಿದ್ದಕ್ಕಾಗಿ ಧನ್ಯವಾದಗಳು!</b>\n\nಟಿಕೆಟ್ <code>{ticket_id}</code> ಬೆಂಬಲದ ಬಗ್ಗೆ ನಿಮ್ಮ ತೃಪ್ತಿಯನ್ನು ರೇಟ್ ಮಾಡಿ (1 😞 = ಕಳಪೆ, 5 🤩 = ಅತ್ಯುತ್ತಮ):",
        "csat_thanks_low": "🙏 <b>ನಿಮ್ಮ {rating}/5 ಪ್ರತಿಕ್ರಿಯೆಗೆ ಧನ್ಯವಾದಗಳು.</b>\n\nಟಿಕೆಟ್ <code>{ticket_id}</code> ಸೇವೆಯಲ್ಲಿ ನಿಮ್ಮ ನಿರೀಕ್ಷೆಗಳನ್ನು ಪೂರೈಸಲು ಸಾಧ್ಯವಾಗದಿರುವುದಕ್ಕೆ ವಿಷಾದಿಸುತ್ತೇವೆ. ನಮ್ಮ ತಂಡ ಇದನ್ನು ಪರಿಶೀಲಿಸಲಿದೆ.",
        "csat_thanks_mid": "🙏 <b>ನಿಮ್ಮ {rating}/5 ರೇಟಿಂಗ್‌ಗೆ ಧನ್ಯವಾದಗಳು!</b>\n\nಟಿಕೆಟ್ <code>{ticket_id}</code> ಈಗ <b>ಪರಿಹರಿಸಲಾಗಿದೆ (Resolved)</b>. ನಮ್ಮ ಸೇವೆಯನ್ನು ಇನ್ನಷ್ಟು ಉತ್ತಮಗೊಳಿಸಲು ನಿಮ್ಮ ಪ್ರತಿಕ್ರಿಯೆ ಸಹಕಾರಿ.",
        "csat_thanks_high": "🌟 <b>ನಿಮ್ಮ ಅದ್ಭುತ {rating}/5 ರೇಟಿಂಗ್‌ಗೆ ಧನ್ಯವಾದಗಳು!</b>\n\nಟಿಕೆಟ್ <code>{ticket_id}</code> ಈಗ <b>ಪರಿಹರಿಸಲಾಗಿದೆ (Resolved)</b>. ನಿಮಗೆ ಸಹಾಯ ಮಾಡಲು ಸಾಧ್ಯವಾಗಿದ್ದಕ್ಕೆ ನಮಗೆ ಸಂತೋಷವಾಗಿದೆ!",
        "dpdpa_title": "🔒 <b>ಗೌಪ್ಯತೆ ಮತ್ತು ಡೇಟಾ (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>ಅರ್ಹತೆ:</b> <b>18 ವರ್ಷ ಮತ್ತು ಅದಕ್ಕಿಂತ ಹೆಚ್ಚಿನ ವಯಸ್ಸಿನವರಿಗೆ (18+)</b> ಮಾತ್ರ.\n"
            "• <b>ಉಳಿಸಲಾದ ಮಾಹಿತಿ:</b> ಹೆಸರು, ಭಾಷೆ, ಜನ್ಮ ದಿನಾಂಕ (18+ ದೃಢೀಕೃತ), ಪ್ರದೇಶ/ನಗರ, ರಾಶಿ, ಚಿನ್ನ/ಹವಾಮಾನ ಆದ್ಯತೆಗಳು ಮತ್ತು ನಿಮ್ಮ ಬೆಂಬಲ ಸಂದೇಶಗಳು.\n"
            "• <b>ಉದ್ದೇಶ:</b> ಬೆಳಿಗ್ಗೆ 04:30 AM IST AURA ಕಾರ್ಡ್ ವೈಯಕ್ತೀಕರಣ ಮತ್ತು ಬೆಂಬಲಕ್ಕಾಗಿ.\n"
            "• <b>ನಿಮ್ಮ ಹಕ್ಕುಗಳು:</b> ಪ್ರೊಫೈಲ್‌ನಲ್ಲಿ ಬದಲಿಸಿ ಅಥವಾ <b>ನನ್ನ ಡೇಟಾ ಅಳಿಸಿ</b> / /delete_data ಮೂಲಕ ಶಾಶ್ವతంగా ಅಳಿಸಿ."
        ),
        "confirm_delete_body": "⚠️ <b>ಡೇಟಾ ಅಳಿಸುವಿಕೆ ದೃಢೀಕರಣ (DPDPA 2023):</b>\nನಿಮ್ಮ ಪ್ರೊಫೈಲ್, ಆದ್ಯತೆಗಳು ಮತ್ತು ದಾಖಲೆಗಳನ್ನು ಶಾಶ್ವತವಾಗಿ ಅಳಿಸಲಾಗುತ್ತದೆ.",
        "erased_msg": "🗑️ DPDPA 2023 ಪ್ರಕಾರ ನಿಮ್ಮ ಡೇಟಾ ಶಾಶ್ವತವಾಗಿ ಅಳಿಸಲಾಗಿದೆ. ಮತ್ತೆ ಆರಂಭಿಸಲು /start ಒತ್ತಿರಿ.",
        "saved_msg": "✅ ಉಳಿಸಲಾಗಿದೆ: <b>{val}</b>",
    },
    "ml": {
        "greeting": "നമസ്കാരം, <b>{name}</b> 🙏",
        "schedule": "എല്ലാ ദിവസവും രാവിലെ <b>04:30 AM IST</b>-ന്, നിങ്ങളുടെ ദിവസം ശാന്തമായും ദൈവികമായും ആരംഭിക്കാൻ <b>ആശീർവാദത്തോടെ</b> ഒരു ദിവ്യ സന്ദേശം:",
        "b1": "• 🪔 {blessing_with} 🛕 ക്ഷേത്ര & വിശേഷ അറിയിപ്പുകൾ",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>ഘട്ടം 1 / 3</b> — നിങ്ങളുടെ ജനനത്തീയതി നൽകുക (ഉദാ: <code>15-08-1985</code>):",
        "invalid_dob": "ദയവായി <code>DD-MM-YYYY</code> മാതൃകയിൽ ശരിയായ ജനനത്തീയതി നൽകുക (ഉദാ: <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.\n⚠️ ഈ സേവനം <b>18 വയസ്സും അതിൽ കൂടുതലുമുള്ളവർക്ക്</b> മാത്രമാണ് ലഭ്യമായത്.",
        "step2": (
            "<b>ഘട്ടം 2 / 3</b> — നിങ്ങളുടെ പ്രദേശവും നഗരവും നൽകുക (അല്ലെങ്കിൽ നഗരം മാത്രം):\n"
            "<i>ഉദാഹരണം: <code>ബാന്ദ്ര, മുംബൈ</code> അല്ലെങ്കിൽ <code>കൊണാട്ട് പ്ലേസ്, ഡൽഹി</code> അല്ലെങ്കിൽ <code>ഇന്ദിരാനഗർ, ബെംഗളൂരു</code> അല്ലെങ്കിൽ <code>അഡയാർ, ചെന്നൈ</code> (<code>മുംബൈ</code> അല്ലെങ്കിൽ <code>ഡൽഹി</code> അല്ലെങ്കിൽ <code>ബെംഗളൂരു</code> അല്ലെങ്കിൽ <code>ചെന്നൈ</code>).\n"
            "എന്തുകൊണ്ട്? പ്രദേശം ചേർത്താൽ പ്രാദേശിക കാലാവസ്ഥയും മഴ വിവരവും കൂടുതൽ കൃത്യമാകും.</i>"
        ),
        "invalid_loc": "ദയവായി നിങ്ങളുടെ പ്രദേശവും നഗരവും നൽകുക (ഉദാ: <code>ബാന്ദ്ര, മുംബൈ</code>, <code>കൊണാട്ട് പ്ലേസ്, ഡൽഹി</code>, <code>ഇന്ദിരാനഗർ, ബെംഗളൂരു</code>, അല്ലെങ്കിൽ <code>അഡയാർ, ചെന്നൈ</code>):",
        "step3": "<b>ഘട്ടം 3 / 3</b> — നിങ്ങളുടെ രാശി തിരഞ്ഞെടുക്കുക:",
        "back_lang": "⬅️ ഭാഷയിലേക്ക് മടങ്ങുക",
        "back_dob": "⬅️ ജനനത്തീയതിയിലേക്ക് മടങ്ങുക",
        "back_loc": "⬅️ പ്രദേശം / നഗരത്തിലേക്ക് മടങ്ങുക",
        "back_card": "⬅️ കാർഡിലേക്ക് മടങ്ങുക",
        "back_simple": "⬅️ പിന്നിലേക്ക്",
        "back_profile": "⬅️ പ്രൊഫൈലിലേക്ക് മടങ്ങുക",
        "confirmed_title": "🙏 <b>സബ്സ്ക്രിപ്ഷൻ സ്ഥിരീകരിച്ചു — ആശീർവാദം സജീവം</b>",
        "lbl_name": "പേര്",
        "lbl_lang": "ഭാഷ",
        "lbl_dob": "ജനനത്തീയതി",
        "lbl_loc": "പ്രദേശം / നഗരം",
        "lbl_rasi": "രാശി",
        "lbl_gold_weather": "സ്വർണ്ണം & കാലാവസ്ഥ",
        "lbl_gold_silver_toggle": "സ്വർണ്ണ & വെള്ളി നിരക്ക്",
        "lbl_weather_toggle": "കാലാവസ്ഥ",
        "lbl_time": "<b>Daily Delivery:</b> <b>04:30 AM IST</b>",
        "btn_sample": "📨 ഇന്നത്തെ കാർഡ് ഇപ്പോൾ അയയ്ക്കുക",
        "btn_profile": "👤 പ്രൊഫൈൽ",
        "btn_other": "📣 മറ്റ് സേവനങ്ങൾ",
        "btn_pay": "🛍 ഷോപ്പ്",
        "btn_help": "💬 സഹായവും പ്രതികരണവും",
        "btn_translate": "🌐 Translate [ENG]",
        "btn_close_translation": "❌ Close Translation",
        "btn_privacy": "🔒 സ്വകാര്യത & ഡാറ്റ",
        "btn_delete": "🗑️ എന്റെ ഡാറ്റ നീക്കം ചെയ്യുക",
        "btn_confirm_delete": "⚠️ ശാശ്വത നീക്കം സ്ഥിരീകരിക്കുക",
        "btn_edit_name": "✏️ പേര് മാറ്റുക",
        "btn_edit_dob": "🎂 ജനനത്തീയതി മാറ്റുക",
        "btn_edit_lang": "🌐 ഭാഷ മാറ്റുക",
        "btn_edit_loc": "📍 പ്രദേശം / നഗരം മാറ്റുക",
        "btn_edit_rasi": "✨ രാശി മാറ്റുക",
        "btn_gold_weather": "🟡 സ്വർണ്ണം ⚪️ വെള്ളി | 🌦 കാലാവസ്ഥ [ON/OFF]",
        "gw_menu_title": "<b>🟡 സ്വർണ്ണം ⚪️ വെള്ളി | 🌦 കാലാവസ്ഥ [ON/OFF]</b>",
        "gw_menu_desc": "നിങ്ങളുടെ ദൈനംദിന കാർഡിൽ ഏതൊക്കെ വിഭാഗങ്ങൾ കാണണമെന്ന് തിരഞ്ഞെടുക്കുക:",
        "btn_toggle_gold_on": "🟡 സ്വർണ്ണം ⚪️ വെള്ളി: ON ✅",
        "btn_toggle_gold_off": "🟡 സ്വർണ്ണം ⚪️ വെള്ളി: OFF ⛔",
        "btn_toggle_weather_on": "🌦 കാലാവസ്ഥ: ON ✅",
        "btn_toggle_weather_off": "🌦 കാലാവസ്ഥ: OFF ⛔",
        "status_on": "ON",
        "status_off": "OFF",
        "profile_title": "👤 <b>നിങ്ങളുടെ പ്രൊഫൈലും മുൻഗണനകളും</b>",
        "other_title": "📣 <b>മറ്റ് സേവനങ്ങൾ</b>",
        "other_body": "• ദൈനംദിന പഞ്ചാംഗം, രാശി, സ്വർണ്ണ നിരക്ക് / വെള്ളി നിരക്ക് & പ്രാദേശിക കാലാവസ്ഥ വിവരങ്ങൾ.",
        "help_title": "💬 <b>സഹായവും പ്രതികരണവും</b>",
        "help_prompt": "നിങ്ങളുടെ അഭിപ്രായം, ചോദ്യം അല്ലെങ്കിൽ സഹായ അഭ്യർത്ഥന ഇവിടെത്തന്നെ ചാറ്റിൽ ടൈപ്പ് ചെയ്ത് അയയ്ക്കുക.",
        "help_received": "🙏 <b>നന്ദി!</b> നിങ്ങളുടെ സന്ദേശം ലഭിക്കുകയും രേഖപ്പെടുത്തുകയും ചെയ്തിട്ടുണ്ട്.\n\nടിക്കറ്റ് ID: <code>{ticket_id}</code>",
        "btn_user_reply": "💬 മറുപടി നൽകുക",
        "btn_user_resolved": "✅ പരിഹരിച്ചു",
        "followup_prompt": "💬 <b>ടിക്കറ്റ് <code>{ticket_id}</code> — തുടർ മറുപടി</b>\n\nഞങ്ങളുടെ സപ്പോർട്ട് ടീമിന് അയയ്ക്കാൻ നിങ്ങളുടെ മറുപടി താഴെ ടൈപ്പ് ചെയ്യുക:",
        "followup_sent": "🙏 <b>മറുപടി അയച്ചു!</b> നിങ്ങളുടെ സന്ദേശം ടിക്കറ്റ് <code>{ticket_id}</code>-ൽ ചേർത്ത് വീണ്ടും തുറന്നിരിക്കുന്നു.",
        "btn_edit_csat": "✏️ റേറ്റിംഗ് മാറ്റുക",
        "csat_prompt": "🙏 <b>സ്ഥിരീകരിച്ചതിന് നന്ദി!</b>\n\nടിക്കറ്റ് <code>{ticket_id}</code> സപ്പോർട്ടിൽ നിങ്ങൾ എത്രത്തോളം സംതൃപ്തനാണ്? താഴെ റേറ്റിംഗ് നൽകുക (1 😞 = മോശം, 5 🤩 = മികച്ചത്):",
        "csat_thanks_low": "🙏 <b>നിങ്ങളുടെ {rating}/5 പ്രതികരണത്തിന് നന്ദി.</b>\n\nടിക്കറ്റ് <code>{ticket_id}</code> സപ്പോർട്ടിൽ നിങ്ങളുടെ പ്രതീക്ഷയ്ക്കൊത്ത് ഉയരാൻ സാധിക്കാത്തതിൽ ഖേദിക്കുന്നു. സേവനം മെച്ചപ്പെടുത്താൻ ഞങ്ങളുടെ ടീം ഇത് പരിശോധിക്കും.",
        "csat_thanks_mid": "🙏 <b>നിങ്ങളുടെ {rating}/5 റേറ്റിംഗിന് നന്ദി!</b>\n\nടിക്കറ്റ് <code>{ticket_id}</code> ഇപ്പോൾ <b>പരിഹരിച്ചു (Resolved)</b> എന്ന് രേഖപ്പെടുത്തി. സേവനം കൂടുതൽ മെച്ചപ്പെടുത്താൻ നിങ്ങളുടെ അഭിപ്രായം സഹായിക്കും.",
        "csat_thanks_high": "🌟 <b>നിങ്ങളുടെ മികച്ച {rating}/5 റേറ്റിംഗിന് വളരെ നന്ദി!</b>\n\nടിക്കറ്റ് <code>{ticket_id}</code> ഇപ്പോൾ <b>പരിഹരിച്ചു (Resolved)</b> എന്ന് രേഖപ്പെടുത്തി. നിങ്ങളെ സഹായിക്കാൻ കഴിഞ്ഞതിൽ സന്തോഷമുണ്ട്!",
        "dpdpa_title": "🔒 <b>സ്വകാര്യത & ഡാറ്റ (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>യോഗ്യത:</b> <b>18 വയസ്സും അതിൽ കൂടുതലുമുള്ളവർക്ക് (18+)</b> മാത്രം.\n"
            "• <b>സൂക്ഷിക്കുന്ന വിവരങ്ങൾ:</b> പേര്, ഭാഷ, ജനനത്തീയതി (18+ സ്ഥിരീകരിച്ചത്), പ്രദേശം/നഗരം, രാശി, സ്വർണ്ണം/കാലാവസ്ഥ മുൻഗണനകൾ, നിങ്ങളുടെ സഹായ സന്ദേശങ്ങൾ.\n"
            "• <b>ഉദ്ദേശ്യം:</b> രാവിലെ 04:30 AM IST AURA കാർഡ് വ്യക്തിഗതമാക്കുന്നതിനും സഹായത്തിനും.\n"
            "• <b>നിങ്ങളുടെ അവകാശങ്ങൾ:</b> പ്രൊഫൈലിൽ മാറ്റാം അല്ലെങ്കിൽ <b>എന്റെ ഡാറ്റ നീക്കം ചെയ്യുക</b> / /delete_data വഴി പൂർണ്ണമായി നീക്കം ചെയ്യാം."
        ),
        "confirm_delete_body": "⚠️ <b>ഡാറ്റ നീക്കം സ്ഥിരീകരണം (DPDPA 2023):</b>\nനിങ്ങളുടെ പ്രൊഫൈൽ, മുൻഗണനകൾ, രേഖകൾ എന്നിവ ശാಶ್ವതമായി നീക്കം ചെയ്യപ്പെടും.",
        "erased_msg": "🗑️ DPDPA 2023 പ്രകാരം നിങ്ങളുടെ ഡാറ്റ പൂർണ്ണമായി നീക്കം ചെയ്തു. വീണ്ടും തുടങ്ങാൻ /start അമർത്തുക.",
        "saved_msg": "✅ അപ്ഡേറ്റ് ചെയ്തു: <b>{val}</b>",
    },
}

DB_POOL: Optional[asyncpg.Pool] = None
CACHED_WELCOME_VIDEO_ID: Optional[str] = os.environ.get("WELCOME_VIDEO_FILE_ID", "").strip() or None
CACHED_DEITY_PHOTO_IDS: dict[str, str] = {}
SUBSCRIBERS_COLUMNS: Optional[set[str]] = None
HAS_LOCALITY_COLUMN: Optional[bool] = None

# Tracks previously sent card message IDs & media metadata per chat so updates edit in-place
CHAT_CARD_HISTORY: dict[int, list[int]] = {}
CHAT_CARD_META: dict[int, dict[int, dict]] = {}

# Locality translation cache in memory: (raw_locality, target_lang) -> localized_locality
LOCALITY_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}

# Ticket & reply draft/audit stores (backed by Postgres tables support_tickets,
# support_ticket_replies, and admin_support_drafts with in-memory fallback)
SUPPORT_TICKET_STORE: dict[str, dict] = {}
ADMIN_CSAT_CARD_MSG_IDS: dict[str, int] = {}
PENDING_ADMIN_REPLIES: dict[str, dict] = {}
ADMIN_AWAITING_REPLY_CONTEXT: dict[int, dict] = {}

EXPECTED_SUBSCRIBER_DDL_COLUMNS = [
    ("first_name", "TEXT"),
    ("username", "TEXT"),
    ("preferred_language", "VARCHAR(8) DEFAULT 'en'"),
    ("dob", "VARCHAR(20)"),
    ("locality", "TEXT"),
    ("city", "TEXT"),
    ("rasi", "VARCHAR(32)"),
    ("show_gold_silver", "BOOLEAN DEFAULT TRUE"),
    ("show_weather", "BOOLEAN DEFAULT TRUE"),
    ("frequency", "SMALLINT DEFAULT 1"),
    ("is_active", "BOOLEAN DEFAULT TRUE"),
    ("consent_given_at", "TIMESTAMPTZ DEFAULT NOW()"),
    ("created_at", "TIMESTAMPTZ DEFAULT NOW()"),
    ("updated_at", "TIMESTAMPTZ DEFAULT NOW()"),
]

EXPECTED_SUPPORT_TICKET_DDL_COLUMNS = [
    ("ticket_id", "VARCHAR(32)"),
    ("telegram_id", "BIGINT"),
    ("username", "TEXT"),
    ("preferred_language", "VARCHAR(16) DEFAULT 'en'"),
    ("category", "VARCHAR(64) DEFAULT 'help_feedback'"),
    ("message_text", "TEXT"),
    ("original_message", "TEXT"),
    ("english_translation", "TEXT"),
    ("status", "VARCHAR(24) DEFAULT 'open'"),
    ("csat_rating", "SMALLINT"),
    ("email_dispatched", "BOOLEAN DEFAULT FALSE"),
    ("created_at", "TIMESTAMPTZ DEFAULT NOW()"),
    ("closed_at", "TIMESTAMPTZ"),
]

EXPECTED_SUPPORT_REPLY_DDL_COLUMNS = [
    ("ticket_id", "VARCHAR(32)"),
    ("telegram_id", "BIGINT"),
    ("admin_chat_id", "BIGINT"),
    ("delivery_mode", "VARCHAR(24) DEFAULT 'bilingual'"),
    ("english_reply", "TEXT"),
    ("localized_reply", "TEXT"),
    ("target_language", "VARCHAR(16) DEFAULT 'en'"),
    ("sent_successfully", "BOOLEAN DEFAULT TRUE"),
    ("created_at", "TIMESTAMPTZ DEFAULT NOW()"),
]

EXPECTED_ADMIN_DRAFT_DDL_COLUMNS = [
    ("token", "VARCHAR(64)"),
    ("ticket_id", "VARCHAR(32)"),
    ("telegram_id", "BIGINT"),
    ("admin_chat_id", "BIGINT"),
    ("user_lang", "VARCHAR(16) DEFAULT 'en'"),
    ("english_reply", "TEXT"),
    ("localized_reply", "TEXT"),
    ("status", "VARCHAR(24) DEFAULT 'pending'"),
    ("created_at", "TIMESTAMPTZ DEFAULT NOW()"),
    ("expires_at", "TIMESTAMPTZ DEFAULT (NOW() + INTERVAL '24 hours')"),
]


def bold_btn(label: str) -> str:
    """Returns plain unbolded inline keyboard button labels without raw HTML tags."""
    return re.sub(r"</?b>", "", label, flags=re.IGNORECASE)


def get_card_header(lang: Optional[str] = "en") -> str:
    return CARD_HEADERS.get(lang or "en") or CARD_HEADERS["en"]


def record_to_dict(row) -> dict:
    if row is None:
        return {}
    if isinstance(row, dict):
        return row
    try:
        return dict(row)
    except Exception:
        return {k: row[k] for k in row.keys()} if hasattr(row, "keys") else {}


def copy_for(lang: Optional[str]) -> dict:
    return WELCOME_COPY.get(lang or "en") or WELCOME_COPY["en"]


def get_wow_label(lang: Optional[str]) -> str:
    return WOW_LABELS.get(lang or "en") or WOW_LABELS["en"]


def get_quote_label(lang: Optional[str]) -> str:
    return QUOTE_LABELS.get(lang or "en") or QUOTE_LABELS["en"]


def get_blessing_with_label(lang: Optional[str]) -> str:
    return BLESSING_WITH_LABELS.get(lang or "en") or BLESSING_WITH_LABELS["en"]


def get_gold_rate_label(lang: Optional[str]) -> str:
    return GOLD_RATE_LABELS.get(lang or "en") or GOLD_RATE_LABELS["en"]


def get_silver_rate_label(lang: Optional[str]) -> str:
    return SILVER_RATE_LABELS.get(lang or "en") or SILVER_RATE_LABELS["en"]


def get_rasi_display(rasi_code: Optional[str], lang: str = "en") -> str:
    code = (rasi_code or "mesham").lower()
    for r_code, _, r_map in RASIS:
        if r_code == code:
            return r_map.get(lang) or r_map["en"]
    return code.title()


def get_rasi_button_label(rasi_code: Optional[str], lang: str = "en") -> str:
    code = (rasi_code or "mesham").lower()
    label = get_rasi_display(code, lang)
    primary_symbol = RASI_SYMBOLS.get(code, ("✨", ""))[0]
    return f"{primary_symbol} {label}".strip()


def get_rasi_symbol_header(rasi_code: Optional[str], lang: str = "en") -> str:
    code = (rasi_code or "mesham").lower()
    name_label = get_rasi_display(code, lang)
    emblem, glyph = RASI_SYMBOLS.get(code, ("✨", "🔮"))
    return f"{emblem}/{glyph} {name_label}".strip()


def normalize_city_key(raw_city: Optional[str]) -> str:
    city_part = raw_city.split(",")[-1].strip().lower() if raw_city else "chennai"
    cleaned = re.sub(r"[^a-z0-9]+", "_", city_part).strip("_")
    return cleaned or "chennai"


def normalize_locality_key(raw_loc: Optional[str]) -> str:
    s = re.sub(r"\s+", " ", (raw_loc or "chennai").strip().lower())
    cleaned = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return cleaned or "chennai"


def resolve_bullion_region(raw_loc: Optional[str]) -> str:
    if not raw_loc:
        return "TAMIL_NADU"
    parts = [re.sub(r"\s+", " ", p.strip().lower()) for p in raw_loc.split(",") if p.strip()]
    for part in reversed(parts):
        if part in CITY_BULLION_REGION_MAP:
            return CITY_BULLION_REGION_MAP[part]
    full_norm = re.sub(r"\s+", " ", raw_loc.strip().lower())
    if full_norm in CITY_BULLION_REGION_MAP:
        return CITY_BULLION_REGION_MAP[full_norm]
    return "INDIA"


def _parse_bool_flag(val, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in ("true", "t", "1", "yes", "y", "on"):
        return True
    if s in ("false", "f", "0", "no", "n", "off"):
        return False
    return default


def parse_and_validate_adult_dob(raw_dob: str, ref_date: Optional[date] = None) -> tuple[Optional[str], str]:
    """Validates DD-MM-YYYY (or DD/MM/YYYY) date and verifies age >= 18.
    Returns (normalized_dob_str, status_code) where status_code is 'ok', 'invalid', or 'underage'.
    """
    cleaned = (raw_dob or "").strip().replace("/", "-")
    if not re.match(r"^\d{2}-\d{2}-\d{4}$", cleaned):
        return None, "invalid"
    try:
        parsed_dt = datetime.strptime(cleaned, "%d-%m-%Y").date()
    except ValueError:
        return None, "invalid"

    today = ref_date or datetime.now(IST).date()
    if parsed_dt > today or parsed_dt.year < 1900:
        return None, "invalid"

    age = today.year - parsed_dt.year - ((today.month, today.day) < (parsed_dt.month, parsed_dt.day))
    if age < MIN_AGE_YEARS:
        return None, "underage"

    return parsed_dt.strftime("%d-%m-%Y"), "ok"


def _parse_admin_support_chat_id(raw_val: str) -> tuple[Optional[int], Optional[str]]:
    cleaned = (raw_val or "").strip()
    if not cleaned:
        return None, "ADMIN_SUPPORT_CHAT_ID is empty or unset"
    try:
        return int(cleaned), None
    except ValueError:
        return None, f"ADMIN_SUPPORT_CHAT_ID is not a valid integer chat ID: {cleaned!r}"


def generate_ticket_id(now_ist: Optional[datetime] = None) -> str:
    dt = now_ist or datetime.now(IST)
    suffix = random.randint(1000, 9999)
    return f"TKT-{dt.strftime('%Y%m%d')}-{suffix:04d}"


def _has_non_latin_script(text: str) -> bool:
    """Returns True if text contains non-ASCII or non-Latin characters (e.g., Indic scripts)."""
    if not text:
        return False
    for ch in text:
        if not ch.isascii() and ch.isalpha():
            return True
    return False


def _is_meaningful_translation(source_text: str, candidate: Optional[str], target_lang: str) -> bool:
    """Validates whether candidate represents an actual translation rather than an echo/failure."""
    if not candidate:
        return False
    cand = candidate.strip()
    src = (source_text or "").strip()
    tgt = (target_lang or "en").split("-")[0].lower()
    if not cand or cand.lower() == src.lower():
        return False
    if tgt != "en" and cand.isascii() and src.isascii():
        return False
    if tgt == "en" and _has_non_latin_script(src) and not cand.isascii():
        ascii_letters = sum(1 for c in cand if "a" <= c.lower() <= "z")
        if ascii_letters < 2:
            return False
    return True


def _phonetic_transliterate_to_script(text: str, target_lang: str) -> str:
    """Deterministic phonetic syllable fallback into target Indian script when translation echoes Latin."""
    if target_lang == "en" or not text.strip():
        return text

    syllables = [
        ("shree", {"ta": "ஸ்ரீ", "hi": "श्री", "te": "శ్రీ", "kn": "ಶ್ರೀ", "ml": "ശ്രീ"}),
        ("sri", {"ta": "ஸ்ரீ", "hi": "श्री", "te": "శ్రీ", "kn": "ಶ್ರೀ", "ml": "ശ്രീ"}),
        ("nagar", {"ta": "நகர்", "hi": "नगर", "te": "నగర్", "kn": "ನಗರ", "ml": "നഗർ"}),
        ("road", {"ta": "சாலை", "hi": "रोड", "te": "రోడ్", "kn": "ರೋಡ್", "ml": "റോഡ്"}),
        ("rd", {"ta": "சாலை", "hi": "रोड", "te": "రోడ్", "kn": "ರೋಡ್", "ml": "റോഡ്"}),
        ("puram", {"ta": "புரம்", "hi": "पुरम", "te": "పురం", "kn": "ಪುರಂ", "ml": "പുരം"}),
        ("pettai", {"ta": "பேட்டை", "hi": "पेट", "te": "పేట", "kn": "ಪೇಟೆ", "ml": "പേട്ട"}),
        ("wadi", {"ta": "வாடி", "hi": "वाड़ी", "te": "వాడి", "kn": "ವಾಡಿ", "ml": "വാടി"}),
        ("kuppam", {"ta": "குப்பம்", "hi": "कुप्पम", "te": "కుప్పం", "kn": "ಕುಪ್ಪಂ", "ml": "കുപ്പം"}),
        ("avadi", {"ta": "ஆவடி", "hi": "आवडी", "te": "ఆవడి", "kn": "ಆವಡಿ", "ml": "ആവഡി"}),
        ("jones", {"ta": "ஜோன்ஸ்", "hi": "जोन्स", "te": "జోన్స్", "kn": "ಜೋನ್ಸ್", "ml": "ജോൺസ്"}),
    ]

    lowered = re.sub(r"[^a-z0-9\s]+", " ", text.lower()).strip()
    words = [w for w in lowered.split() if w]
    if not words:
        return text

    out_words: list[str] = []
    for w in words:
        matched_word = None
        for token, script_map in syllables:
            if w == token and target_lang in script_map:
                matched_word = script_map[target_lang]
                break
        if matched_word:
            out_words.append(matched_word)
            continue

        # Syllable chunker for general Latin locality/street names
        chunks = re.findall(r"(?:sh|ch|th|dh|kh|gh|ph|bh|[bcdfghjklmnpqrstvwxyz])+[aeiou]*|[aeiou]+", w)
        if not chunks:
            out_words.append(w)
            continue
        built = []
        for ch in chunks:
            sub_hit = None
            for token, script_map in syllables:
                if ch == token and target_lang in script_map:
                    sub_hit = script_map[target_lang]
                    break
            if sub_hit:
                built.append(sub_hit)
            else:
                # Map phonetic chunks to closest target script character
                first_c = ch[0]
                char_fallback = {
                    "ta": {
                        "a": "அ", "e": "எ", "i": "இ", "o": "ஒ", "u": "உ",
                        "k": "க", "g": "க", "c": "ச", "s": "ச", "t": "த",
                        "d": "த", "n": "ந", "p": "ப", "b": "ப", "m": "ம",
                        "y": "ய", "r": "ர", "l": "ல", "v": "வ", "w": "வ",
                        "j": "ஜ", "h": "ஹ",
                    },
                    "hi": {
                        "a": "अ", "e": "ए", "i": "इ", "o": "ओ", "u": "उ",
                        "k": "क", "g": "ग", "c": "च", "s": "स", "t": "त",
                        "d": "द", "n": "न", "p": "प", "b": "ब", "m": "म",
                        "y": "य", "r": "र", "l": "ल", "v": "व", "w": "व",
                        "j": "ज", "h": "ह",
                    },
                    "te": {
                        "a": "అ", "e": "ఎ", "i": "ఇ", "o": "ఒ", "u": "ఉ",
                        "k": "క", "g": "గ", "c": "చ", "s": "స", "t": "త",
                        "d": "ద", "n": "న", "p": "ప", "b": "బ", "m": "మ",
                        "y": "య", "r": "ర", "l": "ల", "v": "వ", "w": "వ",
                        "j": "జ", "h": "హ",
                    },
                    "kn": {
                        "a": "ಅ", "e": "ಎ", "i": "ಇ", "o": "ಒ", "u": "ಉ",
                        "k": "ಕ", "g": "ಗ", "c": "ಚ", "s": "ಸ", "t": "ತ",
                        "d": "ದ", "n": "ನ", "p": "ಪ", "b": "ಬ", "m": "ಮ",
                        "y": "ಯ", "r": "ರ", "l": "ಲ", "v": "ವ", "w": "ವ",
                        "j": "ಜ", "h": "ಹ",
                    },
                    "ml": {
                        "a": "അ", "e": "എ", "i": "ഇ", "o": "ഒ", "u": "ഉ",
                        "k": "ക", "g": "ഗ", "c": "ച", "s": "സ", "t": "ത",
                        "d": "ദ", "n": "ന", "p": "പ", "b": "ബ", "m": "മ",
                        "y": "യ", "r": "ര", "l": "ല", "v": "വ", "w": "വ",
                        "j": "ജ", "h": "ഹ",
                    },
                }.get(target_lang, {})
                built.append(char_fallback.get(first_c, ch))
        out_words.append("".join(built))

    return " ".join(out_words).strip() or text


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
    allow_phonetic_fallback: bool = False,
) -> str:
    """Resilient translation helper with retries, exponential backoff, chunking & secondary endpoint."""
    src = (source_lang or "auto").split("-")[0].lower()
    tgt = (target_lang or "en").split("-")[0].lower()
    if not text.strip() or src == tgt:
        return text

    chunks = _split_text_chunks(text.strip(), max_len=350)
    translated_chunks: list[str] = []

    async with aiohttp.ClientSession() as session:
        for chunk in chunks:
            out_chunk: Optional[str] = None
            for attempt in range(3):
                cand = await _single_endpoint_translate(session, chunk, src, tgt)
                if _is_meaningful_translation(chunk, cand, tgt):
                    out_chunk = cand
                    break
                await asyncio.sleep(0.4 * (2 ** attempt) + random.uniform(0.05, 0.2))
            if not out_chunk and allow_phonetic_fallback and tgt != "en" and chunk.isascii():
                out_chunk = _phonetic_transliterate_to_script(chunk, tgt)
            translated_chunks.append((out_chunk or chunk).strip())

    combined = " ".join(translated_chunks).strip()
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
    """Renders locality/city cleanly in target_lang using curated mappings, contextual translation,
    and phonetic transliteration fallback so non-English UI avoids raw echoed Latin strings."""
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
        result = curated_full or base_val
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
            contextual_query = f"{part}, India" if part.isascii() and "india" not in part.lower() else part
            translated = await translate_text_resilient(
                contextual_query,
                "auto",
                tgt,
                allow_phonetic_fallback=False,
            )
            if not _is_meaningful_translation(contextual_query, translated, tgt):
                translated = await translate_text_resilient(
                    part,
                    "auto",
                    tgt,
                    allow_phonetic_fallback=False,
                )
            if _is_meaningful_translation(part, translated, tgt):
                clean_part = translated.strip()
            elif part.isascii():
                clean_part = _phonetic_transliterate_to_script(part, tgt)
            else:
                clean_part = part

        LOCALITY_TRANSLATION_CACHE[part_key] = clean_part
        localized_parts.append(clean_part)

    rendered = ", ".join(localized_parts)
    LOCALITY_TRANSLATION_CACHE[cache_key] = rendered
    return rendered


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
    """Resolves DEITY_DAY blessing text aligned strictly to target_date's IST weekday."""
    ref_date = target_date or datetime.now(IST).date()
    weekday = ref_date.weekday()
    day_long = DAY_NAMES_LOWER.get(weekday, "")
    day_short = DAY_SHORT_LOWER.get(weekday, "")
    day_defaults = BUILT_IN_DEITY_7DAY.get(day_short) or LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    fallback_blessing = day_defaults.get(lang) if isinstance(day_defaults, dict) else LOCALIZED_CARD_DEFAULTS["en"]["deity"]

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

    return fallback_blessing


# ---------------------------------------------------------------------------
# Database Helpers (asyncpg with Dynamic Schema Introspection & Self-Healing)
# ---------------------------------------------------------------------------
async def get_db_pool() -> asyncpg.Pool:
    global DB_POOL
    if DB_POOL is None or DB_POOL._closed:
        DB_POOL = await asyncpg.create_pool(
            dsn=DATABASE_URL,
            min_size=1,
            max_size=5,
            statement_cache_size=0,
        )
    return DB_POOL


async def _fetch_subscribers_columns(conn: asyncpg.Connection) -> set[str]:
    global SUBSCRIBERS_COLUMNS, HAS_LOCALITY_COLUMN
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'subscribers';
        """
    )
    cols = {str(r["column_name"]) for r in rows}
    if cols:
        SUBSCRIBERS_COLUMNS = cols
        HAS_LOCALITY_COLUMN = "locality" in cols
    return cols


async def _reconcile_subscribers_columns(conn: asyncpg.Connection, force_refresh: bool = False) -> set[str]:
    global SUBSCRIBERS_COLUMNS, HAS_LOCALITY_COLUMN
    if SUBSCRIBERS_COLUMNS is not None and not force_refresh:
        return SUBSCRIBERS_COLUMNS

    for col_name, col_type in EXPECTED_SUBSCRIBER_DDL_COLUMNS:
        try:
            await conn.execute(
                f"ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS {col_name} {col_type};"
            )
        except Exception as exc:
            logger.debug("Column add skipped for %s: %s", col_name, exc)

    cols = await _fetch_subscribers_columns(conn)
    return cols


async def _reconcile_support_tickets_columns(conn: asyncpg.Connection) -> set[str]:
    for col_name, col_type in EXPECTED_SUPPORT_TICKET_DDL_COLUMNS:
        try:
            await conn.execute(
                f"ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS {col_name} {col_type};"
            )
        except Exception as exc:
            logger.debug("support_tickets column add skipped for %s: %s", col_name, exc)
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'support_tickets';
        """
    )
    return {str(r["column_name"]) for r in rows}


async def _reconcile_support_reply_columns(conn: asyncpg.Connection) -> set[str]:
    for col_name, col_type in EXPECTED_SUPPORT_REPLY_DDL_COLUMNS:
        try:
            await conn.execute(
                f"ALTER TABLE support_ticket_replies ADD COLUMN IF NOT EXISTS {col_name} {col_type};"
            )
        except Exception as exc:
            logger.debug("support_ticket_replies column add skipped for %s: %s", col_name, exc)
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'support_ticket_replies';
        """
    )
    return {str(r["column_name"]) for r in rows}


async def _reconcile_admin_draft_columns(conn: asyncpg.Connection) -> set[str]:
    for col_name, col_type in EXPECTED_ADMIN_DRAFT_DDL_COLUMNS:
        try:
            await conn.execute(
                f"ALTER TABLE admin_support_drafts ADD COLUMN IF NOT EXISTS {col_name} {col_type};"
            )
        except Exception as exc:
            logger.debug("admin_support_drafts column add skipped for %s: %s", col_name, exc)
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'admin_support_drafts';
        """
    )
    return {str(r["column_name"]) for r in rows}


async def ensure_subscribers_schema() -> None:
    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS subscribers (
            telegram_id BIGINT PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            preferred_language VARCHAR(8) DEFAULT 'en',
            dob VARCHAR(20),
            locality TEXT,
            city TEXT,
            rasi VARCHAR(32),
            show_gold_silver BOOLEAN DEFAULT TRUE,
            show_weather BOOLEAN DEFAULT TRUE,
            frequency SMALLINT DEFAULT 1,
            is_active BOOLEAN DEFAULT TRUE,
            consent_given_at TIMESTAMPTZ DEFAULT NOW(),
            created_at TIMESTAMPTZ DEFAULT NOW(),
            updated_at TIMESTAMPTZ DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS daily_shared_cache (
            edition_date DATE NOT NULL,
            bucket_type VARCHAR(32) NOT NULL,
            bucket_key VARCHAR(128) NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (edition_date, bucket_type, bucket_key)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS locality_geocodes (
            locality_key VARCHAR(160) PRIMARY KEY,
            query_label TEXT NOT NULL,
            lat DOUBLE PRECISION NOT NULL,
            lon DOUBLE PRECISION NOT NULL,
            updated_at TIMESTAMPTZ DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS support_feedback (
            id SERIAL PRIMARY KEY,
            telegram_id BIGINT NOT NULL,
            username TEXT,
            preferred_language VARCHAR(8),
            message_text TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS support_tickets (
            id SERIAL PRIMARY KEY,
            ticket_id VARCHAR(32) UNIQUE,
            telegram_id BIGINT NOT NULL,
            username TEXT,
            preferred_language VARCHAR(16) DEFAULT 'en',
            category VARCHAR(64) DEFAULT 'help_feedback',
            message_text TEXT,
            original_message TEXT,
            english_translation TEXT,
            status VARCHAR(24) DEFAULT 'open',
            csat_rating SMALLINT,
            email_dispatched BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            closed_at TIMESTAMPTZ
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS support_ticket_replies (
            id SERIAL PRIMARY KEY,
            ticket_id VARCHAR(32),
            telegram_id BIGINT NOT NULL,
            admin_chat_id BIGINT,
            delivery_mode VARCHAR(24) DEFAULT 'bilingual',
            english_reply TEXT NOT NULL,
            localized_reply TEXT,
            target_language VARCHAR(16) DEFAULT 'en',
            sent_successfully BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS admin_support_drafts (
            token VARCHAR(64) PRIMARY KEY,
            ticket_id VARCHAR(32),
            telegram_id BIGINT NOT NULL,
            admin_chat_id BIGINT NOT NULL,
            user_lang VARCHAR(16) DEFAULT 'en',
            english_reply TEXT NOT NULL,
            localized_reply TEXT,
            status VARCHAR(24) DEFAULT 'pending',
            created_at TIMESTAMPTZ DEFAULT NOW(),
            expires_at TIMESTAMPTZ DEFAULT (NOW() + INTERVAL '24 hours')
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS message_ratings (
            id SERIAL PRIMARY KEY,
            telegram_id BIGINT NOT NULL,
            edition_date DATE NOT NULL,
            rating SMALLINT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE (telegram_id, edition_date)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS daily_deliveries (
            telegram_id BIGINT NOT NULL,
            edition_date DATE NOT NULL,
            message_id BIGINT,
            delivered_at TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (telegram_id, edition_date)
        );
        """,
    ]
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            for stmt in ddl_statements:
                await conn.execute(stmt)
            await conn.execute("ALTER TABLE daily_deliveries ADD COLUMN IF NOT EXISTS message_id BIGINT;")
            cols = await _reconcile_subscribers_columns(conn, force_refresh=True)
            tkt_cols = await _reconcile_support_tickets_columns(conn)
            rep_cols = await _reconcile_support_reply_columns(conn)
            drf_cols = await _reconcile_admin_draft_columns(conn)
            logger.info(
                "Database schema verified successfully. subscribers=%s | support_tickets=%s | "
                "support_ticket_replies=%s | admin_support_drafts=%s",
                sorted(cols),
                sorted(tkt_cols),
                sorted(rep_cols),
                sorted(drf_cols),
            )
    except Exception as exc:
        logger.error("Schema check notice: %s", exc)


# ---------------------------------------------------------------------------
# Locality Weather (Open-Meteo + Postgres Geocode Cache) & Gold/Silver Helpers
# ---------------------------------------------------------------------------
async def _get_or_geocode_locality(raw_locality: str) -> Optional[tuple[float, float]]:
    loc_key = normalize_locality_key(raw_locality)
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT lat, lon FROM locality_geocodes WHERE locality_key = $1;",
                loc_key,
            )
            if row and row["lat"] is not None and row["lon"] is not None:
                return float(row["lat"]), float(row["lon"])
    except Exception as exc:
        logger.error("Geocode cache read error for %s: %s", loc_key, exc)

    candidates = []
    if raw_locality and raw_locality.strip():
        candidates.append(raw_locality.strip())
    if "," in (raw_locality or ""):
        city_only = raw_locality.split(",")[-1].strip()
        if city_only and city_only not in candidates:
            candidates.append(city_only)

    lat: Optional[float] = None
    lon: Optional[float] = None
    async with aiohttp.ClientSession() as session:
        for q_str in candidates:
            try:
                async with session.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": q_str, "count": 1, "language": "en", "format": "json"},
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        results = (data or {}).get("results") or []
                        if results:
                            lat = float(results[0]["latitude"])
                            lon = float(results[0]["longitude"])
                            break
            except Exception as exc:
                logger.warning("Open-Meteo geocoding error for %r: %s", q_str, exc)

    if lat is not None and lon is not None:
        try:
            pool = await get_db_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO locality_geocodes (locality_key, query_label, lat, lon, updated_at)
                    VALUES ($1, $2, $3, $4, NOW())
                    ON CONFLICT (locality_key)
                    DO UPDATE SET lat = EXCLUDED.lat, lon = EXCLUDED.lon, updated_at = NOW();
                    """,
                    loc_key,
                    raw_locality,
                    lat,
                    lon,
                )
        except Exception as exc:
            logger.error("Geocode cache upsert error for %s: %s", loc_key, exc)
        return lat, lon
    return None


async def fetch_live_locality_weather(raw_locality: str, lang: str) -> Optional[str]:
    coords = await _get_or_geocode_locality(raw_locality)
    if not coords:
        return None
    lat, lon = coords
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,weather_code",
                    "daily": "precipitation_probability_max",
                    "timezone": "Asia/Kolkata",
                    "forecast_days": 1,
                },
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                cur = (data or {}).get("current") or {}
                daily = (data or {}).get("daily") or {}
                temp = cur.get("temperature_2m")
                rain_list = daily.get("precipitation_probability_max") or []
                rain_pct = rain_list[0] if rain_list else None
                loc_label = await render_localized_locality(raw_locality, lang)

                if lang == "ta":
                    base = f"🌦 <b>வானிலை [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>வானிலை [{loc_label}]:</b> சீரான வானிலை"
                    if rain_pct is not None:
                        base += f" • {rain_pct}% மழை வாய்ப்பு"
                    return base
                if lang == "hi":
                    base = f"🌦 <b>मौसम [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>मौसम [{loc_label}]:</b> सामान्य मौसम"
                    if rain_pct is not None:
                        base += f" • {rain_pct}% बारिश की संभावना"
                    return base
                if lang == "te":
                    base = f"🌦 <b>వాతావరణం [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>వాతావరణం [{loc_label}]:</b> సాధారణ వాతావరణం"
                    if rain_pct is not None:
                        base += f" • {rain_pct}% వర్షం అవకాశం"
                    return base
                if lang == "kn":
                    base = f"🌦 <b>ಹವಾಮಾನ [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>ಹವಾಮಾನ [{loc_label}]:</b> ಸಾಮಾನ್ಯ ಹವಾಮಾನ"
                    if rain_pct is not None:
                        base += f" • {rain_pct}% ಮಳೆ ಸಾಧ್ಯತೆ"
                    return base
                if lang == "ml":
                    base = f"🌦 <b>കാലാവസ്ഥ [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>കാലാവസ്ഥ [{loc_label}]:</b> സാധാരണ കാലാവസ്ഥ"
                    if rain_pct is not None:
                        base += f" • {rain_pct}% മഴ സാധ്യത"
                    return base

                base = f"🌦 <b>Weather [{loc_label}]:</b> {temp}°C" if temp is not None else f"🌦 <b>Weather [{loc_label}]:</b> Pleasant conditions"
                if rain_pct is not None:
                    base += f" • {rain_pct}% rain chance"
                return base
    except Exception as exc:
        logger.warning("Open-Meteo forecast error for %s (%s,%s): %s", raw_locality, lat, lon, exc)
        return None


def _format_localized_gold_block(gold_dict: dict, raw_locality: str, lang: str, today_ist: date) -> str:
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    g_lbl = get_gold_rate_label(lang)
    s_lbl = get_silver_rate_label(lang)
    gold_24k = gold_dict.get("gold_24k_per_10g") or gold_dict.get("gold_24k") or gold_dict.get("gold_10g")
    gold_22k = gold_dict.get("gold_22k_per_10g") or gold_dict.get("gold_22k") or gold_dict.get("gold_22k_10g")
    silver_1kg = gold_dict.get("silver_per_kg") or gold_dict.get("silver_1kg") or gold_dict.get("silver")
    as_of = str(gold_dict.get("as_of_date") or gold_dict.get("date") or today_ist.strftime("%d %b %Y"))

    if gold_24k or gold_22k or silver_1kg:
        parts = []
        if gold_24k:
            parts.append(f"🟡 <b>{g_lbl} (24K/10g):</b> ₹{gold_24k}")
        if gold_22k:
            parts.append(f"<b>22K/10g:</b> ₹{gold_22k}")
        if silver_1kg:
            parts.append(f"⚪️ <b>{s_lbl} (1kg):</b> ₹{silver_1kg}")
        return " | ".join(parts) + f" <i>[{as_of}]</i>"

    localized_str = gold_dict.get(lang)
    if isinstance(localized_str, str) and localized_str.strip():
        return (
            localized_str.replace("Gold Rate", g_lbl)
            .replace("Silver Rate", s_lbl)
        )

    return defaults["gold"].format(date=today_ist.strftime("%d %b %Y"))


# ---------------------------------------------------------------------------
# Delivery & Cleanup Helpers
# ---------------------------------------------------------------------------
async def record_daily_delivery_with_message_id(
    telegram_id: int,
    edition_date_obj: date,
    message_id: Optional[int],
) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute("ALTER TABLE daily_deliveries ADD COLUMN IF NOT EXISTS message_id BIGINT;")
            await conn.execute(
                """
                INSERT INTO daily_deliveries (telegram_id, edition_date, message_id, delivered_at)
                VALUES ($1, $2, $3, NOW())
                ON CONFLICT (telegram_id, edition_date)
                DO UPDATE SET
                    message_id = COALESCE(EXCLUDED.message_id, daily_deliveries.message_id),
                    delivered_at = NOW();
                """,
                telegram_id,
                edition_date_obj,
                message_id,
            )
    except Exception as exc:
        logger.debug("record_daily_delivery_with_message_id skipped: %s", exc)


async def cleanup_prior_daily_deliveries(
    bot,
    chat_id: int,
    telegram_id: int,
    today_ist: date,
) -> None:
    """Deletes previous daily cards tracked in daily_deliveries while keeping pinned cards exempt."""
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute("ALTER TABLE daily_deliveries ADD COLUMN IF NOT EXISTS message_id BIGINT;")
            rows = await conn.fetch(
                """
                SELECT edition_date, message_id
                FROM daily_deliveries
                WHERE telegram_id = $1
                  AND edition_date < $2
                  AND message_id IS NOT NULL
                ORDER BY edition_date DESC
                LIMIT 10;
                """,
                telegram_id,
                today_ist,
            )
    except Exception as exc:
        logger.debug("cleanup_prior_daily_deliveries DB read skipped: %s", exc)
        return

    if not rows:
        return

    pinned_msg_id: Optional[int] = None
    try:
        chat_obj = await bot.get_chat(chat_id=chat_id)
        if getattr(chat_obj, "pinned_message", None) and getattr(chat_obj.pinned_message, "message_id", None):
            pinned_msg_id = int(chat_obj.pinned_message.message_id)
    except Exception as exc:
        logger.debug("Could not fetch pinned_message for chat %s: %s", chat_id, exc)

    deleted_dates: list[date] = []
    for r in rows:
        mid = int(r["message_id"])
        ed_dt = r["edition_date"]
        if pinned_msg_id is not None and mid == pinned_msg_id:
            logger.info("Skipping pinned daily card msg_id=%s (edition=%s) for uid=%s", mid, ed_dt, telegram_id)
            continue
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
            deleted_dates.append(ed_dt)
        except Exception:
            pass

    if deleted_dates:
        try:
            pool = await get_db_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE daily_deliveries
                    SET message_id = NULL
                    WHERE telegram_id = $1 AND edition_date = ANY($2::date[]); 
                    """,
                    telegram_id,
                    deleted_dates,
                )
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Support Ticket Persistence, Reply Audit Log, Drafts & Guided Reply Preview
# ---------------------------------------------------------------------------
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


async def _insert_support_ticket_record(
    ticket_id: str,
    telegram_id: int,
    username: str,
    lang: str,
    category: str,
    message_text: str,
    english_translation: str,
    email_dispatched: bool,
) -> None:
    record_obj = {
        "ticket_id": ticket_id,
        "telegram_id": telegram_id,
        "username": username,
        "preferred_language": lang,
        "category": category,
        "message_text": message_text,
        "original_message": message_text,
        "english_translation": english_translation,
        "status": "open",
        "email_dispatched": email_dispatched,
    }
    SUPPORT_TICKET_STORE[ticket_id.upper()] = record_obj
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            ins_cols: list[str] = []
            placeholders: list[str] = []
            params: list[object] = []
            for k, v in record_obj.items():
                if k in cols:
                    ins_cols.append(k)
                    params.append(v)
                    placeholders.append(f"${len(params)}")
            if "created_at" in cols:
                ins_cols.append("created_at")
                placeholders.append("NOW()")
            sql = f"INSERT INTO support_tickets ({', '.join(ins_cols)}) VALUES ({', '.join(placeholders)});"
            await conn.execute(sql, *params)
    except Exception as exc:
        logger.error("Failed persisting support_ticket %s to DB: %s", ticket_id, exc)


async def _lookup_ticket_in_db(ticket_id: str) -> Optional[dict]:
    norm_id = (ticket_id or "").strip().upper()
    if not norm_id:
        return None
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            if "ticket_id" not in cols:
                return SUPPORT_TICKET_STORE.get(norm_id)
            row = await conn.fetchrow(
                """
                SELECT *
                FROM support_tickets
                WHERE UPPER(ticket_id) = $1
                ORDER BY created_at DESC NULLS LAST
                LIMIT 1;
                """,
                norm_id,
            )
            if row:
                d = record_to_dict(row)
                SUPPORT_TICKET_STORE[norm_id] = d
                return d
    except Exception as exc:
        logger.error("Failed looking up support_ticket %s in DB: %s", norm_id, exc)
    return SUPPORT_TICKET_STORE.get(norm_id)


async def _mark_ticket_replied_in_db(
    ticket_id: Optional[str],
    telegram_id: int,
) -> None:
    if ticket_id and ticket_id.upper() in SUPPORT_TICKET_STORE:
        SUPPORT_TICKET_STORE[ticket_id.upper()]["status"] = "replied"
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            set_parts: list[str] = []
            if "status" in cols:
                set_parts.append("status = 'replied'")
            if "closed_at" in cols:
                set_parts.append("closed_at = NOW()")
            if not set_parts:
                return
            if ticket_id and "ticket_id" in cols:
                await conn.execute(
                    f"UPDATE support_tickets SET {', '.join(set_parts)} WHERE UPPER(ticket_id) = UPPER($1);",
                    ticket_id.strip(),
                )
            else:
                await conn.execute(
                    f"""
                    UPDATE support_tickets
                    SET {', '.join(set_parts)}
                    WHERE id = (
                        SELECT id FROM support_tickets
                        WHERE telegram_id = $1
                        ORDER BY created_at DESC NULLS LAST
                        LIMIT 1
                    );
                    """,
                    telegram_id,
                )
    except Exception as exc:
        logger.error("Failed marking ticket replied (%s, uid=%s): %s", ticket_id, telegram_id, exc)


async def _upsert_admin_draft_in_db(
    token: str,
    ticket_id: Optional[str],
    telegram_id: int,
    admin_chat_id: int,
    user_lang: str,
    english_reply: str,
    localized_reply: str,
    status: str = "pending",
) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_admin_draft_columns(conn)
            values = {
                "token": token,
                "ticket_id": ticket_id,
                "telegram_id": telegram_id,
                "admin_chat_id": admin_chat_id,
                "user_lang": user_lang,
                "english_reply": english_reply,
                "localized_reply": localized_reply,
                "status": status,
            }
            ins_cols: list[str] = []
            placeholders: list[str] = []
            params: list[object] = []
            for k, v in values.items():
                if k in cols:
                    ins_cols.append(k)
                    params.append(v)
                    placeholders.append(f"${len(params)}")
            if "created_at" in cols:
                ins_cols.append("created_at")
                placeholders.append("NOW()")
            if "expires_at" in cols:
                ins_cols.append("expires_at")
                placeholders.append("NOW() + INTERVAL '24 hours'")
            if not ins_cols or "token" not in ins_cols:
                return
            update_parts = [
                f"{c} = EXCLUDED.{c}"
                for c in ins_cols
                if c not in ("token", "created_at")
            ]
            sql = (
                f"INSERT INTO admin_support_drafts ({', '.join(ins_cols)}) "
                f"VALUES ({', '.join(placeholders)}) "
                f"ON CONFLICT (token) DO UPDATE SET {', '.join(update_parts)};"
            )
            await conn.execute(sql, *params)
    except Exception as exc:
        logger.error("Failed persisting admin_support_draft token=%s: %s", token, exc)


async def _load_pending_admin_draft(token: str) -> Optional[dict]:
    cached = PENDING_ADMIN_REPLIES.get(token)
    if cached:
        return cached
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await _reconcile_admin_draft_columns(conn)
            row = await conn.fetchrow(
                """
                SELECT token, ticket_id, telegram_id, admin_chat_id, user_lang,
                       english_reply, localized_reply, status
                FROM admin_support_drafts
                WHERE token = $1
                  AND status = 'pending'
                  AND (expires_at IS NULL OR expires_at > NOW());
                """,
                token,
            )
            if row:
                d = record_to_dict(row)
                PENDING_ADMIN_REPLIES[token] = d
                return d
    except Exception as exc:
        logger.error("Failed loading pending admin_support_draft token=%s: %s", token, exc)
    return None


async def _update_admin_draft_status_in_db(token: str, status: str) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await _reconcile_admin_draft_columns(conn)
            await conn.execute(
                "UPDATE admin_support_drafts SET status = $2 WHERE token = $1;",
                token,
                status,
            )
    except Exception as exc:
        logger.error("Failed updating admin_support_draft status token=%s -> %s: %s", token, status, exc)


async def _record_support_ticket_reply(
    ticket_id: Optional[str],
    telegram_id: int,
    admin_chat_id: Optional[int],
    delivery_mode: str,
    english_reply: str,
    localized_reply: Optional[str],
    target_language: str,
    sent_successfully: bool,
) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_reply_columns(conn)
            values = {
                "ticket_id": ticket_id,
                "telegram_id": telegram_id,
                "admin_chat_id": admin_chat_id,
                "delivery_mode": delivery_mode,
                "english_reply": english_reply,
                "localized_reply": localized_reply,
                "target_language": target_language,
                "sent_successfully": sent_successfully,
            }
            ins_cols: list[str] = []
            placeholders: list[str] = []
            params: list[object] = []
            for k, v in values.items():
                if k in cols:
                    ins_cols.append(k)
                    params.append(v)
                    placeholders.append(f"${len(params)}")
            if "created_at" in cols:
                ins_cols.append("created_at")
                placeholders.append("NOW()")
            if not ins_cols:
                return
            sql = (
                f"INSERT INTO support_ticket_replies ({', '.join(ins_cols)}) "
                f"VALUES ({', '.join(placeholders)});"
            )
            await conn.execute(sql, *params)
    except Exception as exc:
        logger.error(
            "Failed recording support_ticket_replies for ticket=%s uid=%s: %s",
            ticket_id,
            telegram_id,
            exc,
        )


def _build_admin_support_keyboard(ticket_id: str, telegram_id: int) -> InlineKeyboardMarkup:
    clean_tkt = (ticket_id or "NONE").upper()
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    bold_btn("🌐 Translate Original"),
                    callback_data=f"sup_tr:{clean_tkt}:{telegram_id}",
                ),
                InlineKeyboardButton(
                    bold_btn("✍️ Reply to User"),
                    callback_data=f"sup_rp:{clean_tkt}:{telegram_id}",
                ),
            ]
        ]
    )


def _build_user_support_reply_keyboard(lang: str, ticket_id: Optional[str]) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    clean_tkt = (ticket_id or "NONE").upper()
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    bold_btn(c["btn_user_reply"]),
                    callback_data=f"usr_sup_rp:{clean_tkt}",
                ),
                InlineKeyboardButton(
                    bold_btn(c["btn_user_resolved"]),
                    callback_data=f"usr_sup_res:{clean_tkt}",
                ),
            ],
            [
                InlineKeyboardButton(
                    bold_btn(c["back_simple"]),
                    callback_data=f"usr_sup_back:{clean_tkt}",
                ),
            ],
        ]
    )


def _build_user_csat_keyboard(lang: str, ticket_id: Optional[str]) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    clean_tkt = (ticket_id or "NONE").strip().upper() or "NONE"
    emojis = {1: "1 😞", 2: "2 🙁", 3: "3 😐", 4: "4 🙂", 5: "5 🤩"}
    stars_row = [
        InlineKeyboardButton(
            bold_btn(emojis[score]),
            callback_data=f"usr_sup_csat:{clean_tkt}:{score}",
        )
        for score in range(1, 6)
    ]
    return InlineKeyboardMarkup(
        [
            stars_row,
            [
                InlineKeyboardButton(
                    bold_btn(c["back_simple"]),
                    callback_data=f"usr_sup_back:{clean_tkt}",
                ),
            ],
        ]
    )


def _build_user_csat_confirmation_keyboard(lang: str, ticket_id: Optional[str]) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    clean_tkt = (ticket_id or "NONE").strip().upper() or "NONE"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    bold_btn(c.get("btn_edit_csat", "✏️ Edit Ratings")),
                    callback_data=f"usr_sup_res:{clean_tkt}",
                ),
            ],
            [
                InlineKeyboardButton(
                    bold_btn(c.get("close_panel", "❌ Close")),
                    callback_data=f"usr_sup_back:{clean_tkt}",
                ),
            ],
        ]
    )


async def _notify_admin_csat_feedback(
    bot,
    ticket_id: str,
    telegram_id: int,
    username: str,
    lang: str,
    score: int,
    is_edit: bool = False,
) -> None:
    admin_chat_id, admin_cfg_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    if admin_cfg_err or admin_chat_id is None:
        return
    score_emojis = {1: "1 😞", 2: "2 🙁", 3: "3 😐", 4: "4 🙂", 5: "5 🤩"}
    score_label = score_emojis.get(score, f"{score}/5")
    if score <= 2:
        tier_label = "⚠️ Needs Recovery (1–2)"
    elif score == 3:
        tier_label = "ℹ️ Neutral (3)"
    else:
        tier_label = "🌟 Positive (4–5)"
    clean_tkt = (ticket_id or "NONE").strip().upper() or "NONE"
    existing_msg_id = ADMIN_CSAT_CARD_MSG_IDS.get(clean_tkt) if clean_tkt != "NONE" else None
    status_tag = "Updated" if (is_edit or existing_msg_id) else "Submitted"
    lang_name = LANG_NAMES_ENGLISH.get(lang, lang)
    tkt_line = f"• <b>Ticket ID:</b> <code>{clean_tkt}</code>\n" if clean_tkt != "NONE" else ""
    user_display = f"{username} (<code>{telegram_id}</code>)" if username else f"<code>{telegram_id}</code>"
    text = (
        f"📊 <b>CSAT Rating {status_tag}</b>\n\n"
        f"{tkt_line}"
        f"• <b>User:</b> {user_display}\n"
        f"• <b>Language:</b> {lang_name} ({lang})\n"
        f"• <b>Rating:</b> {score_label} ({tier_label})\n"
        f"• <b>Ticket Status:</b> <code>resolved</code>"
    )
    action_row = []
    if score <= 3:
        action_row.append(
            InlineKeyboardButton(
                bold_btn("✍️ Reply to User"),
                callback_data=f"sup_rp:{clean_tkt}:{telegram_id}",
            )
        )
    action_row.append(
        InlineKeyboardButton(
            bold_btn("✖️ Close"),
            callback_data=f"sup_csat_close:{clean_tkt}",
        )
    )
    kb = InlineKeyboardMarkup([action_row])

    if existing_msg_id:
        try:
            await bot.edit_message_text(
                chat_id=admin_chat_id,
                message_id=existing_msg_id,
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=kb,
            )
            return
        except BadRequest as exc:
            if "Message is not modified" in str(exc):
                return
            try:
                await bot.delete_message(chat_id=admin_chat_id, message_id=existing_msg_id)
            except Exception:
                pass
        except Exception as exc:
            logger.warning("In-place CSAT card edit failed for ticket=%s (falling back to send): %s", clean_tkt, exc)

    try:
        sent = await bot.send_message(
            chat_id=admin_chat_id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        if clean_tkt != "NONE" and sent:
            ADMIN_CSAT_CARD_MSG_IDS[clean_tkt] = sent.message_id
    except Exception as exc:
        logger.error("Failed sending admin CSAT notification for ticket=%s: %s", clean_tkt, exc)


async def _reopen_ticket_with_followup_in_db(
    ticket_id: Optional[str],
    telegram_id: int,
    followup_text: str,
) -> Optional[dict]:
    norm_id = (ticket_id or "").strip().upper() if ticket_id and ticket_id.strip().upper() != "NONE" else None
    existing_row = await _lookup_ticket_in_db(norm_id) if norm_id else None
    if not existing_row and not norm_id:
        try:
            pool = await get_db_pool()
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT * FROM support_tickets
                    WHERE telegram_id = $1
                    ORDER BY created_at DESC NULLS LAST
                    LIMIT 1;
                    """,
                    telegram_id,
                )
                if row:
                    existing_row = dict(row)
                    norm_id = (existing_row.get("ticket_id") or "").strip().upper() or None
        except Exception as exc:
            logger.error("Failed resolving latest ticket for user=%s: %s", telegram_id, exc)

    if norm_id and norm_id in SUPPORT_TICKET_STORE:
        SUPPORT_TICKET_STORE[norm_id]["status"] = "open"
        prev_msg = SUPPORT_TICKET_STORE[norm_id].get("message_text") or ""
        SUPPORT_TICKET_STORE[norm_id]["message_text"] = f"{prev_msg}\n\n[User Follow-Up]: {followup_text}".strip()

    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            set_parts: list[str] = []
            if "status" in cols:
                set_parts.append("status = 'open'")
            if "closed_at" in cols:
                set_parts.append("closed_at = NULL")
            if "message_text" in cols:
                set_parts.append("message_text = COALESCE(message_text, '') || $1")
            if set_parts:
                append_block = f"\n\n[User Follow-Up]: {followup_text}"
                if norm_id and "ticket_id" in cols:
                    await conn.execute(
                        f"UPDATE support_tickets SET {', '.join(set_parts)} WHERE UPPER(ticket_id) = UPPER($2);",
                        append_block,
                        norm_id,
                    )
                else:
                    await conn.execute(
                        f"""
                        UPDATE support_tickets
                        SET {', '.join(set_parts)}
                        WHERE id = (
                            SELECT id FROM support_tickets
                            WHERE telegram_id = $2
                            ORDER BY created_at DESC NULLS LAST
                            LIMIT 1
                        );
                        """,
                        append_block,
                        telegram_id,
                    )
    except Exception as exc:
        logger.error("Failed reopening ticket (%s, uid=%s): %s", norm_id, telegram_id, exc)

    merged_ticket = dict(existing_row) if existing_row else {}
    if norm_id:
        merged_ticket.setdefault("ticket_id", norm_id)
    merged_ticket["status"] = "open"
    return merged_ticket or None
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            set_parts: list[str] = []
            if "status" in cols:
                set_parts.append("status = 'open'")
            if "closed_at" in cols:
                set_parts.append("closed_at = NULL")
            if "message_text" in cols:
                set_parts.append("message_text = COALESCE(message_text, '') || $1")
            if set_parts:
                append_block = f"\n\n[User Follow-Up]: {followup_text}"
                if norm_id and "ticket_id" in cols:
                    await conn.execute(
                        f"UPDATE support_tickets SET {', '.join(set_parts)} WHERE UPPER(ticket_id) = UPPER($2);",
                        append_block,
                        norm_id,
                    )
                else:
                    await conn.execute(
                        f"""
                        UPDATE support_tickets
                        SET {', '.join(set_parts)}
                        WHERE id = (
                            SELECT id FROM support_tickets
                            WHERE telegram_id = $2
                            ORDER BY created_at DESC NULLS LAST
                            LIMIT 1
                        );
                        """,
                        append_block,
                        telegram_id,
                    )
    except Exception as exc:
        logger.error("Failed reopening ticket (%s, uid=%s): %s", norm_id, telegram_id, exc)
    return existing_row


async def _resolve_ticket_with_csat_in_db(
    ticket_id: Optional[str],
    telegram_id: int,
    csat_rating: int,
) -> None:
    norm_id = (ticket_id or "").strip().upper() if ticket_id and ticket_id.upper() != "NONE" else None
    if norm_id and norm_id in SUPPORT_TICKET_STORE:
        SUPPORT_TICKET_STORE[norm_id]["status"] = "resolved"
        SUPPORT_TICKET_STORE[norm_id]["csat_rating"] = csat_rating
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            cols = await _reconcile_support_tickets_columns(conn)
            set_parts: list[str] = []
            if "status" in cols:
                set_parts.append("status = 'resolved'")
            if "csat_rating" in cols:
                set_parts.append("csat_rating = $1")
            if "closed_at" in cols:
                set_parts.append("closed_at = NOW()")
            if not set_parts:
                return
            if norm_id and "ticket_id" in cols:
                await conn.execute(
                    f"UPDATE support_tickets SET {', '.join(set_parts)} WHERE UPPER(ticket_id) = UPPER($2);",
                    csat_rating,
                    norm_id,
                )
            else:
                await conn.execute(
                    f"""
                    UPDATE support_tickets
                    SET {', '.join(set_parts)}
                    WHERE id = (
                        SELECT id FROM support_tickets
                        WHERE telegram_id = $2
                        ORDER BY created_at DESC NULLS LAST
                        LIMIT 1
                    );
                    """,
                    csat_rating,
                    telegram_id,
                )
    except Exception as exc:
        logger.error("Failed resolving ticket with CSAT (%s, uid=%s): %s", norm_id, telegram_id, exc)


async def user_support_reply_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ConversationHandler.END
    await query.answer()

    parts = query.data.split(":")
    action = parts[0]
    tkt_id = parts[1].upper() if len(parts) > 1 else "NONE"
    display_tkt = tkt_id if tkt_id != "NONE" else "Support"
    telegram_id = query.from_user.id

    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    if action == "usr_sup_back":
        context.user_data.pop("followup_ticket_id", None)
        context.user_data.pop("awaiting_followup", None)
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        return ConversationHandler.END

    if action == "usr_sup_res":
        context.user_data.pop("followup_ticket_id", None)
        context.user_data.pop("awaiting_followup", None)
        csat_text = f"{hdr}{c['csat_prompt'].format(ticket_id=display_tkt)}"
        csat_kb = _build_user_csat_keyboard(lang, tkt_id)
        await safe_edit_or_reply(update, context, csat_text, reply_markup=csat_kb, preserve_source_message=False)
        return ConversationHandler.END

    if action == "usr_sup_csat" and len(parts) >= 3:
        try:
            score = max(1, min(5, int(parts[2])))
        except ValueError:
            score = 5
        existing_ticket = await _lookup_ticket_in_db(tkt_id) if tkt_id != "NONE" else None
        is_edit = bool(existing_ticket and existing_ticket.get("csat_rating") is not None)
        await _resolve_ticket_with_csat_in_db(tkt_id, telegram_id, score)
        if score <= 2:
            thanks_body = c.get("csat_thanks_low", c.get("csat_thanks")).format(rating=score, ticket_id=display_tkt)
        elif score == 3:
            thanks_body = c.get("csat_thanks_mid", c.get("csat_thanks")).format(rating=score, ticket_id=display_tkt)
        else:
            thanks_body = c.get("csat_thanks_high", c.get("csat_thanks")).format(rating=score, ticket_id=display_tkt)
        thanks_text = f"{hdr}{thanks_body}"
        confirm_kb = _build_user_csat_confirmation_keyboard(lang, tkt_id)
        await safe_edit_or_reply(update, context, thanks_text, reply_markup=confirm_kb, preserve_source_message=False)
        user_name = query.from_user.username or query.from_user.first_name or ""
        await _notify_admin_csat_feedback(context.bot, tkt_id, telegram_id, user_name, lang, score, is_edit=is_edit)
        return ConversationHandler.END

    if action == "usr_sup_rp":
        context.user_data.pop("editing_field", None)
        context.user_data.pop("awaiting_feedback", None)
        context.user_data["followup_ticket_id"] = None if tkt_id == "NONE" else tkt_id
        context.user_data["awaiting_followup"] = True
        prompt_text = f"{hdr}{c['followup_prompt'].format(ticket_id=display_tkt)}"
        prompt_kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data=f"usr_sup_back:{tkt_id}")]]
        )
        if query.message:
            sent = await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=prompt_text,
                parse_mode=ParseMode.HTML,
                reply_markup=prompt_kb,
            )
            track_onboarding_msg(context, sent.message_id)
        else:
            await safe_edit_or_reply(update, context, prompt_text, reply_markup=prompt_kb, preserve_source_message=True)
        return FOLLOWUP_TEXT


async def save_user_followup_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("awaiting_followup", None)
    tkt_id: Optional[str] = context.user_data.pop("followup_ticket_id", None)
    followup_body = (update.message.text or "").strip()
    user = update.effective_user
    telegram_id = user.id
    username = user.username or user.first_name or ""

    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    display_tkt = (tkt_id or "Support").upper()

    if not followup_body:
        context.user_data["awaiting_followup"] = True
        context.user_data["followup_ticket_id"] = tkt_id
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data=f"usr_sup_back:{tkt_id or 'NONE'}")]]
        )
        await update.message.reply_text(
            f"{hdr}{c['followup_prompt'].format(ticket_id=display_tkt)}",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return FOLLOWUP_TEXT


    english_translation = await translate_text_resilient(
        followup_body, "auto", "en", allow_phonetic_fallback=False
    )
    if not _is_meaningful_translation(followup_body, english_translation, "en"):
        english_translation = followup_body

    prior_ticket = await _reopen_ticket_with_followup_in_db(tkt_id, telegram_id, followup_body)
    effective_tkt_id: Optional[str] = (
        ((prior_ticket or {}).get("ticket_id") or tkt_id or "").strip().upper() or None
    )
    if effective_tkt_id == "NONE":
        effective_tkt_id = None

    display_tkt = effective_tkt_id or "Support"
    prior_orig = (
        ((prior_ticket or {}).get("original_message") or (prior_ticket or {}).get("message_text") or "").strip()
    )
    prior_context_block = ""
    if prior_orig:
        snippet = prior_orig[:260] + ("…" if len(prior_orig) > 260 else "")
        prior_context_block = f"\n\n<b>Prior Ticket Context:</b>\n<i>{snippet}</i>"

    admin_chat_id, admin_cfg_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    forward_failed_reason: Optional[str] = None
    if admin_cfg_err or admin_chat_id is None:
        forward_failed_reason = admin_cfg_err or "ADMIN_SUPPORT_CHAT_ID is missing or unset"
        logger.error(
            "ADMIN_SUPPORT_CHAT_ID follow-up forward skipped for ticket=%s uid=%s: %s",
            effective_tkt_id or "NONE",
            telegram_id,
            forward_failed_reason,
        )
    else:
        try:
            lang_eng_name = LANG_NAMES_ENGLISH.get(lang, lang)
            translation_section = (
                f"\n🌐 <b>English Translation:</b>\n{english_translation}"
                if _is_meaningful_translation(followup_body, english_translation, "en")
                else ""
            )
            tkt_line = f"• <b>Ticket ID:</b> <code>{effective_tkt_id}</code> (Reopened)\n" if effective_tkt_id else ""
            reply_cmd_hint = (
                f"/reply {effective_tkt_id} &lt;message&gt;"
                if effective_tkt_id
                else f"/reply {telegram_id} &lt;message&gt;"
            )
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=(
                    f"🔁 <b>AURA Support Follow-Up</b>\n\n"
                    f"{tkt_line}"
                    f"• <b>User ID:</b> <code>{telegram_id}</code> ({username})\n"
                    f"• <b>Lang:</b> {lang_eng_name} ({lang})\n\n"
                    f"<b>Follow-Up Message:</b>\n{followup_body}"
                    f"{translation_section}"
                    f"{prior_context_block}\n\n"
                    f"<i>Use buttons below, reply to this message, or use {reply_cmd_hint}</i>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=_build_admin_support_keyboard(effective_tkt_id or "NONE", telegram_id),
            )
            logger.info(
                "Admin support follow-up forwarded to chat_id=%s for ticket=%s uid=%s",
                admin_chat_id,
                effective_tkt_id or "NONE",
                telegram_id,
            )
        except Exception as exc:
            forward_failed_reason = str(exc)
            logger.error(
                "Failed forwarding user follow-up to admin chat=%s for ticket=%s uid=%s: %s",
                admin_chat_id,
                effective_tkt_id or "NONE",
                telegram_id,
                exc,
            )

    context.user_data.pop("followup_ticket_id", None)
    context.user_data.pop("awaiting_followup", None)
    done_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data=f"usr_sup_back:{effective_tkt_id or 'NONE'}")]]
    )
    status_note = (
        f"\n\n<i>⚠️ Admin delivery notice: {forward_failed_reason}</i>"
        if forward_failed_reason
        else ""
    )
    await update.message.reply_text(
        f"{hdr}{c['followup_sent'].format(ticket_id=display_tkt)}{status_note}",
        parse_mode=ParseMode.HTML,
        reply_markup=done_kb,
    )
    return ConversationHandler.END


async def admin_support_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()

    admin_chat_id, admin_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    actual_chat_id = query.message.chat_id if query.message else (update.effective_chat.id if update.effective_chat else None)
    if admin_chat_id is None or actual_chat_id != admin_chat_id:
        logger.warning("Unauthorized admin support callback in chat=%s (expected=%s): %s", actual_chat_id, admin_chat_id, admin_err)
        return

    parts = query.data.split(":")
    action = parts[0]

    if action in ("sup_tr", "sup_tr_retry") and len(parts) == 3:
        _, tkt_id, uid_str = parts
        try:
            target_uid = int(uid_str)
        except ValueError:
            target_uid = 0

        tkt_row = await _lookup_ticket_in_db(tkt_id) if tkt_id != "NONE" else None
        src_text = (
            (tkt_row or {}).get("original_message")
            or (tkt_row or {}).get("message_text")
            or ""
        )
        if not src_text and query.message:
            raw_msg = query.message.text or query.message.caption or ""
            m = re.search(r"Original Message:\s*\n(.+?)(?:\n\n|\n<i>|$ dredging)", raw_msg, re.DOTALL)
            if not m:
                m = re.search(r"Original:\s*\n(.+?)(?:\n\n|\n<b>|$ dredging)", raw_msg, re.DOTALL)
            if m:
                src_text = m.group(1).strip()

        user_lang, _ = await _get_user_lang_and_row(target_uid, (tkt_row or {}).get("preferred_language") or "en")
        src_hint = user_lang if (_has_non_latin_script(src_text) and user_lang != "en") else "auto"
        translated = await translate_text_resilient(src_text, src_hint, "en", allow_phonetic_fallback=False)

        if not _is_meaningful_translation(src_text, translated, "en") and len(src_text.split()) <= 3:
            framed = await translate_text_resilient(f"Message: {src_text}", src_hint, "en", allow_phonetic_fallback=False)
            stripped = re.sub(r"^message:\s*", "", (framed or ""), flags=re.IGNORECASE).strip()
            if _is_meaningful_translation(src_text, stripped, "en"):
                translated = stripped

        is_translated = _is_meaningful_translation(src_text, translated, "en")
        needs_translation = _has_non_latin_script(src_text) or (user_lang != "en" and not src_text.isascii())

        if is_translated:
            status_body = translated
            kb_rows = [[InlineKeyboardButton(bold_btn("⬅️ Back"), callback_data="sup_tr_close")]]
        elif needs_translation:
            status_body = "⚠️ <i>Translation temporarily unavailable — tap Retry.</i>"
            kb_rows = [
                [
                    InlineKeyboardButton(bold_btn("🔄 Retry"), callback_data=f"sup_tr_retry:{tkt_id}:{target_uid}"),
                    InlineKeyboardButton(bold_btn("⬅️ Back"), callback_data="sup_tr_close"),
                ]
            ]
        else:
            status_body = f"<i>(Already in English):</i> {src_text}"
            kb_rows = [[InlineKeyboardButton(bold_btn("⬅️ Back"), callback_data="sup_tr_close")]]

        card_text = (
            f"🌐 <b>Translation — {tkt_id}</b> (User <code>{target_uid}</code>, lang={user_lang})\n\n"
            f"<b>Original:</b>\n{src_text}\n\n"
            f"<b>English Translation:</b>\n{status_body}"
        )
        dismiss_kb = InlineKeyboardMarkup(kb_rows)

        if action == "sup_tr_retry" and query.message:
            try:
                await query.message.edit_text(
                    text=card_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=dismiss_kb,
                )
                return
            except BadRequest as exc:
                if "Message is not modified" in str(exc):
                    return

        await context.bot.send_message(
            chat_id=admin_chat_id,
            text=card_text,
            parse_mode=ParseMode.HTML,
            reply_markup=dismiss_kb,
        )
        return

    if action == "sup_tr_close":
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        return

    if action == "sup_csat_close":
        if len(parts) > 1 and parts[1].upper() != "NONE":
            ADMIN_CSAT_CARD_MSG_IDS.pop(parts[1].strip().upper(), None)
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        return

    if action == "sup_rp" and len(parts) == 3:
        _, tkt_id, uid_str = parts
        try:
            target_uid = int(uid_str)
        except ValueError:
            target_uid = 0

        if not target_uid:
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text="⚠️ Invalid user ID on support ticket.",
            )
            return

        resolved_tkt = None if tkt_id == "NONE" else tkt_id
        tkt_row = await _lookup_ticket_in_db(resolved_tkt) if resolved_tkt else None
        user_lang, _ = await _get_user_lang_and_row(
            target_uid,
            (tkt_row or {}).get("preferred_language") or "en",
        )

        ADMIN_AWAITING_REPLY_CONTEXT[admin_chat_id] = {
            "ticket_id": resolved_tkt,
            "telegram_id": target_uid,
            "user_lang": user_lang,
        }
        cancel_kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(bold_btn("⬅️ Back"), callback_data="sup_rp_cancel")]]
        )        
        tkt_label = f" for <code>{resolved_tkt}</code>" if resolved_tkt else ""
        await context.bot.send_message(
            chat_id=admin_chat_id,
            text=(
                f"✍️ Please type your English reply{tkt_label} "
                f"(User <code>{target_uid}</code>, lang={user_lang}):"
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=cancel_kb,            
        )
        return
    if action == "sup_rp_cancel":
        ADMIN_AWAITING_REPLY_CONTEXT.pop(admin_chat_id, None)
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        return     
        
    if action == "sup_prev_cancel" and len(parts) == 3:
        _, _, token = parts
        PENDING_ADMIN_REPLIES.pop(token, None)
        await _update_admin_draft_status_in_db(token, "cancelled")
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        return
        
    if action in ("sup_ok", "sup_ed", "sup_en") and len(parts) == 3:
        _, uid_str, token = parts
        draft = await _load_pending_admin_draft(token)
        if not draft:
            await context.bot.send_message(chat_id=admin_chat_id, text="⚠️ Reply preview expired or already handled.")
            return

        target_uid = int(draft.get("telegram_id") or uid_str)
        tkt_id = draft.get("ticket_id")
        user_lang = draft.get("user_lang") or "en"
        eng_text = draft.get("english_reply") or ""
        loc_text = draft.get("localized_reply") or eng_text

        if action == "sup_ed":
            PENDING_ADMIN_REPLIES.pop(token, None)
            await _update_admin_draft_status_in_db(token, "editing")
            ADMIN_AWAITING_REPLY_CONTEXT[admin_chat_id] = {
                "ticket_id": tkt_id,
                "telegram_id": target_uid,
                "user_lang": user_lang,
            }
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=f"✏️ Please type your updated English reply for User <code>{target_uid}</code>:",
                parse_mode=ParseMode.HTML,
            )
            return

        PENDING_ADMIN_REPLIES.pop(token, None)
        if action == "sup_en":
            final_body = eng_text
            delivery_mode = "english_only"
            logged_localized: Optional[str] = None
        else:
            if user_lang != "en" and _is_meaningful_translation(eng_text, loc_text, user_lang):
                final_body = f"{loc_text}\n\n<b>English:</b>\n{eng_text}"
                delivery_mode = "bilingual"
                logged_localized = loc_text
            else:
                final_body = eng_text
                delivery_mode = "english_only"
                logged_localized = None

        footer = f"\n\n<i>Ticket: <code>{tkt_id}</code></i>" if tkt_id else ""
        user_reply_kb = _build_user_support_reply_keyboard(user_lang, tkt_id)
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=f"💬 <b>AURA Support Reply:</b>\n\n{final_body}{footer}",
                parse_mode=ParseMode.HTML,
                reply_markup=user_reply_kb,
            )
            await _update_admin_draft_status_in_db(token, "sent")
            await _record_support_ticket_reply(
                ticket_id=tkt_id,
                telegram_id=target_uid,
                admin_chat_id=admin_chat_id,
                delivery_mode=delivery_mode,
                english_reply=eng_text,
                localized_reply=logged_localized,
                target_language=user_lang,
                sent_successfully=True,
            )
            await _mark_ticket_replied_in_db(tkt_id, target_uid)
            mode_label = "English Only" if delivery_mode == "english_only" else f"Bilingual ({user_lang})"
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=f"✅ Sent [{mode_label}] to User <code>{target_uid}</code>" + (f" (<code>{tkt_id}</code>)" if tkt_id else ""),
                parse_mode=ParseMode.HTML,
            )
        except Exception as exc:
            await _record_support_ticket_reply(
                ticket_id=tkt_id,
                telegram_id=target_uid,
                admin_chat_id=admin_chat_id,
                delivery_mode=delivery_mode,
                english_reply=eng_text,
                localized_reply=logged_localized,
                target_language=user_lang,
                sent_successfully=False,
            )
            logger.error("Failed sending confirmed admin reply to uid=%s: %s", target_uid, exc)
            await context.bot.send_message(chat_id=admin_chat_id, text=f"⚠️ Failed to send reply to {target_uid}: {exc}")


async def _stage_guided_reply_preview(
    bot,
    admin_chat_id: int,
    target_uid: int,
    english_reply: str,
    preferred_lang: Optional[str] = None,
    ticket_id: Optional[str] = None,
) -> None:
    db_lang, _ = await _get_user_lang_and_row(target_uid, preferred_lang or "en")
    user_lang = (preferred_lang or db_lang or "en").split("-")[0].lower()
    if user_lang not in LANGUAGES:
        user_lang = "en"

    if user_lang != "en":
        localized_reply = await translate_text_resilient(english_reply, "en", user_lang, allow_phonetic_fallback=False)
        if not _is_meaningful_translation(english_reply, localized_reply, user_lang) and len(english_reply.split()) <= 3:
            framed = await translate_text_resilient(f"Reply: {english_reply}", "en", user_lang, allow_phonetic_fallback=False)
            cleaned = re.sub(r"^reply:\s*", "", (framed or ""), flags=re.IGNORECASE).strip()
            if _is_meaningful_translation(english_reply, cleaned, user_lang):
                localized_reply = cleaned
        if not _is_meaningful_translation(english_reply, localized_reply, user_lang):
            localized_reply = english_reply
    else:
        localized_reply = english_reply

    token = f"{target_uid}_{random.randint(1000, 9999)}"
    draft_payload = {
        "token": token,
        "ticket_id": ticket_id,
        "telegram_id": target_uid,
        "admin_chat_id": admin_chat_id,
        "user_lang": user_lang,
        "english_reply": english_reply,
        "localized_reply": localized_reply,
        "status": "pending",
    }
    PENDING_ADMIN_REPLIES[token] = draft_payload
    await _upsert_admin_draft_in_db(
        token=token,
        ticket_id=ticket_id,
        telegram_id=target_uid,
        admin_chat_id=admin_chat_id,
        user_lang=user_lang,
        english_reply=english_reply,
        localized_reply=localized_reply,
        status="pending",
    )

    lang_label = LANG_NAMES_ENGLISH.get(user_lang, user_lang)
    tkt_line = f"• <b>Ticket ID:</b> <code>{ticket_id}</code>\n" if ticket_id else ""
    has_distinct_translation = (
        user_lang != "en"
        and _is_meaningful_translation(english_reply, localized_reply, user_lang)
    )
    translated_section = (
        f"\n\n<b>Translated {lang_label}:</b>\n{localized_reply}"
        if has_distinct_translation
        else "\n\n<i>(Will be sent in English)</i>"
    )
    preview_text = (
        f"📋 <b>Reply Preview</b>\n\n"
        f"{tkt_line}"
        f"• <b>User ID:</b> <code>{target_uid}</code> ({lang_label})\n\n"
        f"<b>Original English:</b>\n{english_reply}"
        f"{translated_section}"
    )

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn("✅ Confirm & Send"), callback_data=f"sup_ok:{target_uid}:{token}")],
            [
                InlineKeyboardButton(bold_btn("✏️ Edit Reply"), callback_data=f"sup_ed:{target_uid}:{token}"),
                InlineKeyboardButton(bold_btn("🌐 Send English Only"), callback_data=f"sup_en:{target_uid}:{token}"),
            ],
            [
                InlineKeyboardButton(bold_btn("⬅️ Back"), callback_data=f"sup_prev_cancel:{target_uid}:{token}"),
            ],            
        ]
    )
    await bot.send_message(
        chat_id=admin_chat_id,
        text=preview_text,
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )


async def _deliver_bilingual_support_reply(
    bot,
    target_uid: int,
    english_reply: str,
    preferred_lang: Optional[str] = None,
    ticket_id: Optional[str] = None,
    admin_chat_id: Optional[int] = None,
) -> tuple[bool, str, str]:
    db_lang, _ = await _get_user_lang_and_row(target_uid, preferred_lang or "en")
    user_lang = (preferred_lang or db_lang or "en").split("-")[0].lower()
    if user_lang not in LANGUAGES:
        user_lang = "en"

    localized_for_log: Optional[str] = None
    delivery_mode = "english_only"
    if user_lang != "en":
        localized_reply = await translate_text_resilient(english_reply, "en", user_lang, allow_phonetic_fallback=False)
        if not _is_meaningful_translation(english_reply, localized_reply, user_lang) and len(english_reply.split()) <= 3:
            framed = await translate_text_resilient(f"Reply: {english_reply}", "en", user_lang, allow_phonetic_fallback=False)
            cleaned = re.sub(r"^reply:\s*", "", (framed or ""), flags=re.IGNORECASE).strip()
            if _is_meaningful_translation(english_reply, cleaned, user_lang):
                localized_reply = cleaned
        if _is_meaningful_translation(english_reply, localized_reply, user_lang):
            body = f"{localized_reply}\n\n<b>English:</b>\n{english_reply}"
            localized_for_log = localized_reply
            delivery_mode = "bilingual"
        else:
            body = english_reply
    else:
        body = english_reply


    footer = f"\n\n<i>Ticket: <code>{ticket_id}</code></i>" if ticket_id else ""
    user_reply_kb = _build_user_support_reply_keyboard(user_lang, ticket_id)
    try:
        await bot.send_message(
            chat_id=target_uid,
            text=f"💬 <b>AURA Support Reply:</b>\n\n{body}{footer}",
            parse_mode=ParseMode.HTML,
            reply_markup=user_reply_kb,
        )
        await _record_support_ticket_reply(
            ticket_id=ticket_id,
            telegram_id=target_uid,
            admin_chat_id=admin_chat_id,
            delivery_mode=delivery_mode,
            english_reply=english_reply,
            localized_reply=localized_for_log,
            target_language=user_lang,
            sent_successfully=True,
        )
        return True, user_lang, ""
    except Exception as exc:
        await _record_support_ticket_reply(
            ticket_id=ticket_id,
            telegram_id=target_uid,
            admin_chat_id=admin_chat_id,
            delivery_mode=delivery_mode,
            english_reply=english_reply,
            localized_reply=localized_for_log,
            target_language=user_lang,
            sent_successfully=False,
        )
        return False, user_lang, str(exc)


async def admin_reply_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    admin_chat_id, admin_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    actual_chat_id = update.effective_chat.id if update.effective_chat else None
    if admin_chat_id is None:
        logger.warning("ADMIN_SUPPORT_CHAT_ID misconfigured (%s) when /reply called in chat=%s", admin_err, actual_chat_id)
        if update.message:
            await update.message.reply_text(f"⚠️ Support chat misconfigured: {admin_err}")
        return
    if actual_chat_id != admin_chat_id:
        logger.warning(
            "ADMIN_SUPPORT_CHAT_ID mismatch: configured=%s actual=%s",
            admin_chat_id,
            actual_chat_id,
        )
        if update.message:
            await update.message.reply_text(
                f"⚠️ Unauthorized support chat ({actual_chat_id}). Expected {admin_chat_id}."
            )
        return

    if not context.args or len(context.args) < 2:
        await update.message.reply_text("Usage: /reply <TKT-YYYYMMDD-XXXX or telegram_id> <message>")
        return

    first_arg = context.args[0].strip()
    english_reply = " ".join(context.args[1:]).strip()
    if not english_reply:
        await update.message.reply_text("⚠️ Reply message cannot be empty.")
        return

    resolved_ticket_id: Optional[str] = None
    resolved_lang: Optional[str] = None
    target_uid: Optional[int] = None

    if TICKET_ID_PATTERN.match(first_arg):
        resolved_ticket_id = first_arg.upper()
        tkt_row = await _lookup_ticket_in_db(resolved_ticket_id)
        if not tkt_row:
            await update.message.reply_text(f"⚠️ Ticket <code>{resolved_ticket_id}</code> not found in database.", parse_mode=ParseMode.HTML)
            return
        target_uid = int(tkt_row["telegram_id"])
        resolved_lang = tkt_row.get("preferred_language") or "en"
    else:
        try:
            target_uid = int(first_arg)
        except ValueError:
            await update.message.reply_text("⚠️ Invalid ticket ID or telegram_id.")
            return

    ok, user_lang, err = await _deliver_bilingual_support_reply(
        context.bot,
        target_uid,
        english_reply,
        preferred_lang=resolved_lang,
        ticket_id=resolved_ticket_id,
        admin_chat_id=actual_chat_id,
    )
    if ok:
        await _mark_ticket_replied_in_db(resolved_ticket_id, target_uid)
        label = resolved_ticket_id or str(target_uid)
        await update.message.reply_text(f"✅ Sent to {label} ({user_lang}).")
    else:
        await update.message.reply_text(f"⚠️ Failed to send to {resolved_ticket_id or target_uid}: {err}")


async def admin_reply_to_forwarded_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    admin_chat_id, _ = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    actual_chat_id = update.effective_chat.id if update.effective_chat else None
    if admin_chat_id is None or not update.message:
        return
    if actual_chat_id != admin_chat_id:
        logger.warning(
            "ADMIN_SUPPORT_CHAT_ID mismatch on forwarded reply: configured=%s actual=%s",
            admin_chat_id,
            actual_chat_id,
        )
        return

    english_reply = (update.message.text or "").strip()
    if not english_reply:
        await update.message.reply_text("⚠️ Please type a non-empty text reply.")
        return

    extracted_tkt: Optional[str] = None
    target_uid: Optional[int] = None
    resolved_lang: Optional[str] = None

    if update.message.reply_to_message:
        extracted_tkt, target_uid = _extract_ticket_and_uid_from_admin_reply(update)
        if extracted_tkt:
            tkt_row = await _lookup_ticket_in_db(extracted_tkt)
            if tkt_row:
                target_uid = int(tkt_row["telegram_id"])
                resolved_lang = tkt_row.get("preferred_language") or "en"
    elif actual_chat_id in ADMIN_AWAITING_REPLY_CONTEXT:
        pending_ctx = ADMIN_AWAITING_REPLY_CONTEXT.pop(actual_chat_id)
        extracted_tkt = pending_ctx.get("ticket_id")
        target_uid = pending_ctx.get("telegram_id")
        resolved_lang = pending_ctx.get("user_lang")

    if not target_uid:
        return

    await _stage_guided_reply_preview(
        bot=context.bot,
        admin_chat_id=actual_chat_id,
        target_uid=int(target_uid),
        english_reply=english_reply,
        preferred_lang=resolved_lang,
        ticket_id=extracted_tkt,
    )


# ---------------------------------------------------------------------------
# Dynamic Schema Introspection & Subscriber Persistence
# ---------------------------------------------------------------------------
async def _execute_dynamic_subscriber_upsert(
    conn: asyncpg.Connection,
    cols: set[str],
    telegram_id: int,
    first_name: str,
    username: str,
    lang: str,
    dob: str,
    locality: str,
    city_part: str,
    rasi: str,
    show_gold_silver: bool = True,
    show_weather: bool = True,
) -> None:
    candidate_values = {
        "telegram_id": telegram_id,
        "first_name": first_name,
        "username": username,
        "preferred_language": lang,
        "dob": dob,
        "locality": locality,
        "city": city_part,
        "rasi": rasi,
        "show_gold_silver": show_gold_silver,
        "show_weather": show_weather,
        "frequency": 1,
        "is_active": True,
    }

    insert_cols: list[str] = []
    placeholders: list[str] = []
    params: list[object] = []

    for col_name, val in candidate_values.items():
        if col_name == "telegram_id" or col_name in cols:
            insert_cols.append(col_name)
            params.append(val)
            placeholders.append(f"${len(params)}")

    if "consent_given_at" in cols:
        insert_cols.append("consent_given_at")
        placeholders.append("NOW()")
    if "created_at" in cols:
        insert_cols.append("created_at")
        placeholders.append("NOW()")
    if "updated_at" in cols:
        insert_cols.append("updated_at")
        placeholders.append("NOW()")

    update_assignments: list[str] = []
    for col_name in insert_cols:
        if col_name in ("telegram_id", "consent_given_at", "created_at"):
            continue
        if col_name == "updated_at":
            update_assignments.append("updated_at = NOW()")
        else:
            update_assignments.append(f"{col_name} = EXCLUDED.{col_name}")

    insert_sql = f"INSERT INTO subscribers ({', '.join(insert_cols)}) VALUES ({', '.join(placeholders)})"
    if update_assignments:
        sql = f"{insert_sql} ON CONFLICT (telegram_id) DO UPDATE SET {', '.join(update_assignments)};"
    else:
        sql = f"{insert_sql} ON CONFLICT (telegram_id) DO NOTHING;"

    await conn.execute(sql, *params)


async def upsert_subscriber_profile(
    telegram_id: int,
    first_name: str,
    username: str,
    lang: str,
    dob: str,
    locality: str,
    rasi: str,
    show_gold_silver: bool = True,
    show_weather: bool = True,
) -> None:
    city_part = locality.split(",")[-1].strip() if "," in locality else locality.strip()
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        cols = await _reconcile_subscribers_columns(conn, force_refresh=False)
        try:
            await _execute_dynamic_subscriber_upsert(
                conn,
                cols,
                telegram_id,
                first_name,
                username,
                lang,
                dob,
                locality,
                city_part,
                rasi,
                show_gold_silver=show_gold_silver,
                show_weather=show_weather,
            )
        except asyncpg.exceptions.UndefinedColumnError as col_err:
            logger.warning("UndefinedColumnError on upsert (%s); refreshing column map and retrying.", col_err)
            refreshed_cols = await _reconcile_subscribers_columns(conn, force_refresh=True)
            await _execute_dynamic_subscriber_upsert(
                conn,
                refreshed_cols,
                telegram_id,
                first_name,
                username,
                lang,
                dob,
                locality,
                city_part,
                rasi,
                show_gold_silver=show_gold_silver,
                show_weather=show_weather,
            )


async def update_single_field(telegram_id: int, field: str, value: object) -> None:
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        cols = await _reconcile_subscribers_columns(conn, force_refresh=False)

        updates: dict[str, object] = {}
        if field == "locality":
            str_val = str(value)
            city_part = str_val.split(",")[-1].strip() if "," in str_val else str_val.strip()
            if "locality" in cols:
                updates["locality"] = str_val
            if "city" in cols:
                updates["city"] = city_part
        elif field in cols:
            updates[field] = value

        if not updates:
            logger.warning("No matching column found for field=%s in subscribers (cols=%s)", field, sorted(cols))
            return

        set_clauses: list[str] = []
        params: list[object] = []
        for col_name, val in updates.items():
            params.append(val)
            set_clauses.append(f"{col_name} = ${len(params)}")
        if "updated_at" in cols:
            set_clauses.append("updated_at = NOW()")

        params.append(telegram_id)
        sql = f"UPDATE subscribers SET {', '.join(set_clauses)} WHERE telegram_id = ${len(params)};"

        try:
            await conn.execute(sql, *params)
        except asyncpg.exceptions.UndefinedColumnError as col_err:
            logger.warning("UndefinedColumnError on update_single_field (%s); refreshing columns.", col_err)
            refreshed = await _reconcile_subscribers_columns(conn, force_refresh=True)
            filtered_clauses = []
            filtered_params = []
            for col_name, val in updates.items():
                if col_name in refreshed:
                    filtered_params.append(val)
                    filtered_clauses.append(f"{col_name} = ${len(filtered_params)}")
            if "updated_at" in refreshed:
                filtered_clauses.append("updated_at = NOW()")
            if filtered_clauses:
                filtered_params.append(telegram_id)
                retry_sql = f"UPDATE subscribers SET {', '.join(filtered_clauses)} WHERE telegram_id = ${len(filtered_params)};"
                await conn.execute(retry_sql, *filtered_params)


def parse_payload_dict(raw_payload) -> dict:
    if isinstance(raw_payload, dict):
        return raw_payload
    if isinstance(raw_payload, str):
        try:
            parsed = json.loads(raw_payload)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------------------
# Diagnostic Update Trace (Proves Incoming Callback Delivery in Logs)
# ---------------------------------------------------------------------------
async def log_incoming_update_trace(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id if update.effective_user else None
    if update.callback_query:
        logger.info(
            "RAW_UPDATE_TRACE type=callback_query uid=%s data=%r msg_id=%s",
            uid,
            update.callback_query.data,
            update.callback_query.message.message_id if update.callback_query.message else None,
        )
    elif update.message:
        logger.info(
            "RAW_UPDATE_TRACE type=message uid=%s text=%r",
            uid,
            (update.message.text or "")[:60],
        )


# ---------------------------------------------------------------------------
# Message Tracking, Card History Cleanup, In-Place Card Updates & Panel Helpers
# ---------------------------------------------------------------------------
def track_onboarding_msg(context: ContextTypes.DEFAULT_TYPE, msg_id: Optional[int]) -> None:
    if not msg_id:
        return
    ids = context.user_data.setdefault("onboarding_msg_ids", [])
    if msg_id not in ids:
        ids.append(msg_id)


def track_ephemeral_edit_msg(context: ContextTypes.DEFAULT_TYPE, msg_id: Optional[int]) -> None:
    """Tracks transient edit prompts/confirmations so cleanup removes them cleanly."""
    if not msg_id:
        return
    ids = context.user_data.setdefault("ephemeral_edit_msg_ids", [])
    if msg_id not in ids:
        ids.append(msg_id)


async def cleanup_ephemeral_edit_messages(
    bot,
    chat_id: int,
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
    extra_msg_ids: Optional[list[Optional[int]]] = None,
) -> None:
    """Deletes transient ✅ Updated / edit prompt messages so they don't leave trails."""
    ids: list[int] = []
    if context is not None:
        for mid in context.user_data.get("ephemeral_edit_msg_ids", []):
            if mid and mid not in ids:
                ids.append(mid)
    if extra_msg_ids:
        for mid in extra_msg_ids:
            if mid and mid not in ids:
                ids.append(mid)

    for mid in ids:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass

    if context is not None:
        context.user_data.pop("ephemeral_edit_msg_ids", None)


def _record_card_message_id(
    chat_id: int,
    msg_id: Optional[int],
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
    is_caption: bool = False,
) -> None:
    if not msg_id:
        return
    hist = CHAT_CARD_HISTORY.setdefault(chat_id, [])
    if msg_id not in hist:
        hist.append(msg_id)
    CHAT_CARD_META.setdefault(chat_id, {})[msg_id] = {"is_caption": is_caption}
    if context is not None:
        ud_hist = context.user_data.setdefault("card_msg_ids", [])
        if msg_id not in ud_hist:
            ud_hist.append(msg_id)
        context.user_data.setdefault("card_msg_meta", {})[msg_id] = {"is_caption": is_caption}


async def clear_previous_cards(
    bot,
    chat_id: int,
    keep_msg_id: Optional[int] = None,
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
) -> None:
    """Deletes previously delivered daily card messages so only the newest card stays visible."""
    candidate_ids: list[int] = list(CHAT_CARD_HISTORY.get(chat_id, []))
    if context is not None:
        for mid in context.user_data.get("card_msg_ids", []):
            if mid not in candidate_ids:
                candidate_ids.append(mid)

    remaining: list[int] = []
    chat_meta = CHAT_CARD_META.get(chat_id, {})
    for mid in candidate_ids:
        if keep_msg_id is not None and mid == keep_msg_id:
            remaining.append(mid)
            continue
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass
        chat_meta.pop(mid, None)
        if context is not None:
            context.user_data.get("card_msg_meta", {}).pop(mid, None)

    CHAT_CARD_HISTORY[chat_id] = remaining
    if context is not None:
        context.user_data["card_msg_ids"] = list(remaining)


async def cleanup_previous_messages(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    keep_msg_id: Optional[int] = None,
) -> None:
    ids = context.user_data.get("onboarding_msg_ids", [])
    remaining = []
    for mid in ids:
        if keep_msg_id and mid == keep_msg_id:
            remaining.append(mid)
            continue
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass
    context.user_data["onboarding_msg_ids"] = remaining


async def safe_edit_or_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    preserve_source_message: bool = False,
    track_as_ephemeral_edit: bool = False,
) -> Optional[int]:
    """Edits a text message in-place when possible; if the source is a photo/card and
    preserve_source_message=True, sends a new panel message without deleting the card."""
    query = update.callback_query
    if query and query.message:
        msg = query.message
        has_media = (
            bool(getattr(msg, "photo", None))
            or bool(getattr(msg, "video", None))
            or bool(getattr(msg, "animation", None))
        )
        try:
            if has_media:
                if not preserve_source_message:
                    try:
                        await msg.delete()
                    except Exception:
                        pass
                sent = await context.bot.send_message(
                    chat_id=msg.chat_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                track_onboarding_msg(context, sent.message_id)
                if track_as_ephemeral_edit:
                    track_ephemeral_edit_msg(context, sent.message_id)
                return sent.message_id
            else:
                await query.edit_message_text(
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                if track_as_ephemeral_edit:
                    track_ephemeral_edit_msg(context, msg.message_id)
                return msg.message_id
        except BadRequest as exc:
            if "Message is not modified" in str(exc):
                if track_as_ephemeral_edit:
                    track_ephemeral_edit_msg(context, msg.message_id)
                return msg.message_id
            logger.debug("safe_edit_or_reply fallback to send_message: %s", exc)

    if update.effective_chat:
        sent = await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )
        track_onboarding_msg(context, sent.message_id)
        if track_as_ephemeral_edit:
            track_ephemeral_edit_msg(context, sent.message_id)
        return sent.message_id
    return None


async def edit_existing_card_in_place(
    bot,
    chat_id: int,
    telegram_id: int,
    lang: str,
    rasi: str,
    city: str,
    target_date: date,
    cache: dict,
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
    show_gold_silver: bool = True,
    show_weather: bool = True,
    raw_locality: Optional[str] = None,
) -> bool:
    """Edits the existing daily card message in-place (caption or text) so toggling
    Gold/Silver or Weather updates the card immediately without deleting and recreating it."""
    candidate_ids: list[int] = list(CHAT_CARD_HISTORY.get(chat_id, []))
    if context is not None:
        for mid in context.user_data.get("card_msg_ids", []):
            if mid not in candidate_ids:
                candidate_ids.append(mid)

    if not candidate_ids:
        return False

    target_msg_id = candidate_ids[-1]
    meta = CHAT_CARD_META.get(chat_id, {}).get(target_msg_id)
    if meta is None and context is not None:
        meta = context.user_data.get("card_msg_meta", {}).get(target_msg_id)

    message_text = await _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        target_date,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
        raw_locality=raw_locality,
    )
    reply_markup = build_daily_action_keyboard(telegram_id, lang, str(target_date))

    is_caption = meta.get("is_caption", False) if isinstance(meta, dict) else False

    if is_caption:
        if len(message_text) <= 1024:
            try:
                await bot.edit_message_caption(
                    chat_id=chat_id,
                    message_id=target_msg_id,
                    caption=message_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                return True
            except BadRequest as exc:
                if "Message is not modified" in str(exc):
                    return True
                logger.debug("In-place edit_message_caption fallback: %s", exc)
        return False

    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=target_msg_id,
            text=message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )
        return True
    except BadRequest as exc:
        err_s = str(exc)
        if "Message is not modified" in err_s:
            return True
        if "there is no text in the message to edit" in err_s.lower() and len(message_text) <= 1024:
            try:
                await bot.edit_message_caption(
                    chat_id=chat_id,
                    message_id=target_msg_id,
                    caption=message_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                _record_card_message_id(chat_id, target_msg_id, context=context, is_caption=True)
                return True
            except Exception as cap_exc:
                logger.debug("Caption fallback edit failed: %s", cap_exc)
        logger.debug("In-place edit_message_text fallback: %s", exc)

    return False


async def deliver_card_to_chat(
    bot,
    chat_id: int,
    telegram_id: int,
    lang: str,
    rasi: str,
    city: str,
    target_date: date,
    cache: dict,
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
    delete_triggered_message_id: Optional[int] = None,
    show_gold_silver: bool = True,
    show_weather: bool = True,
    raw_locality: Optional[str] = None,
) -> Optional[int]:
    """Delivers the daily card with deity image, clears older cards, tracks delivery, and returns msg_id."""
    if context is not None:
        context.user_data["pre_card_mode"] = False
        context.user_data.pop("confirm_msg_id", None)

    message_text = await _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        target_date,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
        raw_locality=raw_locality,
    )
    reply_markup = build_daily_action_keyboard(telegram_id, lang, str(target_date))
    deity_path = resolve_deity_image_path(target_date)

    await cleanup_prior_daily_deliveries(bot, chat_id=chat_id, telegram_id=telegram_id, today_ist=target_date)
    await clear_previous_cards(bot, chat_id=chat_id, keep_msg_id=None, context=context)

    if delete_triggered_message_id:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=delete_triggered_message_id)
        except Exception:
            pass

    delivered_msg_id: Optional[int] = None
    if deity_path:
        cache_key = deity_path.name
        try:
            cached_file_id = CACHED_DEITY_PHOTO_IDS.get(cache_key)
            if len(message_text) <= 1024:
                if cached_file_id:
                    sent_photo = await bot.send_photo(
                        chat_id=chat_id,
                        photo=cached_file_id,
                        caption=message_text,
                        parse_mode=ParseMode.HTML,
                        reply_markup=reply_markup,
                    )
                else:
                    with open(deity_path, "rb") as pf:
                        sent_photo = await bot.send_photo(
                            chat_id=chat_id,
                            photo=pf,
                            caption=message_text,
                            parse_mode=ParseMode.HTML,
                            reply_markup=reply_markup,
                        )
                if sent_photo.photo:
                    CACHED_DEITY_PHOTO_IDS[cache_key] = sent_photo.photo[-1].file_id
                delivered_msg_id = sent_photo.message_id
                _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=True)
                await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
                return delivered_msg_id
            else:
                if cached_file_id:
                    sent_photo = await bot.send_photo(chat_id=chat_id, photo=cached_file_id)
                else:
                    with open(deity_path, "rb") as pf:
                        sent_photo = await bot.send_photo(chat_id=chat_id, photo=pf)
                if sent_photo.photo:
                    CACHED_DEITY_PHOTO_IDS[cache_key] = sent_photo.photo[-1].file_id
                _record_card_message_id(chat_id, sent_photo.message_id, context=context, is_caption=False)
                sent_msg = await bot.send_message(
                    chat_id=chat_id,
                    text=message_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                delivered_msg_id = sent_msg.message_id
                _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=False)
                await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
                return delivered_msg_id
        except Exception as exc:
            logger.warning("Deity photo send fallback (%s): %s", deity_path, exc)

    sent_msg = await bot.send_message(
        chat_id=chat_id,
        text=message_text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
    )
    delivered_msg_id = sent_msg.message_id
    _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=False)
    await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
    return delivered_msg_id


async def send_card_with_deity_image(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup],
    target_date: date,
) -> Optional[int]:
    chat_id = update.effective_chat.id if update.effective_chat else None
    telegram_id = update.effective_user.id if update.effective_user else chat_id
    query = update.callback_query
    if not chat_id:
        await safe_edit_or_reply(update, context, text, reply_markup=reply_markup)
        return None

    context.user_data["pre_card_mode"] = False
    context.user_data.pop("confirm_msg_id", None)
    delete_msg_id = query.message.message_id if (query and query.message) else None

    if telegram_id:
        await cleanup_prior_daily_deliveries(context.bot, chat_id=chat_id, telegram_id=telegram_id, today_ist=target_date)
    await clear_previous_cards(context.bot, chat_id=chat_id, keep_msg_id=None, context=context)
    if delete_msg_id:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=delete_msg_id)
        except Exception:
            pass

    delivered_msg_id: Optional[int] = None
    deity_path = resolve_deity_image_path(target_date)
    if deity_path:
        cache_key = deity_path.name
        try:
            cached_file_id = CACHED_DEITY_PHOTO_IDS.get(cache_key)
            if len(text) <= 1024:
                if cached_file_id:
                    sent_photo = await context.bot.send_photo(
                        chat_id=chat_id,
                        photo=cached_file_id,
                        caption=text,
                        parse_mode=ParseMode.HTML,
                        reply_markup=reply_markup,
                    )
                else:
                    with open(deity_path, "rb") as pf:
                        sent_photo = await context.bot.send_photo(
                            chat_id=chat_id,
                            photo=pf,
                            caption=text,
                            parse_mode=ParseMode.HTML,
                            reply_markup=reply_markup,
                        )
                if sent_photo.photo:
                    CACHED_DEITY_PHOTO_IDS[cache_key] = sent_photo.photo[-1].file_id
                delivered_msg_id = sent_photo.message_id
                _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=True)
                if telegram_id:
                    await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
                return delivered_msg_id
            else:
                if cached_file_id:
                    sent_photo = await context.bot.send_photo(chat_id=chat_id, photo=cached_file_id)
                else:
                    with open(deity_path, "rb") as pf:
                        sent_photo = await context.bot.send_photo(chat_id=chat_id, photo=pf)
                if sent_photo.photo:
                    CACHED_DEITY_PHOTO_IDS[cache_key] = sent_photo.photo[-1].file_id
                _record_card_message_id(chat_id, sent_photo.message_id, context=context, is_caption=False)
                sent_msg = await context.bot.send_message(
                    chat_id=chat_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                delivered_msg_id = sent_msg.message_id
                _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=False)
                if telegram_id:
                    await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
                return delivered_msg_id
        except Exception as exc:
            logger.warning("Deity photo send fallback (%s): %s", deity_path, exc)

    sent_msg = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
    )
    delivered_msg_id = sent_msg.message_id
    _record_card_message_id(chat_id, delivered_msg_id, context=context, is_caption=False)
    if telegram_id:
        await record_daily_delivery_with_message_id(telegram_id, target_date, delivered_msg_id)
    return delivered_msg_id


# ---------------------------------------------------------------------------
# UI Builders (All Action Button Labels in Clean Plain Text)
# ---------------------------------------------------------------------------
def build_language_keyboard(lang_prefix: str = "lang") -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(bold_btn("English"), callback_data=f"{lang_prefix}:en"),
            InlineKeyboardButton(bold_btn("தமிழ் (Tamil)"), callback_data=f"{lang_prefix}:ta"),
        ],
        [
            InlineKeyboardButton(bold_btn("हिन्दी (Hindi)"), callback_data=f"{lang_prefix}:hi"),
            InlineKeyboardButton(bold_btn("తెలుగు (Telugu)"), callback_data=f"{lang_prefix}:te"),
        ],
        [
            InlineKeyboardButton(bold_btn("ಕನ್ನಡ (Kannada)"), callback_data=f"{lang_prefix}:kn"),
            InlineKeyboardButton(bold_btn("മലയാളം (Malayalam)"), callback_data=f"{lang_prefix}:ml"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def build_language_prompt_text(lang: str = "en") -> str:
    return (
        f"{get_card_header(lang)}"
        "<b>Select</b> your <b>Preferred Language</b> to begin"
    )


def build_welcome_dob_text(first_name: str, lang: str = "en") -> str:
    c = copy_for(lang)
    wow = get_wow_label(lang)
    quote = get_quote_label(lang)
    blessing_with = get_blessing_with_label(lang)
    gold_rate = get_gold_rate_label(lang)
    silver_rate = get_silver_rate_label(lang)
    safe_name = first_name or "Friend"
    return (
        f"{get_card_header(lang)}"
        f"{c['greeting'].format(name=safe_name)}\n\n"
        f"{c['schedule']}\n\n"
        f"{c['b1'].format(blessing_with=blessing_with)}\n\n"
        f"{c['b2'].format(wow=wow)}\n\n"
        f"{c['b3']}\n\n"
        f"{c['b4'].format(gold_rate=gold_rate, silver_rate=silver_rate)}\n\n"
        f"{c['b5']}\n\n"
        f"{c['b6'].format(quote=quote)}\n\n"
        f"{c['step1']}"
    )


def build_location_step_text(lang: str, dob: str, display_loc: Optional[str] = None) -> str:
    c = copy_for(lang)
    lang_label = LANGUAGES.get(lang, "English")
    loc_line = f"✓ <b>{c['lbl_loc']}:</b> {display_loc}\n\n" if display_loc else ""
    return (
        f"{get_card_header(lang)}"
        f"✓ <b>{c['lbl_lang']}:</b> {lang_label}\n\n"
        f"✓ <b>{c['lbl_dob']}:</b> {dob}\n\n"
        f"{loc_line}"
        f"{c['step2']}"
    )


def build_rasi_step_text(lang: str, dob: str, locality: str) -> str:
    c = copy_for(lang)
    lang_label = LANGUAGES.get(lang, "English")
    return (
        f"{get_card_header(lang)}"
        f"✓ <b>{c['lbl_lang']}:</b> {lang_label}\n\n"
        f"✓ <b>{c['lbl_dob']}:</b> {dob}\n\n"
        f"✓ <b>{c['lbl_loc']}:</b> {locality}\n\n"
        f"{c['step3']}"
    )


def build_rasi_keyboard(lang: str = "en", prefix: str = "rasi", include_back: bool = True) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    rows = []
    for i in range(0, len(RASIS), 3):
        rows.append(
            [
                InlineKeyboardButton(
                    bold_btn(get_rasi_button_label(r_code, lang)),
                    callback_data=f"{prefix}:{r_code}",
                )
                for r_code, _, _ in RASIS[i : i + 3]
            ]
        )
    if include_back:
        rows.append([InlineKeyboardButton(bold_btn(c["back_loc"]), callback_data="back:location")])
    return InlineKeyboardMarkup(rows)


def build_confirmation_payload(
    lang: str,
    dob: str,
    locality: str,
    rasi_code: str,
) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    hdr = get_card_header(lang)
    lang_label = LANGUAGES.get(lang, "English")
    rasi_display = get_rasi_display(rasi_code, lang)
    text = (
        f"{hdr}"
        f"{c['confirmed_title']}\n\n"
        f"✓ <b>{c['lbl_lang']}:</b> {lang_label}\n"
        f"✓ <b>{c['lbl_dob']}:</b> {dob}\n"
        f"✓ <b>{c['lbl_loc']}:</b> {locality}\n"
        f"✓ <b>{c['lbl_rasi']}:</b> {rasi_display}\n"
        f"✓ {c['lbl_time']}"
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_sample"]), callback_data="send_sample_now")],
            [InlineKeyboardButton(bold_btn(c["btn_profile"]), callback_data="panel:profile")],
        ]
    )
    return text, kb


def build_profile_view_payload(
    lang: str,
    name_val: str,
    dob_val: str,
    loc_val: str,
    rasi_code: str,
    show_gold: bool,
    show_weather: bool,
    pre_card: bool = False,
) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    hdr = get_card_header(lang)
    lang_label = LANGUAGES.get(lang, "English")
    rasi_display = get_rasi_display(rasi_code, lang)

    lines = [
        f"{hdr}{c['profile_title']}\n",
        f"• <b>{c['lbl_name']}:</b> {name_val}",
        f"• <b>{c['lbl_dob']}:</b> {dob_val}",
        f"• <b>{c['lbl_lang']}:</b> {lang_label}",
        f"• <b>{c['lbl_loc']}:</b> {loc_val}",
        f"• <b>{c['lbl_rasi']}:</b> {rasi_display}",
    ]
    if not pre_card:
        gw_summary = (
            f"{c['lbl_gold_silver_toggle']}: {c['status_on'] if show_gold else c['status_off']} | "
            f"{c['lbl_weather_toggle']}: {c['status_on'] if show_weather else c['status_off']}"
        )
        lines.append(f"• <b>{c['lbl_gold_weather']}:</b> {gw_summary}")

    text = "\n".join(lines)

    kb_rows = [
        [
            InlineKeyboardButton(bold_btn(c["btn_edit_name"]), callback_data="editfield:first_name"),
            InlineKeyboardButton(bold_btn(c["btn_edit_dob"]), callback_data="editfield:dob"),
        ],
        [
            InlineKeyboardButton(bold_btn(c["btn_edit_lang"]), callback_data="editfield:preferred_language"),
            InlineKeyboardButton(bold_btn(c["btn_edit_loc"]), callback_data="editfield:locality"),
        ],
        [
            InlineKeyboardButton(bold_btn(c["btn_edit_rasi"]), callback_data="editfield:rasi"),
        ],
    ]
    if not pre_card:
        kb_rows.append(
            [InlineKeyboardButton(bold_btn(c["btn_gold_weather"]), callback_data="panel:gold_weather")]
        )
    kb_rows.append(
        [
            InlineKeyboardButton(bold_btn(c["btn_privacy"]), callback_data="panel:dpdpa"),
            InlineKeyboardButton(bold_btn(c["btn_delete"]), callback_data="action:confirm_delete"),
        ]
    )
    if pre_card:
        kb_rows.append([InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data="back:confirm")])
    else:
        kb_rows.append([InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="back:card")])

    return text, InlineKeyboardMarkup(kb_rows)


def build_gold_weather_menu(
    lang: str,
    show_gold_silver: bool,
    show_weather: bool,
) -> tuple[str, InlineKeyboardMarkup]:
    c = copy_for(lang)
    hdr = get_card_header(lang)
    gold_state = c["status_on"] if show_gold_silver else c["status_off"]
    weather_state = c["status_on"] if show_weather else c["status_off"]

    text = (
        f"{hdr}"
        f"{c['gw_menu_title']}\n\n"
        f"{c['gw_menu_desc']}\n\n"
        f"• <b>{c['lbl_gold_silver_toggle']}:</b> {gold_state}\n"
        f"• <b>{c['lbl_weather_toggle']}:</b> {weather_state}"
    )

    gold_btn_text = c["btn_toggle_gold_on"] if show_gold_silver else c["btn_toggle_gold_off"]
    weather_btn_text = c["btn_toggle_weather_on"] if show_weather else c["btn_toggle_weather_off"]

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(gold_btn_text), callback_data="toggle_gw:gold")],
            [InlineKeyboardButton(bold_btn(weather_btn_text), callback_data="toggle_gw:weather")],
            [InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")],
            [InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="back:card")],
        ]
    )
    return text, kb


def _build_checkout_url(telegram_id: int, edition_date: str) -> str:
    sep = "&" if "?" in UPI_GATEWAY_CHECKOUT_URL else "?"
    return f"{UPI_GATEWAY_CHECKOUT_URL}{sep}uid={telegram_id}&ref={edition_date}"


def build_daily_action_keyboard(telegram_id: int, lang: str, edition_date: str) -> InlineKeyboardMarkup:
    c = copy_for(lang)
    pay_url = _build_checkout_url(telegram_id, edition_date)

    rows = [
        [
            InlineKeyboardButton(bold_btn(c["btn_profile"]), callback_data="panel:profile"),
            InlineKeyboardButton(bold_btn(c["btn_other"]), callback_data="menu:other_services"),
        ],
        [
            InlineKeyboardButton(bold_btn(c["btn_pay"]), url=pay_url),
            InlineKeyboardButton(bold_btn(c["btn_help"]), callback_data="menu:help_feedback"),
        ],
    ]
    if lang != "en":
        rows.append(
            [InlineKeyboardButton(bold_btn(c["btn_translate"]), callback_data=f"translate:en:{edition_date}")]
        )
    return InlineKeyboardMarkup(rows)


async def send_welcome_video_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global CACHED_WELCOME_VIDEO_ID
    chat_id = update.effective_chat.id
    started_at = time.monotonic()
    try:
        if CACHED_WELCOME_VIDEO_ID:
            vid = await context.bot.send_video(
                chat_id=chat_id,
                video=CACHED_WELCOME_VIDEO_ID,
                width=WELCOME_VIDEO_WIDTH,
                height=WELCOME_VIDEO_HEIGHT,
                supports_streaming=True,
                read_timeout=90,
                write_timeout=90,
            )
            track_onboarding_msg(context, vid.message_id)
            logger.info("Welcome video sent via cached file_id in %.2fs", time.monotonic() - started_at)
            return
        if WELCOME_VIDEO_PATH.is_file():
            with open(WELCOME_VIDEO_PATH, "rb") as vf:
                vid = await context.bot.send_video(
                    chat_id=chat_id,
                    video=vf,
                    width=WELCOME_VIDEO_WIDTH,
                    height=WELCOME_VIDEO_HEIGHT,
                    supports_streaming=True,
                    read_timeout=120,
                    write_timeout=120,
                )
            track_onboarding_msg(context, vid.message_id)
            if vid.video and vid.video.file_id:
                CACHED_WELCOME_VIDEO_ID = vid.video.file_id
            logger.info("Welcome video uploaded in %.2fs", time.monotonic() - started_at)
        else:
            logger.warning("WELCOME_VIDEO_PATH not found at %s; skipping video.", WELCOME_VIDEO_PATH)
    except Exception as exc:
        logger.warning("Welcome video skipped after %.2fs: %s", time.monotonic() - started_at, exc)


# ---------------------------------------------------------------------------
# Onboarding Handlers (With 18+ Restriction Enforcement)
# ---------------------------------------------------------------------------
async def start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    await cleanup_previous_messages(context, chat_id)
    CHAT_CARD_HISTORY.pop(chat_id, None)
    CHAT_CARD_META.pop(chat_id, None)
    context.user_data.clear()

    if update.message:
        track_onboarding_msg(context, update.message.message_id)

    await send_welcome_video_top(update, context)

    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=build_language_prompt_text("en"),
        parse_mode=ParseMode.HTML,
        reply_markup=build_language_keyboard("lang"),
    )
    track_onboarding_msg(context, sent.message_id)
    return LANG


async def set_language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return LANG
    await query.answer()

    lang_code = query.data.split(":", 1)[1]
    if lang_code not in LANGUAGES:
        lang_code = "en"
    context.user_data["lang"] = lang_code
    c = copy_for(lang_code)

    first_name = update.effective_user.first_name if update.effective_user else "Friend"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_lang"]), callback_data="back:lang")]]
    )
    await safe_edit_or_reply(update, context, build_welcome_dob_text(first_name, lang_code), reply_markup=kb)
    if query.message:
        track_onboarding_msg(context, query.message.message_id)
    return DOB


async def set_dob_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = (update.message.text or "").strip()
    track_onboarding_msg(context, update.message.message_id)
    lang = context.user_data.get("lang", "en")
    c = copy_for(lang)
    hdr = get_card_header(lang)

    dob_clean, status = parse_and_validate_adult_dob(text, datetime.now(IST).date())
    if status == "invalid" or (status != "underage" and not dob_clean):
        warn = await update.message.reply_text(
            f"{hdr}{c['invalid_dob']}",
            parse_mode=ParseMode.HTML,
        )
        track_onboarding_msg(context, warn.message_id)
        return DOB

    if status == "underage":
        warn = await update.message.reply_text(
            f"{hdr}{c['underage_18']}",
            parse_mode=ParseMode.HTML,
        )
        track_onboarding_msg(context, warn.message_id)
        return DOB

    context.user_data["dob"] = dob_clean

    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_dob"]), callback_data="back:dob")]]
    )
    sent = await update.message.reply_text(
        build_location_step_text(lang, dob_clean),
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    track_onboarding_msg(context, sent.message_id)
    return LOCATION


async def set_location_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    locality = (update.message.text or "").strip()
    track_onboarding_msg(context, update.message.message_id)
    lang = context.user_data.get("lang", "en")
    c = copy_for(lang)
    hdr = get_card_header(lang)

    if len(locality) < 2:
        warn = await update.message.reply_text(
            f"{hdr}{c['invalid_loc']}",
            parse_mode=ParseMode.HTML,
        )
        track_onboarding_msg(context, warn.message_id)
        return LOCATION

    context.user_data["locality"] = locality
    dob = context.user_data.get("dob", "")
    display_loc = await render_localized_locality(locality, lang)
    context.user_data["localized_locality"] = display_loc

    sent = await update.message.reply_text(
        build_rasi_step_text(lang, dob, display_loc),
        parse_mode=ParseMode.HTML,
        reply_markup=build_rasi_keyboard(lang),
    )
    track_onboarding_msg(context, sent.message_id)
    return RASI


async def set_rasi_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return ConversationHandler.END
    await query.answer()

    lang = context.user_data.get("lang", "en")
    hdr = get_card_header(lang)

    try:
        rasi_code = query.data.split(":", 1)[1]
        user = update.effective_user
        telegram_id = user.id
        first_name = user.first_name or ""
        username = user.username or ""

        dob = context.user_data.get("dob", "")
        dob_valid, dob_status = parse_and_validate_adult_dob(dob, datetime.now(IST).date())
        if dob_status != "ok" or not dob_valid:
            c = copy_for(lang)
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_lang"]), callback_data="back:lang")]])
            await safe_edit_or_reply(
                update,
                context,
                f"{hdr}{c['underage_18'] if dob_status == 'underage' else c['step1']}",
                reply_markup=kb,
            )
            return DOB

        locality = context.user_data.get("locality", "Chennai")
        context.user_data["rasi"] = rasi_code

        await upsert_subscriber_profile(
            telegram_id=telegram_id,
            first_name=first_name,
            username=username,
            lang=lang,
            dob=dob_valid,
            locality=locality,
            rasi=rasi_code,
            show_gold_silver=_parse_bool_flag(context.user_data.get("show_gold_silver"), True),
            show_weather=_parse_bool_flag(context.user_data.get("show_weather"), True),
        )

        if query.message:
            await cleanup_previous_messages(
                context,
                chat_id=query.message.chat_id,
                keep_msg_id=query.message.message_id,
            )

        display_loc = await render_localized_locality(locality, lang)
        context.user_data["localized_locality"] = display_loc
        confirmation_text, kb = build_confirmation_payload(lang, dob_valid, display_loc, rasi_code)
        msg_id = await safe_edit_or_reply(update, context, confirmation_text, reply_markup=kb)
        context.user_data["pre_card_mode"] = True
        if msg_id:
            context.user_data["confirm_msg_id"] = msg_id
        context.user_data.pop("onboarding_msg_ids", None)
    except Exception as exc:
        logger.exception("Error in set_rasi_callback: %s", exc)
        await safe_edit_or_reply(
            update,
            context,
            f"{hdr}⚠️ We hit a temporary snag saving your Rasi. Please tap /start to try again.",
        )
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Merged Profile & Preferences, Gold & Weather Toggle, Other Services,
# Two-Way Translated Support & DPDPA
# ---------------------------------------------------------------------------
async def _get_user_lang_and_row(telegram_id: int, fallback_lang: str = "en"):
    sub_dict = {}
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM subscribers WHERE telegram_id = $1;", telegram_id)
            sub_dict = record_to_dict(row)
    except Exception as exc:
        logger.warning("DB read in panel skipped: %s", exc)
        sub_dict = {}
    lang = sub_dict.get("preferred_language") or fallback_lang or "en"
    return lang, sub_dict


def _resolve_gold_weather_flags(sub: dict, context: Optional[ContextTypes.DEFAULT_TYPE] = None) -> tuple[bool, bool]:
    ud = context.user_data if context is not None else {}
    if "show_gold_silver" in sub and sub["show_gold_silver"] is not None:
        show_gold = _parse_bool_flag(sub["show_gold_silver"], True)
    else:
        show_gold = _parse_bool_flag(ud.get("show_gold_silver"), True)

    if "show_weather" in sub and sub["show_weather"] is not None:
        show_weather = _parse_bool_flag(sub["show_weather"], True)
    else:
        show_weather = _parse_bool_flag(ud.get("show_weather"), True)

    return show_gold, show_weather


async def _sync_pre_card_profile_and_confirmation(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    telegram_id: int,
    ephemeral_msg_ids: Optional[list[Optional[int]]] = None,
) -> None:
    user = update.effective_user
    chat_id = update.effective_chat.id if update.effective_chat else telegram_id
    lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))

    name_val = sub.get("first_name") or context.user_data.get("first_name") or (user.first_name if user else "Friend")
    dob_val = sub.get("dob") or context.user_data.get("dob") or "Not set"
    raw_loc = sub.get("locality") or context.user_data.get("locality") or sub.get("city") or "Chennai"
    loc_val = await render_localized_locality(raw_loc, lang)
    context.user_data["localized_locality"] = loc_val
    rasi_code = sub.get("rasi") or context.user_data.get("rasi") or "mesham"
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)

    confirm_msg_id = context.user_data.get("confirm_msg_id")
    profile_panel_msg_id = context.user_data.get("profile_panel_msg_id")
    if confirm_msg_id and confirm_msg_id != profile_panel_msg_id:
        conf_text, conf_kb = build_confirmation_payload(lang, dob_val, loc_val, rasi_code)
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=confirm_msg_id,
                text=conf_text,
                parse_mode=ParseMode.HTML,
                reply_markup=conf_kb,
            )
        except Exception as exc:
            logger.debug("Pre-card confirmation message sync skipped: %s", exc)

    if POST_EDIT_CONFIRM_DELAY_SEC > 0:
        await asyncio.sleep(POST_EDIT_CONFIRM_DELAY_SEC)

    await cleanup_ephemeral_edit_messages(
        bot=context.bot,
        chat_id=chat_id,
        context=context,
        extra_msg_ids=ephemeral_msg_ids,
    )

    prof_text, prof_kb = build_profile_view_payload(
        lang=lang,
        name_val=name_val,
        dob_val=dob_val,
        loc_val=loc_val,
        rasi_code=rasi_code,
        show_gold=show_gold,
        show_weather=show_weather,
        pre_card=True,
    )
    if profile_panel_msg_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=profile_panel_msg_id,
                text=prof_text,
                parse_mode=ParseMode.HTML,
                reply_markup=prof_kb,
            )
            context.user_data["profile_dirty"] = False
            return
        except BadRequest as exc:
            if "Message is not modified" in str(exc):
                context.user_data["profile_dirty"] = False
                return
            logger.debug("Pre-card profile panel edit fallback: %s", exc)

    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=prof_text,
        parse_mode=ParseMode.HTML,
        reply_markup=prof_kb,
    )
    context.user_data["profile_panel_msg_id"] = sent.message_id
    context.user_data["profile_dirty"] = False


async def _refresh_card_after_profile_change(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    telegram_id: int,
    ephemeral_msg_ids: Optional[list[Optional[int]]] = None,
    prefer_in_place: bool = False,
) -> None:
    if context.user_data.get("pre_card_mode"):
        await _sync_pre_card_profile_and_confirmation(
            update=update,
            context=context,
            telegram_id=telegram_id,
            ephemeral_msg_ids=ephemeral_msg_ids,
        )
        return

    today_ist = datetime.now(IST).date()
    sub = {}
    rows = []
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM subscribers WHERE telegram_id = $1;", telegram_id)
            sub = record_to_dict(row)
            rows = await conn.fetch(
                "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                today_ist,
            )
            if not rows:
                rows = await conn.fetch(
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache ORDER BY edition_date DESC LIMIT 60;"
                )
    except Exception as exc:
        logger.warning("Cache/DB lookup on profile card refresh: %s", exc)

    lang = sub.get("preferred_language") or context.user_data.get("lang") or "en"
    rasi = (sub.get("rasi") or context.user_data.get("rasi") or "mesham").lower()
    raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality") or "chennai"
    loc_val = await render_localized_locality(raw_loc, lang)
    context.user_data["localized_locality"] = loc_val
    city = normalize_city_key(raw_loc)
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
    cache = {(r["bucket_type"], r["bucket_key"]): parse_payload_dict(r["payload"]) for r in rows}

    chat_id = update.effective_chat.id if update.effective_chat else telegram_id
    edited_in_place = False
    if prefer_in_place:
        edited_in_place = await edit_existing_card_in_place(
            bot=context.bot,
            chat_id=chat_id,
            telegram_id=telegram_id,
            lang=lang,
            rasi=rasi,
            city=city,
            target_date=today_ist,
            cache=cache,
            context=context,
            show_gold_silver=show_gold,
            show_weather=show_weather,
            raw_locality=raw_loc,
        )

    if not edited_in_place:
        await deliver_card_to_chat(
            bot=context.bot,
            chat_id=chat_id,
            telegram_id=telegram_id,
            lang=lang,
            rasi=rasi,
            city=city,
            target_date=today_ist,
            cache=cache,
            context=context,
            show_gold_silver=show_gold,
            show_weather=show_weather,
            raw_locality=raw_loc,
        )
    context.user_data["profile_dirty"] = False

    if POST_EDIT_CONFIRM_DELAY_SEC > 0:
        await asyncio.sleep(POST_EDIT_CONFIRM_DELAY_SEC)

    await cleanup_ephemeral_edit_messages(
        bot=context.bot,
        chat_id=chat_id,
        context=context,
        extra_msg_ids=ephemeral_msg_ids,
    )


async def open_profile_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        query = update.callback_query
        if query:
            await query.answer()
        context.user_data.pop("editing_field", None)
        context.user_data.pop("awaiting_feedback", None)
        context.user_data["profile_dirty"] = False

        user = query.from_user if query else update.effective_user
        telegram_id = user.id
        pre_card = bool(context.user_data.get("pre_card_mode"))
        logger.info("PANEL_PROFILE_OPENED uid=%s pre_card=%s", telegram_id, pre_card)

        lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))

        name_val = sub.get("first_name") or user.first_name or "Friend"
        dob_val = sub.get("dob") or context.user_data.get("dob") or "Not set"
        raw_loc = (
            sub.get("locality")
            or context.user_data.get("locality")
            or sub.get("city")
            or "Chennai"
        )
        loc_val = await render_localized_locality(raw_loc, lang)
        context.user_data["localized_locality"] = loc_val
        rasi_code = sub.get("rasi") or context.user_data.get("rasi") or "mesham"
        show_gold, show_weather = _resolve_gold_weather_flags(sub, context)

        text, kb = build_profile_view_payload(
            lang=lang,
            name_val=name_val,
            dob_val=dob_val,
            loc_val=loc_val,
            rasi_code=rasi_code,
            show_gold=show_gold,
            show_weather=show_weather,
            pre_card=pre_card,
        )
        panel_msg_id = await safe_edit_or_reply(
            update,
            context,
            text,
            reply_markup=kb,
            preserve_source_message=True,
        )
        if panel_msg_id:
            context.user_data["profile_panel_msg_id"] = panel_msg_id
    except Exception as exc:
        logger.exception("Error in open_profile_panel: %s", exc)


async def open_gold_weather_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)

    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)

    text, kb = build_gold_weather_menu(lang, show_gold, show_weather)
    await safe_edit_or_reply(update, context, text, reply_markup=kb, preserve_source_message=True)


async def toggle_gold_weather_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return
    await query.answer()

    target = query.data.split(":", 1)[1]
    telegram_id = query.from_user.id if query else update.effective_user.id
    chat_id = query.message.chat_id if query and query.message else update.effective_chat.id

    lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
    c = copy_for(lang)
    hdr = get_card_header(lang)

    if target == "gold":
        new_gold = not show_gold
        show_gold = new_gold
        context.user_data["show_gold_silver"] = new_gold
        await update_single_field(telegram_id, "show_gold_silver", new_gold)
        status_label = f"{c['lbl_gold_silver_toggle']} → {c['status_on'] if new_gold else c['status_off']}"
    elif target == "weather":
        new_weather = not show_weather
        show_weather = new_weather
        context.user_data["show_weather"] = new_weather
        await update_single_field(telegram_id, "show_weather", new_weather)
        status_label = f"{c['lbl_weather_toggle']} → {c['status_on'] if new_weather else c['status_off']}"
    else:
        return

    menu_text, menu_kb = build_gold_weather_menu(lang, show_gold, show_weather)
    await safe_edit_or_reply(update, context, menu_text, reply_markup=menu_kb, preserve_source_message=True)

    confirm_msg = await context.bot.send_message(
        chat_id=chat_id,
        text=f"{hdr}{c['saved_msg'].format(val=status_label)}",
        parse_mode=ParseMode.HTML,
    )
    track_ephemeral_edit_msg(context, confirm_msg.message_id)

    await _refresh_card_after_profile_change(
        update,
        context,
        telegram_id,
        ephemeral_msg_ids=[confirm_msg.message_id],
        prefer_in_place=True,
    )


async def open_other_services_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)
    context.user_data["profile_dirty"] = False

    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    text = f"{hdr}{c['other_title']}\n\n{c['other_body']}"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="back:card")]]
    )
    await safe_edit_or_reply(update, context, text, reply_markup=kb, preserve_source_message=True)


async def open_help_feedback_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data["awaiting_feedback"] = True
    context.user_data["profile_dirty"] = False

    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    text = f"{hdr}{c['help_title']}\n\n{c['help_prompt']}"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="back:card")]])
    await safe_edit_or_reply(update, context, text, reply_markup=kb, preserve_source_message=True)
    return FEEDBACK_TEXT


async def save_help_feedback_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    feedback_body = (update.message.text or "").strip()
    user = update.effective_user
    telegram_id = user.id
    username = user.username or user.first_name or ""

    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    if not feedback_body:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_card"]), callback_data="back:card")]])
        await update.message.reply_text(
            f"{hdr}{c['help_prompt']}",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return FEEDBACK_TEXT

    ticket_id = generate_ticket_id(datetime.now(IST))
    english_translation = await translate_text_resilient(
        feedback_body, "auto", "en", allow_phonetic_fallback=False
    )
    if not _is_meaningful_translation(feedback_body, english_translation, "en"):
        english_translation = feedback_body

    email_sent = await _send_support_email_smtp(
        ticket_id=ticket_id,
        telegram_id=telegram_id,
        username=username,
        lang=lang,
        message_text=feedback_body,
        english_translation=english_translation,
    )

    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO support_feedback (telegram_id, username, preferred_language, message_text)
                VALUES ($1, $2, $3, $4);
                """,
                telegram_id,
                username,
                lang,
                feedback_body,
            )
    except Exception as exc:
        logger.error("Failed inserting support_feedback for ticket %s: %s", ticket_id, exc)

    await _insert_support_ticket_record(
        ticket_id=ticket_id,
        telegram_id=telegram_id,
        username=username,
        lang=lang,
        category="help_feedback",
        message_text=feedback_body,
        english_translation=english_translation,
        email_dispatched=email_sent,
    )

    admin_chat_id, admin_cfg_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    forward_failed_reason: Optional[str] = None
    if admin_cfg_err or admin_chat_id is None:
        forward_failed_reason = admin_cfg_err or "ADMIN_SUPPORT_CHAT_ID missing"
        logger.error("ADMIN_SUPPORT_CHAT_ID forward skipped for ticket=%s: %s", ticket_id, forward_failed_reason)
    else:
        try:
            lang_eng_name = LANG_NAMES_ENGLISH.get(lang, lang)
            translation_section = (
                f"\n🌐 <b>English Translation:</b>\n{english_translation}"
                if _is_meaningful_translation(feedback_body, english_translation, "en")
                else ""
            )
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=(
                    f"📩 <b>AURA Help & Feedback</b>\n\n"
                    f"• <b>Ticket ID:</b> <code>{ticket_id}</code>\n"
                    f"• <b>User ID:</b> <code>{telegram_id}</code> ({username})\n"
                    f"• <b>Lang:</b> {lang_eng_name} ({lang})\n"
                    f"• <b>Email Alert:</b> {'Sent ✅' if email_sent else 'Skipped'}\n\n"
                    f"<b>Original Message:</b>\n{feedback_body}"
                    f"{translation_section}\n\n"
                    f"<i>Use buttons below, reply to this message, or use /reply {ticket_id} &lt;message&gt;</i>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=_build_admin_support_keyboard(ticket_id, telegram_id),
            )
            logger.info("Admin support DM forwarded to chat_id=%s for ticket=%s", admin_chat_id, ticket_id)
        except Exception as exc:
            forward_failed_reason = str(exc)
            logger.error(
                "Admin support DM send_message FAILED to chat_id=%s for ticket=%s: %s",
                admin_chat_id,
                ticket_id,
                exc,
            )

    context.user_data.pop("awaiting_feedback", None)
    context.user_data.pop("editing_field", None)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_simple"]), callback_data="back:card")]])
    status_note = ""
    if forward_failed_reason:
        status_note = f"\n\n<i>⚠️ Admin DM delivery notice: {forward_failed_reason}</i>"
    await update.message.reply_text(
        f"{hdr}{c['help_received'].format(ticket_id=ticket_id)}{status_note}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ConversationHandler.END


def _extract_ticket_and_uid_from_admin_reply(update: Update) -> tuple[Optional[str], Optional[int]]:
    msg = update.message
    if not msg or not msg.reply_to_message:
        return None, None
    ref_text = msg.reply_to_message.text or msg.reply_to_message.caption or ""
    tkt_match = re.search(r"(TKT-\d{8}-[A-Z0-9]{4})", ref_text, re.IGNORECASE)
    uid_match = re.search(r"User ID:\s*(\d+)", ref_text)
    tkt = tkt_match.group(1).upper() if tkt_match else None
    uid = int(uid_match.group(1)) if uid_match else None
    return tkt, uid


async def open_dpdpa_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)
    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    text = f"{hdr}{c['dpdpa_title']}\n\n{c['dpdpa_body']}"
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_delete"]), callback_data="action:confirm_delete")],
            [InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")],
        ]
    )
    await safe_edit_or_reply(update, context, text, reply_markup=kb, preserve_source_message=True)


async def confirm_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)
    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(bold_btn(c["btn_confirm_delete"]), callback_data="action:delete_data")],
            [InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")],
        ]
    )
    await safe_edit_or_reply(update, context, f"{hdr}{c['confirm_delete_body']}", reply_markup=kb, preserve_source_message=True)


async def start_edit_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return ConversationHandler.END
    await query.answer()
    field = query.data.split(":", 1)[1]
    context.user_data.pop("awaiting_feedback", None)
    context.user_data["editing_field"] = field
    context.user_data.pop("ephemeral_edit_msg_ids", None)

    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    if field == "preferred_language":
        rows = build_language_keyboard("editval_lang").inline_keyboard
        kb = InlineKeyboardMarkup(list(rows) + [[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")]])
        await safe_edit_or_reply(
            update,
            context,
            build_language_prompt_text(lang),
            reply_markup=kb,
            preserve_source_message=True,
            track_as_ephemeral_edit=True,
        )
        return EDIT_VALUE

    if field == "rasi":
        rows = build_rasi_keyboard(lang=lang, prefix="editval_rasi", include_back=False).inline_keyboard
        kb = InlineKeyboardMarkup(list(rows) + [[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")]])
        await safe_edit_or_reply(
            update,
            context,
            f"{hdr}{c['step3']}",
            reply_markup=kb,
            preserve_source_message=True,
            track_as_ephemeral_edit=True,
        )
        return EDIT_VALUE

    prompts = {
        "first_name": f"{hdr}<b>{c['btn_edit_name']}</b>:",
        "dob": f"{hdr}{c['step1']}",
        "locality": f"{hdr}{c['step2']}",
    }
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")]])
    await safe_edit_or_reply(
        update,
        context,
        prompts.get(field, f"{hdr}Enter new value:"),
        reply_markup=kb,
        preserve_source_message=True,
        track_as_ephemeral_edit=True,
    )
    return EDIT_VALUE


async def finish_edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return ConversationHandler.END
    await query.answer()
    prefix, val = query.data.split(":", 1)
    telegram_id = query.from_user.id
    chat_id = query.message.chat_id if query.message else update.effective_chat.id

    if prefix == "editval_lang":
        await update_single_field(telegram_id, "preferred_language", val)
        context.user_data["lang"] = val
        saved_label = LANGUAGES.get(val, val)
        lang_out = val
        _, sub = await _get_user_lang_and_row(telegram_id, val)
        raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality")
        if raw_loc:
            localized_loc = await render_localized_locality(raw_loc, val)
            context.user_data["localized_locality"] = localized_loc
    else:
        await update_single_field(telegram_id, "rasi", val)
        context.user_data["rasi"] = val
        lang_out, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
        saved_label = get_rasi_display(val, lang_out)

    context.user_data["profile_dirty"] = True
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)
    c = copy_for(lang_out)
    hdr = get_card_header(lang_out)

    is_pre_card = bool(context.user_data.get("pre_card_mode"))
    confirm_msg_id = await safe_edit_or_reply(
        update,
        context,
        f"{hdr}{c['saved_msg'].format(val=saved_label)}",
        reply_markup=None,
        preserve_source_message=True,
        track_as_ephemeral_edit=not is_pre_card,
    )
    await _refresh_card_after_profile_change(
        update,
        context,
        telegram_id,
        ephemeral_msg_ids=[] if is_pre_card else [confirm_msg_id],
        prefer_in_place=True,
    )
    if chat_id:
        await cleanup_ephemeral_edit_messages(context.bot, chat_id=chat_id, context=context)
    return ConversationHandler.END


async def handle_free_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    admin_chat_id, _ = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    if admin_chat_id is not None and update.effective_chat.id == admin_chat_id:
        if update.message and (update.message.reply_to_message or admin_chat_id in ADMIN_AWAITING_REPLY_CONTEXT):
            await admin_reply_to_forwarded_message(update, context)
        return ConversationHandler.END

    if context.user_data.get("awaiting_followup"):
        return await save_user_followup_message(update, context)

    if context.user_data.get("awaiting_feedback"):
        return await save_help_feedback_message(update, context)

    field = context.user_data.get("editing_field")
    if not field:
        return ConversationHandler.END

    raw = (update.message.text or "").strip()
    telegram_id = update.effective_user.id
    chat_id = update.effective_chat.id if update.effective_chat else telegram_id
    track_ephemeral_edit_msg(context, update.message.message_id)

    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)
    retry_kb = InlineKeyboardMarkup([[InlineKeyboardButton(bold_btn(c["back_profile"]), callback_data="back:profile")]])

    if field == "dob":
        dob_clean, status = parse_and_validate_adult_dob(raw, datetime.now(IST).date())
        if status == "invalid" or (status != "underage" and not dob_clean):
            warn = await update.message.reply_text(
                f"{hdr}{c['invalid_dob']}",
                parse_mode=ParseMode.HTML,
                reply_markup=retry_kb,
            )
            track_ephemeral_edit_msg(context, warn.message_id)
            return EDIT_VALUE
        if status == "underage":
            warn = await update.message.reply_text(
                f"{hdr}{c['underage_18']}",
                parse_mode=ParseMode.HTML,
                reply_markup=retry_kb,
            )
            track_ephemeral_edit_msg(context, warn.message_id)
            return EDIT_VALUE
        clean_val = dob_clean
        context.user_data["dob"] = clean_val
        display_val = clean_val
    elif field == "locality":
        if len(raw) < 2:
            warn = await update.message.reply_text(
                f"{hdr}{c['invalid_loc']}",
                parse_mode=ParseMode.HTML,
                reply_markup=retry_kb,
            )
            track_ephemeral_edit_msg(context, warn.message_id)
            return EDIT_VALUE
        clean_val = raw
        context.user_data["locality"] = clean_val
        display_val = await render_localized_locality(clean_val, lang)
        context.user_data["localized_locality"] = display_val
    else:
        clean_val = raw[:80] or (update.effective_user.first_name or "Friend")
        context.user_data["first_name"] = clean_val
        display_val = clean_val

    await update_single_field(telegram_id, field, clean_val)
    context.user_data["profile_dirty"] = True
    context.user_data.pop("editing_field", None)

    confirm_msg = await update.message.reply_text(
        f"{hdr}{c['saved_msg'].format(val=display_val)}",
        parse_mode=ParseMode.HTML,
        reply_markup=None,
    )
    track_ephemeral_edit_msg(context, confirm_msg.message_id)

    await _refresh_card_after_profile_change(
        update,
        context,
        telegram_id,
        ephemeral_msg_ids=[confirm_msg.message_id],
        prefer_in_place=True,
    )
    if chat_id:
        await cleanup_ephemeral_edit_messages(context.bot, chat_id=chat_id, context=context)

    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Back Navigation Handlers (With Previous Message Cleanup)
# ---------------------------------------------------------------------------
async def back_navigation_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data or ":" not in query.data:
        return ConversationHandler.END
    await query.answer()

    target = query.data.split(":", 1)[1]
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)

    chat_id = query.message.chat_id if query.message else update.effective_chat.id
    current_msg_id = query.message.message_id if query.message else None

    if target == "confirm":
        if chat_id:
            await cleanup_ephemeral_edit_messages(context.bot, chat_id=chat_id, context=context)
        telegram_id = query.from_user.id if query else update.effective_user.id
        lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
        dob_val = sub.get("dob") or context.user_data.get("dob") or "Not set"
        raw_loc = sub.get("locality") or context.user_data.get("locality") or sub.get("city") or "Chennai"
        loc_val = await render_localized_locality(raw_loc, lang)
        context.user_data["localized_locality"] = loc_val
        rasi_code = sub.get("rasi") or context.user_data.get("rasi") or "mesham"
        conf_text, conf_kb = build_confirmation_payload(lang, dob_val, loc_val, rasi_code)
        msg_id = await safe_edit_or_reply(
            update,
            context,
            conf_text,
            reply_markup=conf_kb,
            preserve_source_message=False,
        )
        context.user_data["pre_card_mode"] = True
        context.user_data.pop("profile_panel_msg_id", None)
        if msg_id:
            context.user_data["confirm_msg_id"] = msg_id
        return ConversationHandler.END

    if target in ("profile", "settings"):
        if chat_id:
            await cleanup_ephemeral_edit_messages(context.bot, chat_id=chat_id, context=context)
        await open_profile_panel(update, context)
        return ConversationHandler.END

    if target == "card":
        was_dirty = bool(context.user_data.pop("profile_dirty", False))
        if was_dirty:
            telegram_id = query.from_user.id if query else update.effective_user.id
            await _refresh_card_after_profile_change(
                update,
                context,
                telegram_id,
                prefer_in_place=True,
            )
        if chat_id:
            await cleanup_ephemeral_edit_messages(context.bot, chat_id=chat_id, context=context)
        if current_msg_id and chat_id:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=current_msg_id)
            except Exception:
                pass
        return ConversationHandler.END

    lang = context.user_data.get("lang", "en")
    c = copy_for(lang)

    await cleanup_previous_messages(context, chat_id=chat_id, keep_msg_id=current_msg_id)
    track_onboarding_msg(context, current_msg_id)

    if target == "lang":
        await safe_edit_or_reply(
            update,
            context,
            build_language_prompt_text(lang),
            reply_markup=build_language_keyboard("lang"),
        )
        return LANG

    if target == "dob":
        first_name = update.effective_user.first_name if update.effective_user else "Friend"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(bold_btn(c["back_lang"]), callback_data="back:lang")]]
        )
        await safe_edit_or_reply(
            update,
            context,
            build_welcome_dob_text(first_name, lang),
            reply_markup=kb,
        )
        return DOB

    if target == "location":
        dob = context.user_data.get("dob", "")
        raw_loc = context.user_data.get("locality", "")
        display_loc = await render_localized_locality(raw_loc, lang) if raw_loc else None
        if display_loc:
            context.user_data["localized_locality"] = display_loc
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(bold_btn(c["back_dob"]), callback_data="back:dob")]]
        )
        await safe_edit_or_reply(
            update,
            context,
            build_location_step_text(lang, dob, display_loc=display_loc),
            reply_markup=kb,
        )
        return LOCATION

    return LANG


# ---------------------------------------------------------------------------
# Instant Sample Card, Rating, Translate & Erasure
# ---------------------------------------------------------------------------
async def _build_card_message_from_cache(
    cache: dict,
    lang: str,
    rasi: str,
    city: str,
    today_ist: date,
    show_gold_silver: bool = True,
    show_weather: bool = True,
    raw_locality: Optional[str] = None,
) -> str:
    wow = get_wow_label(lang)
    quote = get_quote_label(lang)
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    hdr = get_card_header(lang)

    deity_block = resolve_deity_day_blessing(cache, lang, today_ist)

    rasi_dict = cache.get(("RASI", rasi)) or cache.get(("RASI", "mesham")) or {}
    raw_wow = rasi_dict.get(lang) or defaults["wow"]
    wow_block = raw_wow.replace("🌟 <b>Rasi Guidance:</b>", f"✨ <b>{wow}:</b>")
    symbol_header = get_rasi_symbol_header(rasi, lang)
    wow_lines = wow_block.splitlines()
    for idx, line in enumerate(wow_lines):
        if line.lstrip().startswith("•"):
            wow_lines[idx] = f"• <b>{symbol_header}:</b>"
            break
    wow_block = "\n".join(wow_lines)
    wow_block = re.sub(
        r"•\s*<b>[^<]*?(?:Positives Today|நற்பலன்கள்|सकारात्मक संकेत|శుభ ఫలితాలు|ಸಕಾರಾತ್ಮಕ ಅಂಶಗಳು|അനുകൂല ഫലങ്ങൾ)[^<]*?</b>",
        f"• <b>{symbol_header}:</b>",
        wow_block,
    )

    ausp_dict = cache.get(("AUSPICIOUS", city)) or cache.get(("AUSPICIOUS", "chennai")) or {}
    raw_ausp = ausp_dict.get(lang) or defaults["ausp"]
    ausp_block = raw_ausp.replace("⏳ <b>Auspicious Window:</b>", "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b>")

    loc_for_display = raw_locality or city
    gold_block: Optional[str] = None
    if show_gold_silver:
        bullion_region = resolve_bullion_region(loc_for_display)
        gold_dict = (
            cache.get(("GOLD", bullion_region))
            or cache.get(("GOLD", "TAMIL_NADU"))
            or cache.get(("GOLD", city))
            or cache.get(("GOLD", "chennai"))
            or {}
        )
        gold_block = _format_localized_gold_block(gold_dict, loc_for_display, lang, today_ist)

    weather_block: Optional[str] = None
    if show_weather:
        live_weather = await fetch_live_locality_weather(loc_for_display, lang)
        if live_weather:
            weather_block = live_weather
        else:
            loc_key = normalize_locality_key(loc_for_display)
            weather_dict = (
                cache.get(("WEATHER", loc_key))
                or cache.get(("WEATHER", city))
                or cache.get(("WEATHER", "chennai"))
                or {}
            )
            w_val = weather_dict.get(lang)
            loc_label = await render_localized_locality(loc_for_display, lang)
            if w_val:
                weather_block = re.sub(r"\[[^\]]+\]", f"[{loc_label}]", w_val, count=1)
            else:
                weather_block = defaults["weather"].replace("🌦 <b>Weather", f"🌦 <b>Weather [{loc_label}]")

    quote_dict = cache.get(("QUOTE", "TODAY")) or {}
    raw_quote = quote_dict.get(lang) or defaults["quote"]
    quote_block = raw_quote.replace("🪷 <b>Divine Quote:</b>", f"🌟 <b>{quote}:</b>")

    sections = [deity_block, wow_block, ausp_block]
    if gold_block:
        sections.append(gold_block)
    if weather_block:
        sections.append(weather_block)
    sections.append(quote_block)

    return f"{hdr}" + "\n\n".join(sections)


async def send_sample_card_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data["pre_card_mode"] = False
    context.user_data.pop("confirm_msg_id", None)
    context.user_data.pop("profile_panel_msg_id", None)

    user = query.from_user if query else update.effective_user
    telegram_id = user.id
    today_ist = datetime.now(IST).date()

    sub = {}
    rows = []
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM subscribers WHERE telegram_id = $1;", telegram_id)
            sub = record_to_dict(row)
            rows = await conn.fetch(
                "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                today_ist,
            )
            if not rows:
                rows = await conn.fetch(
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache ORDER BY edition_date DESC LIMIT 60;"
                )
    except Exception as exc:
        logger.warning("Sample card DB/cache fallback: %s", exc)

    lang = sub.get("preferred_language") or context.user_data.get("lang") or "en"
    rasi = (sub.get("rasi") or context.user_data.get("rasi") or "mesham").lower()
    raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality") or "chennai"
    loc_val = await render_localized_locality(raw_loc, lang)
    context.user_data["localized_locality"] = loc_val
    city = normalize_city_key(raw_loc)
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
    cache = {(r["bucket_type"], r["bucket_key"]): parse_payload_dict(r["payload"]) for r in rows}

    message_text = await _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        today_ist,
        show_gold_silver=show_gold,
        show_weather=show_weather,
        raw_locality=raw_loc,
    )
    kb = build_daily_action_keyboard(telegram_id, lang, str(today_ist))
    await send_card_with_deity_image(update, context, message_text, kb, target_date=today_ist)


async def translate_card_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()

    parts = query.data.split(":")
    target_lang = parts[1] if len(parts) > 1 else "en"
    edition_str = parts[2] if len(parts) > 2 else str(datetime.now(IST).date())
    telegram_id = query.from_user.id

    if target_lang == "restore":
        lang, sub = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
        rasi = (sub.get("rasi") or context.user_data.get("rasi") or "mesham").lower()
        raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality") or "chennai"
        city = normalize_city_key(raw_loc)
        show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
        try:
            ed_date = datetime.strptime(edition_str, "%Y-%m-%d").date()
        except Exception:
            ed_date = datetime.now(IST).date()
        rows = []
        try:
            pool = await get_db_pool()
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                    ed_date,
                )
        except Exception:
            rows = []
        cache = {(r["bucket_type"], r["bucket_key"]): parse_payload_dict(r["payload"]) for r in rows}
        restored_text = await _build_card_message_from_cache(
            cache,
            lang,
            rasi,
            city,
            ed_date,
            show_gold_silver=show_gold,
            show_weather=show_weather,
            raw_locality=raw_loc,
        )
        restored_kb = build_daily_action_keyboard(telegram_id, lang, edition_str)
        if query.message and getattr(query.message, "caption", None):
            try:
                await query.message.edit_caption(
                    caption=restored_text[:1024],
                    parse_mode=ParseMode.HTML,
                    reply_markup=restored_kb,
                )
                return
            except BadRequest:
                pass
        if query.message and getattr(query.message, "text", None):
            try:
                await query.message.edit_text(
                    text=restored_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=restored_kb,
                )
                return
            except BadRequest:
                pass
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=restored_text,
            parse_mode=ParseMode.HTML,
            reply_markup=restored_kb,
        )
        return

    src_html = ""
    if query.message:
        src_html = query.message.caption_html or query.message.text_html or query.message.caption or query.message.text or ""

    plain_src = re.sub(r"<[^>]+>", "", src_html).strip()
    translated_plain = await translate_text_resilient(
        plain_src, "auto", target_lang, allow_phonetic_fallback=False
    )

    c = copy_for(target_lang)
    close_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn(c["btn_close_translation"]), callback_data=f"translate:restore:{edition_str}")]]
    )

    if query.message and getattr(query.message, "caption", None):
        caption_body = f"🌐 <b>English Translation</b>\n\n{translated_plain}"[:1024]
        try:
            await query.message.edit_caption(
                caption=caption_body,
                parse_mode=ParseMode.HTML,
                reply_markup=close_kb,
            )
            return
        except BadRequest as exc:
            logger.debug("edit_caption translation fallback: %s", exc)

    if query.message and getattr(query.message, "text", None):
        try:
            await query.message.edit_text(
                text=f"🌐 <b>English Translation</b>\n\n{translated_plain}",
                parse_mode=ParseMode.HTML,
                reply_markup=close_kb,
            )
            return
        except BadRequest as exc:
            logger.debug("edit_text translation fallback: %s", exc)

    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=f"🌐 <b>English Translation</b>\n\n{translated_plain}",
        parse_mode=ParseMode.HTML,
        reply_markup=close_kb,
    )


async def _erase_subscriber_records(telegram_id: int) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM daily_deliveries WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM message_ratings WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM support_ticket_replies WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM admin_support_drafts WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM support_tickets WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM support_feedback WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM subscribers WHERE telegram_id = $1;", telegram_id)
    except Exception as exc:
        logger.error("DPDPA erasure error for uid=%s: %s", telegram_id, exc)


async def delete_data_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    telegram_id = update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    await _erase_subscriber_records(telegram_id)
    context.user_data.clear()
    await update.message.reply_text(f"{hdr}{c['erased_msg']}", parse_mode=ParseMode.HTML)


async def delete_data_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    telegram_id = query.from_user.id if query else update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    c = copy_for(lang)
    hdr = get_card_header(lang)

    await _erase_subscriber_records(telegram_id)
    context.user_data.clear()
    await safe_edit_or_reply(update, context, f"{hdr}{c['erased_msg']}", reply_markup=None)


# ---------------------------------------------------------------------------
# Health HTTP Server (Render / Cloud Keepalive)
# ---------------------------------------------------------------------------
async def _health_handler(request: web.Request) -> web.Response:
    return web.Response(text="OK", status=200)


async def start_health_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", _health_handler)
    app.router.add_get("/health", _health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("Health HTTP server listening on 0.0.0.0:%s", PORT)
    return runner


# ---------------------------------------------------------------------------
# Application Builder & Runner
# ---------------------------------------------------------------------------
async def _post_init(application: Application) -> None:
    await ensure_subscribers_schema()


async def _post_shutdown(application: Application) -> None:
    global DB_POOL
    if DB_POOL and not DB_POOL._closed:
        await DB_POOL.close()
        DB_POOL = None


def build_application() -> Application:
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )

    # Diagnostic trace in group -1 so it never blocks or intercepts any handler
    app.add_handler(TypeHandler(Update, log_incoming_update_trace), group=-1)

    conv_handler = ConversationHandler(
        entry_points=[
            CommandHandler("start", start_onboarding),
            CallbackQueryHandler(start_edit_field, pattern=r"^editfield:"),
            CallbackQueryHandler(open_help_feedback_panel, pattern=r"^menu:help_feedback$"),
            CallbackQueryHandler(user_support_reply_action_callback, pattern=r"^usr_sup_rp:"),
        ],
        states={
            LANG: [
                CallbackQueryHandler(set_language_callback, pattern=r"^lang:"),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
            ],
            DOB: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_dob_message),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
            ],
            LOCATION: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_location_message),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
            ],
            RASI: [
                CallbackQueryHandler(set_rasi_callback, pattern=r"^rasi:"),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
            ],
            EDIT_VALUE: [
                CallbackQueryHandler(finish_edit_callback, pattern=r"^editval_(lang|rasi):"),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_free_text_input),
            ],
            FEEDBACK_TEXT: [
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_help_feedback_message),
            ],
            FOLLOWUP_TEXT: [
                CallbackQueryHandler(user_support_reply_action_callback, pattern=r"^usr_sup_"),
                CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_user_followup_message),
            ],
        },
        fallbacks=[
            CommandHandler("start", start_onboarding),
            CommandHandler("delete_data", delete_data_command),
            CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
        ],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)

    # Admin two-way support command, inline support callbacks & reply/guided handler
    app.add_handler(CommandHandler("reply", admin_reply_command))
    app.add_handler(
        CallbackQueryHandler(
            admin_support_action_callback,
            pattern=r"^sup_(?:tr|rp|ok|ed|en|prev|csat)(?:_close|_cancel|_retry|:|$)",
        )
    )
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            admin_reply_to_forwarded_message,
        ),
        group=1,
    )
    # User-side support reply lifecycle callbacks (Reply / Resolved / CSAT / Back outside active conversation)
    app.add_handler(
        CallbackQueryHandler(
            user_support_reply_action_callback,
            pattern=r"^usr_sup_(?:rp|res|csat|back):",
        )
    )
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_free_text_input,
        ),
        group=2,
    )

    # Standalone panel / card / action callbacks outside active conversation
    app.add_handler(CallbackQueryHandler(open_profile_panel, pattern=r"^panel:(profile|settings)$"))
    app.add_handler(CallbackQueryHandler(open_gold_weather_panel, pattern=r"^panel:gold_weather$"))
    app.add_handler(CallbackQueryHandler(toggle_gold_weather_callback, pattern=r"^toggle_gw:(gold|weather)$"))
    app.add_handler(CallbackQueryHandler(open_other_services_panel, pattern=r"^menu:other_services$"))
    app.add_handler(CallbackQueryHandler(open_help_feedback_panel, pattern=r"^menu:help_feedback$"))
    app.add_handler(CallbackQueryHandler(open_dpdpa_panel, pattern=r"^panel:dpdpa$"))
    app.add_handler(CallbackQueryHandler(confirm_delete_callback, pattern=r"^action:confirm_delete$"))
    app.add_handler(CallbackQueryHandler(delete_data_callback, pattern=r"^action:delete_data$"))
    app.add_handler(CallbackQueryHandler(send_sample_card_callback, pattern=r"^send_sample_now$"))
    app.add_handler(CallbackQueryHandler(translate_card_callback, pattern=r"^translate:"))
    app.add_handler(CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"))

    app.add_handler(CommandHandler("delete_data", delete_data_command))

    # Admin reply to forwarded message / free-text handler outside conversation state
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_free_text_input))

    return app


async def _run_async() -> None:
    health_runner = await start_health_server()
    app = build_application()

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
    logger.info("AURA Telegram bot polling started.")

    try:
        await stop_event.wait()
    finally:
        logger.info("Shutting down AURA bot...")
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()
        await health_runner.cleanup()


def main() -> None:
    asyncio.run(_run_async())


if __name__ == "__main__":
    main()
