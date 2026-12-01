import os
import re
import json
import time
import signal
import random
import asyncio
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from datetime import datetime, date, timezone, timedelta
from typing import Optional

import aiohttp
import asyncpg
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

# ---------------------------------------------------------------------------
# Logging & Configuration
# ---------------------------------------------------------------------------
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("aura_bot")

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
PORT = int(os.environ.get("PORT", "10000"))

UPI_GATEWAY_CHECKOUT_URL = os.environ.get("UPI_GATEWAY_CHECKOUT_URL", "https://example.com/upi")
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
LANG, DOB, LOCATION, RASI, EDIT_VALUE, FEEDBACK_TEXT = range(6)

DIVIDER_LINE = "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"

CARD_HEADERS = {
    "en": f"<b>ॐ AURA | Daily Morning Grace &amp; Divine Blessings ॐ</b>\n{DIVIDER_LINE}",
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
        "kn": "ಕೋಲ್ಕತ್ತಾ",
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

LOCALIZED_CARD_DEFAULTS = {
    "en": {
        "deity": "🪔 <b>Daily Blessing:</b> Om Namah Shivaya",
        "wow": "✨ <b>WoW [Words of Wisdom]:</b> Stay steady and focused today.",
        "ausp": "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b> Morning 06:00–07:30 AM",
        "gold": "🟡 <b>Gold Rate ⚪️ Silver Rate [As of {date}]:</b> Updating shortly",
        "weather": "🌦 <b>Weather [Plan Your Day]:</b> Pleasant morning breeze",
        "quote": '🌟 <b>Quote:</b>\n"You have a right to perform your prescribed duty, but never to its fruits." — <i>Bhagavad Gita (2.47)</i>',
    },
    "ta": {
        "deity": "🪔 <b>தினசரி ஆசீர்வாதம்:</b> ஓம் நம சிவாய",
        "wow": "✨ <b>WoW [ஞான மொழிகள்]:</b> இன்று அமைதியுடனும் தெளிவான கவனத்துடனும் செயல்படுங்கள்.",
        "ausp": "⏰ <b>நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]:</b> காலை 06:00–07:30 AM",
        "gold": "🟡 <b>தங்கம் விலை ⚪️ வெள்ளி விலை [{date} நிலவரப்படி]:</b> விரைவில் புதுப்பிக்கப்படும்",
        "weather": "🌦 <b>வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]:</b> இனிமையான காலை தென்றல்",
        "quote": '🌟 <b>பொன்மொழி:</b>\n"கடமையைச் செய்வதற்கே உனக்கு அதிகாரம் உண்டு; அதன் பலன்களில் ஒருபோதும் இல்லை." — <i>பகவத் கீதை (2.47)</i>',
    },
    "hi": {
        "deity": "🪔 <b>दैनिक आशीर्वाद:</b> ॐ नमः शिवाय",
        "wow": "✨ <b>WoW [ज्ञान की बातें]:</b> आज शांत मन और एकाग्रता के साथ आगे बढ़ें।",
        "ausp": "⏰ <b>शुभ समय [अपने निर्णयों की योजना बनाएं]:</b> प्रातः 06:00–07:30 AM",
        "gold": "🟡 <b>सोना भाव ⚪️ चांदी भाव [{date} तक]:</b> शीघ्र अपडेट हो रहा है",
        "weather": "🌦 <b>मौसम [दिन की योजना]:</b> सुहावनी सुबह की हवा",
        "quote": '🌟 <b>अनमोल वचन:</b>\n"कर्म करने में ही तुम्हारा अधिकार है, उसके फलों में कभी नहीं।" — <i>भगवद्गीता (2.47)</i>',
    },
    "te": {
        "deity": "🪔 <b>రోజువారీ ఆశీర్వాదం:</b> ఓం నమః శివాయ",
        "wow": "✨ <b>WoW [జ్ఞాన వాక్కులు]:</b> నేడు ప్రశాంతంగా మరియు స్పష్టమైన దృష్టితో ముందుకు సాగండి.",
        "ausp": "⏰ <b>శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]:</b> ఉదయం 06:00–07:30 AM",
        "gold": "🟡 <b>బంగారం ధర ⚪️ వెండి ధర [{date} నాటికి]:</b> త్వరలో నవీకరించబడుతుంది",
        "weather": "🌦 <b>వాతావరణం [రోజు ప్రణాళిక]:</b> ఆహ్లాదకరమైన ఉదయపు గాలి",
        "quote": '🌟 <b>సూక్తి:</b>\n"నీ విధిని నిర్వర్తించే హక్కు మాత్రమే నీకు ఉంది, ఫలితాలపై ఎన్నడూ లేదు." — <i>భగవద్గీత (2.47)</i>',
    },
    "kn": {
        "deity": "🪔 <b>ದೈನಂದಿನ ಆಶೀರ್ವಾದ:</b> ಓಂ ನಮಃ ಶಿವಾಯ",
        "wow": "✨ <b>WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]:</b> ಇಂದು ಶಾಂತವಾಗಿ ಮತ್ತು ಸ್ಪಷ್ಟ ಗಮನದಿಂದ ಮುನ್ನಡೆಯಿರಿ.",
        "ausp": "⏰ <b>ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]:</b> ಬೆಳಿಗ್ಗೆ 06:00–07:30 AM",
        "gold": "🟡 <b>ಚಿನ್ನ ದರ ⚪️ ಬೆಳ್ಳಿ ದರ [{date} ರಂತೆ]:</b> ಶೀಘ್ರದಲ್ಲೇ ನವೀಕರಿಸಲಾಗುವುದು",
        "weather": "🌦 <b>ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]:</b> ಆಹ್ಲಾದಕರ ಮುಂಜಾನೆಯ ಗಾಳಿ",
        "quote": '🌟 <b>ನುಡಿಮುತ್ತು:</b>\n"ನಿನ್ನ ಕರ್ತವ್ಯವನ್ನು ಮಾಡಲು ಮಾತ್ರ ನಿನಗೆ ಹಕ್ಕಿದೆ, ಅದರ ಫಲಗಳ ಮೇಲೆ ಎಂದಿಗೂ ಇಲ್ಲ." — <i>ಭಗವದ್ಗೀತೆ (2.47)</i>',
    },
    "ml": {
        "deity": "🪔 <b>ദൈനംദിന അനുഗ്രഹം:</b> ഓം നമഃ ശിവായ",
        "wow": "✨ <b>WoW [ജ്ഞാനവാക്കുകൾ]:</b> ഇന്ന് ശാന്തമായും വ്യക്തമായ ശ്രദ്ധയോടെയും മുന്നോട്ട് പോകുക.",
        "ausp": "⏰ <b>ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]:</b> രാവിലെ 06:00–07:30 AM",
        "gold": "🟡 <b>സ്വർണ്ണ നിരക്ക് ⚪️ വെള്ളി നിരക്ക് [{date} പ്രകാരം]:</b> ഉടൻ അപ്‌ഡേറ്റ് ചെയ്യുന്നതാണ്",
        "weather": "🌦 <b>കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]:</b> പ്രസന്നമായ പ്രഭാത കാറ്റ്",
        "quote": '🌟 <b>സന്ദേശം:</b>\n"കർമ്മം ചെയ്യാൻ മാത്രമേ നിനക്ക് അധികാരമുള്ളൂ, അതിന്റെ ഫലങ്ങളിലൊരിക്കലുമില്ല." — <i>ഭഗവദ്ഗീത (2.47)</i>',
    },
}

# Regional words preserved per user research; English (en) uses standard English zodiac names;
# regional values contain only the regional Rasi word (no parenthetical suffix).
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
        "b1": "• 🪔 {blessing_with} 🛕 Temple &amp; Occasion Alerts",
        "b2": "• ✨ {wow}",
        "b3": "• ⏰ Auspicious Timing [Plan Your Decisions]",
        "b4": "• 🟡 {gold_rate} ⚪️ {silver_rate}",
        "b5": "• 🌦 Weather [Plan Your Day]",
        "b6": "• 🌟 {quote}",
        "step1": "<b>Step 1 of 3</b> — Enter your Date of Birth (e.g., <code>15-08-1985</code>):",
        "invalid_dob": "Please enter a valid Date of Birth in <code>DD-MM-YYYY</code> format (e.g., <code>15-08-1985</code>):",
        "underage_18": "⚠️ This service is only available for users aged 18 and above.",
        "step2": (
            "<b>Step 2 of 3</b> — Enter your Locality &amp; City (or just your City):\n"
            "<i>Example: <code>Bandra, Mumbai</code> or <code>Connaught Place, Delhi</code> or <code>Indiranagar, Bangalore</code> or <code>Adyar, Chennai</code> (<code>Mumbai</code> or <code>Delhi</code> or <code>Bangalore</code> or <code>Chennai</code>).\n"
            "Why? Adding your locality gives sharper local weather &amp; rain updates.</i>"
        ),
        "invalid_loc": "Please enter your Locality &amp; City (e.g., <code>Bandra, Mumbai</code>, <code>Connaught Place, Delhi</code>, <code>Indiranagar, Bangalore</code>, or <code>Adyar, Chennai</code>):",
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
        "lbl_gold_weather": "Gold &amp; Weather",
        "lbl_gold_silver_toggle": "Gold &amp; Silver Rate",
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
        "profile_title": "👤 <b>Your Profile &amp; Preferences</b>",
        "other_title": "📣 <b>Other Services</b>",
        "other_body": "• Daily Panchang, Rasi, Gold Rate / Silver Rate &amp; Local Weather telemetry.\n• Tap below to return to your daily card.",
        "help_title": "💬 <b>Help & Feedback</b>",
        "help_prompt": "Type your feedback, question, or support request right here in chat and send it.",
        "help_received": "🙏 <b>Thank you!</b> Your message has been received and logged under Ticket <code>{ticket_id}</code>.",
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
        "b1": "• 🪔 {blessing_with} 🛕 கோவில் &amp; விசேஷ அறிவிப்புகள்",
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
        "lbl_gold_weather": "தங்கம் &amp; வானிலை",
        "lbl_gold_silver_toggle": "தங்கம் &amp; வெள்ளி விலை",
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
        "profile_title": "👤 <b>உங்கள் சுயவிவரம் &amp; விருப்பங்கள்</b>",
        "other_title": "📣 <b>மற்ற சேவைகள்</b>",
        "other_body": "• தினசரி பஞ்சாங்கம், ராசி, தங்கம் விலை / வெள்ளி விலை &amp; உள்ளூர் வானிலை விவரங்கள்.\n• அட்டைக்குத் திரும்ப கீழே உள்ள பொத்தானைத் தட்டவும்.",
        "help_title": "💬 <b>உதவி & கருத்து</b>",
        "help_prompt": "உங்கள் கருத்து, கேள்வி அல்லது உதவி கோரிக்கையை இங்கே நேரடியாக தட்டச்சு செய்து அனுப்பவும்.",
        "help_received": "🙏 <b>நன்றி!</b> உங்கள் செய்தி பெறப்பட்டு <code>{ticket_id}</code> என்ற டிக்கெட்டில் பதிவு செய்யப்பட்டுள்ளது.",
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
        "lbl_gold_weather": "सोना &amp; मौसम",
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
        "help_received": "🙏 <b>धन्यवाद!</b> आपका संदेश प्राप्त हो गया है और टिकट <code>{ticket_id}</code> के तहत दर्ज कर लिया गया है।",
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
        "b1": "• 🪔 {blessing_with} 🛕 ఆలయ &amp; ప్రత్యేక విశేషాలు",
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
            "ఎందుకు? ప్రాంతం చేరిస్తే స్థానిక వాతావరణ &amp; వర్ష సమాచారం మరింత ఖచ్చితంగా ఉంటుంది.</i>"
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
        "lbl_gold_weather": "బంగారం &amp; వాతావరణం",
        "lbl_gold_silver_toggle": "బంగారం &amp; వెండి ధర",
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
        "profile_title": "👤 <b>మీ ప్రొఫైల్ &amp; ప్రాధాన్యతలు</b>",
        "other_title": "📣 <b>ఇతర సేవలు</b>",
        "other_body": "• రోజువారీ పంచాంగం, రాశి, బంగారం ధర / వెండి ధర &amp; స్థానిక వాతావరణ సమాచారం.",
        "help_title": "💬 <b>సహాయం & అభిప్రాయం</b>",
        "help_prompt": "మీ అభిప్రాయం, ప్రశ్న లేదా సహాయ అభ్యర్థనను ఇక్కడే చాట్‌లో టైప్ చేసి పంపండి.",
        "help_received": "🙏 <b>ధన్యవాదాలు!</b> మీ సందేశం అందింది మరియు <code>{ticket_id}</code> టికెట్ కింద నమోదు చేయబడింది.",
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
        "b1": "• 🪔 {blessing_with} 🛕 ದೇವಾಲಯ &amp; ವಿಶೇಷ ಮಾಹಿತಿ",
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
        "lbl_gold_weather": "ಚಿನ್ನ &amp; ಹವಾಮಾನ",
        "lbl_gold_silver_toggle": "ಚಿನ್ನ &amp; ಬೆಳ್ಳಿ ದರ",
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
        "help_title": "💬 <b>ಬೆಂಬಲ &amp; ಪ್ರತಿಕ್ರಿಯೆ</b>",
        "help_prompt": "ನಿಮ್ಮ ಪ್ರತಿಕ್ರಿಯೆ, ಪ್ರಶ್ನೆ ಅಥವಾ ಸಹಾಯ ವಿನಂತಿಯನ್ನು ಇಲ್ಲಿಯೇ ಚಾಟ್‌ನಲ್ಲಿ ಟೈಪ್ ಮಾಡಿ ಕಳುಹಿಸಿ.",
        "help_received": "🙏 <b>ಧನ್ಯವಾದಗಳು!</b> ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಸ್ವೀಕರಿಸಲಾಗಿದೆ ಮತ್ತು ಟಿಕೆಟ್ <code>{ticket_id}</code> ಅಡಿಯಲ್ಲಿ ದಾಖಲಿಸಲಾಗಿದೆ.",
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
        "b1": "• 🪔 {blessing_with} 🛕 ക്ഷേത്ര &amp; വിശേഷ അറിയിപ്പുകൾ",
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
        "lbl_gold_weather": "സ്വർണ്ണം &amp; കാലാവസ്ഥ",
        "lbl_gold_silver_toggle": "സ്വർണ്ണ &amp; വെള്ളി നിരക്ക്",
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
        "other_body": "• ദൈനംദിന പഞ്ചാംഗം, രാശി, സ്വർണ്ണ നിരക്ക് / വെള്ളി നിരക്ക് &amp; പ്രാദേശിക കാലാവസ്ഥ വിവരങ്ങൾ.",
        "help_title": "💬 <b>സഹായവും പ്രതികരണവും</b>",
        "help_prompt": "നിങ്ങളുടെ അഭിപ്രായം, ചോദ്യം അല്ലെങ്കിൽ സഹായ അഭ്യർത്ഥന ഇവിടെത്തന്നെ ചാറ്റിൽ ടൈപ്പ് ചെയ്ത് അയയ്ക്കുക.",
        "help_received": "🙏 <b>നന്ദി!</b> നിങ്ങളുടെ സന്ദേശം ലഭിക്കുകയും <code>{ticket_id}</code> ടിക്കറ്റിൽ രേഖപ്പെടുത്തുകയും ചെയ്തിട്ടുണ്ട്.",
        "dpdpa_title": "🔒 <b>സ്വകാര്യത &amp; ഡാറ്റ (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>യോഗ്യത:</b> <b>18 വയസ്സും അതിൽ കൂടുതലുമുള്ളവർക്ക് (18+)</b> മാത്രം.\n"
            "• <b>സൂക്ഷിക്കുന്ന വിവരങ്ങൾ:</b> പേര്, ഭാഷ, ജനനത്തീയതി (18+ സ്ഥിരീകരിച്ചത്), പ്രദേശം/നഗരം, രാശി, സ്വർണ്ണം/കാലാവസ്ഥ മുൻഗണനകൾ, നിങ്ങളുടെ സഹായ സന്ദേശങ്ങൾ.\n"
            "• <b>ഉദ്ദേശ്യം:</b> രാവിലെ 04:30 AM IST AURA കാർഡ് വ്യക്തിഗതമാക്കുന്നതിനും സഹായത്തിനും.\n"
            "• <b>നിങ്ങളുടെ അവകാശങ്ങൾ:</b> പ്രൊഫൈലിൽ മാറ്റാം അല്ലെങ്കിൽ <b>എന്റെ ഡാറ്റ നീക്കം ചെയ്യുക</b> / /delete_data വഴി പൂർണ്ണമായി നീക്കം ചെയ്യാം."
        ),
        "confirm_delete_body": "⚠️ <b>ഡാറ്റ നീക്കം സ്ഥിരീകരണം (DPDPA 2023):</b>\nനിങ്ങളുടെ പ്രൊഫൈൽ, മുൻഗണനകൾ, രേഖകൾ എന്നിവ ശാശ്വതമായി നീക്കം ചെയ്യപ്പെടും.",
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
    ("preferred_language", "VARCHAR(16) DEFAULT 'en'"),
    ("category", "VARCHAR(64) DEFAULT 'help_feedback'"),
    ("message_text", "TEXT"),
    ("status", "VARCHAR(24) DEFAULT 'open'"),
    ("email_dispatched", "BOOLEAN DEFAULT FALSE"),
    ("created_at", "TIMESTAMPTZ DEFAULT NOW()"),
    ("closed_at", "TIMESTAMPTZ"),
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
    emblem, glyph = RASI_SYMBOLS.get(code, ("✨", ""))
    symbols = "/".join(part for part in (emblem, glyph) if part)
    return f"{symbols} {name_label}".strip() if symbols else name_label


def normalize_city_key(raw_city: Optional[str]) -> str:
    city_part = raw_city.split(",")[-1].strip().lower() if raw_city else "chennai"
    cleaned = re.sub(r"[^a-z0-9]+", "_", city_part).strip("_")
    return cleaned or "chennai"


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


async def translate_text_resilient(text: str, source_lang: str, target_lang: str) -> str:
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
                out_chunk = await _single_endpoint_translate(session, chunk, src, tgt)
                if out_chunk and out_chunk.strip():
                    break
                await asyncio.sleep(0.4 * (2 ** attempt) + random.uniform(0.05, 0.2))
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
    """Renders locality/city cleanly in target_lang using curated mappings first, then resilient translation."""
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
            translated = await translate_text_resilient(part, "auto", tgt)
            clean_part = (translated or part).strip() or part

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
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]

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

    return defaults["deity"]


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
            email_dispatched BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            closed_at TIMESTAMPTZ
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
            logger.info(
                "Database schema verified successfully. subscribers=%s | support_tickets=%s",
                sorted(cols),
                sorted(tkt_cols),
            )
    except Exception as exc:
        logger.warning("Schema check notice: %s", exc)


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
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        cols = await _reconcile_support_tickets_columns(conn)
        candidate = {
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
        ins_cols: list[str] = []
        placeholders: list[str] = []
        params: list[object] = []
        for k, v in candidate.items():
            if k in cols:
                ins_cols.append(k)
                params.append(v)
                placeholders.append(f"${len(params)}")
        if "created_at" in cols:
            ins_cols.append("created_at")
            placeholders.append("NOW()")
        sql = f"INSERT INTO support_tickets ({', '.join(ins_cols)}) VALUES ({', '.join(placeholders)});"
        await conn.execute(sql, *params)


async def _lookup_ticket_in_db(ticket_id: str) -> Optional[dict]:
    norm_id = (ticket_id or "").strip().upper()
    if not norm_id:
        return None
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        cols = await _reconcile_support_tickets_columns(conn)
        if "ticket_id" not in cols:
            return None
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
        return record_to_dict(row) if row else None


async def _mark_ticket_replied_in_db(
    ticket_id: Optional[str],
    telegram_id: int,
) -> None:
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

    message_text = _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        target_date,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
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
) -> Optional[int]:
    """Delivers the daily card with deity image, clears older cards, tracks delivery, and returns msg_id."""
    if context is not None:
        context.user_data["pre_card_mode"] = False
        context.user_data.pop("confirm_msg_id", None)

    message_text = _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        target_date,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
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
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache ORDER BY edition_date DESC LIMIT 30;"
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
    english_translation = (
        await translate_text_resilient(feedback_body, lang, "en")
        if lang != "en"
        else feedback_body
    )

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
    except Exception as exc:
        logger.warning("Support feedback/ticket DB insert notice (%s): %s", ticket_id, exc)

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
                if lang != "en" and english_translation
                else ""
            )
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=(
                    f"📩 <b>AURA Help &amp; Feedback</b>\n"
                    f"• <b>Ticket ID:</b> <code>{ticket_id}</code>\n"
                    f"• <b>User ID:</b> <code>{telegram_id}</code> ({username})\n"
                    f"• <b>Lang:</b> {lang_eng_name} ({lang})\n"
                    f"• <b>Email Alert:</b> {'Sent ✅' if email_sent else 'Skipped'}\n\n"
                    f"<b>Original Message:</b>\n{feedback_body}"
                    f"{translation_section}\n\n"
                    f"<i>Reply to this message or use /reply {ticket_id} &lt;message&gt;</i>"
                ),
                parse_mode=ParseMode.HTML,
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


async def _deliver_bilingual_support_reply(
    bot,
    target_uid: int,
    english_reply: str,
    preferred_lang: Optional[str] = None,
    ticket_id: Optional[str] = None,
) -> tuple[bool, str, str]:
    db_lang, _ = await _get_user_lang_and_row(target_uid, preferred_lang or "en")
    user_lang = (preferred_lang or db_lang or "en").split("-")[0].lower()
    if user_lang not in LANGUAGES:
        user_lang = "en"

    if user_lang != "en":
        localized_reply = await translate_text_resilient(english_reply, "en", user_lang)
        if localized_reply and localized_reply.strip() != english_reply.strip():
            # Regional language first, followed by English
            body = f"{localized_reply}\n\n<b>English:</b>\n{english_reply}"
        else:
            body = english_reply
    else:
        body = english_reply

    footer = f"\n\n<i>Ticket: <code>{ticket_id}</code></i>" if ticket_id else ""
    try:
        await bot.send_message(
            chat_id=target_uid,
            text=f"💬 <b>AURA Support Reply:</b>\n{body}{footer}",
            parse_mode=ParseMode.HTML,
        )
        return True, user_lang, ""
    except Exception as exc:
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
        try:
            tkt_row = await _lookup_ticket_in_db(resolved_ticket_id)
        except Exception as exc:
            logger.warning("Ticket DB lookup failed for %s: %s", resolved_ticket_id, exc)
            tkt_row = None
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
    )
    if ok:
        try:
            await _mark_ticket_replied_in_db(resolved_ticket_id, target_uid)
        except Exception as exc:
            logger.warning("Failed marking ticket replied (%s): %s", resolved_ticket_id, exc)
        label = resolved_ticket_id or str(target_uid)
        await update.message.reply_text(f"✅ Sent to {label} ({user_lang}).")
    else:
        await update.message.reply_text(f"⚠️ Failed to send to {resolved_ticket_id or target_uid}: {err}")


async def admin_reply_to_forwarded_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    admin_chat_id, admin_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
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
    if not update.message.reply_to_message:
        return

    english_reply = (update.message.text or "").strip()
    if not english_reply:
        await update.message.reply_text("⚠️ Please type a non-empty text reply when replying to a support ticket.")
        return

    extracted_tkt, extracted_uid = _extract_ticket_and_uid_from_admin_reply(update)
    resolved_lang: Optional[str] = None
    target_uid: Optional[int] = extracted_uid

    if extracted_tkt:
        try:
            tkt_row = await _lookup_ticket_in_db(extracted_tkt)
            if tkt_row:
                target_uid = int(tkt_row["telegram_id"])
                resolved_lang = tkt_row.get("preferred_language") or "en"
        except Exception as exc:
            logger.warning("Ticket lookup on forwarded reply (%s): %s", extracted_tkt, exc)

    if not target_uid:
        await update.message.reply_text(
            "⚠️ Could not find a valid Ticket ID or User ID on the replied message. "
            "Reply directly to a forwarded 'AURA Help & Feedback' message or use /reply TKT-YYYYMMDD-XXXX <message>."
        )
        return

    ok, user_lang, err = await _deliver_bilingual_support_reply(
        context.bot,
        target_uid,
        english_reply,
        preferred_lang=resolved_lang,
        ticket_id=extracted_tkt,
    )
    if ok:
        try:
            await _mark_ticket_replied_in_db(extracted_tkt, target_uid)
        except Exception as exc:
            logger.warning("Failed marking ticket replied on forwarded message (%s): %s", extracted_tkt, exc)
        label = extracted_tkt or str(target_uid)
        await update.message.reply_text(f"✅ Delivered reply to {label} ({user_lang}).")
    else:
        await update.message.reply_text(f"⚠️ Failed to deliver reply to {extracted_tkt or target_uid}: {err}")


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
        if update.message and update.message.reply_to_message:
            await admin_reply_to_forwarded_message(update, context)
        return ConversationHandler.END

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
# (Daily 04:30 AM IST delivery is owned exclusively by build_daily_cache.py
# + broadcast_daily.py)
# ---------------------------------------------------------------------------
def _build_card_message_from_cache(
    cache: dict,
    lang: str,
    rasi: str,
    city: str,
    today_ist: date,
    show_gold_silver: bool = True,
    show_weather: bool = True,
) -> str:
    wow = get_wow_label(lang)
    quote = get_quote_label(lang)
    defaults = LOCALIZED_CARD_DEFAULTS.get(lang) or LOCALIZED_CARD_DEFAULTS["en"]
    hdr = get_card_header(lang)

    deity_block = resolve_deity_day_blessing(cache, lang, today_ist)

    rasi_dict = cache.get(("RASI", rasi)) or {}
    raw_wow = rasi_dict.get(lang) or defaults["wow"]
    wow_block = raw_wow.replace("🌟 <b>Rasi Guidance:</b>", f"✨ <b>{wow}:</b>")
    symbol_header = get_rasi_symbol_header(rasi, lang)
    wow_block = re.sub(
        r"•\s*<b>[^<]*?(?:Positives Today|நற்பலன்கள்|सकारात्मक संकेत|శుభ ఫలితాలు|ಸಕಾರಾತ್ಮಕ ಅಂಶಗಳು|അനുകൂല ഫലങ്ങൾ)[^<]*?</b>",
        f"• <b>{symbol_header}:</b>",
        wow_block,
    )

    ausp_dict = cache.get(("AUSPICIOUS", city)) or cache.get(("AUSPICIOUS", "chennai")) or {}
    raw_ausp = ausp_dict.get(lang) or defaults["ausp"]
    ausp_block = raw_ausp.replace("⏳ <b>Auspicious Timing", "⏰ <b>Auspicious Timing")

    gold_dict = cache.get(("GOLD_INR", "INDIA")) or {}
    gold_block = gold_dict.get(lang) or defaults["gold"].format(date=today_ist.strftime("%d %b %Y"))

    weather_dict = cache.get(("WEATHER", city)) or cache.get(("WEATHER", "chennai")) or {}
    weather_block = weather_dict.get(lang) or defaults["weather"]

    quote_dict = cache.get(("QUOTE", "TODAY")) or {}
    raw_quote = quote_dict.get(lang) or defaults["quote"]
    quote_block = raw_quote.replace(f"✨ <b>{wow}:</b>", f"🌟 <b>{quote}:</b>").replace(
        "✨ <b>WoW [Words of Wisdom]:</b>", f"🌟 <b>{quote}:</b>"
    )

    sections = [deity_block, wow_block, ausp_block]
    if show_gold_silver:
        sections.append(gold_block)
    if show_weather:
        sections.append(weather_block)
    sections.append(quote_block)

    return f"{hdr}" + "\n\n".join(sections)


async def send_sample_card_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    context.user_data.pop("editing_field", None)
    context.user_data.pop("awaiting_feedback", None)
    context.user_data["profile_dirty"] = False
    context.user_data["pre_card_mode"] = False
    context.user_data.pop("confirm_msg_id", None)
    context.user_data.pop("profile_panel_msg_id", None)

    telegram_id = update.effective_user.id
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
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache ORDER BY edition_date DESC LIMIT 30;"
                )
    except Exception as exc:
        logger.warning("Cache/DB lookup fallback in send_sample_card_callback: %s", exc)

    lang = sub.get("preferred_language") or context.user_data.get("lang") or "en"
    rasi = (sub.get("rasi") or "mesham").lower()
    raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality") or "chennai"
    city = normalize_city_key(raw_loc)
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
    context.user_data["lang"] = lang
    context.user_data["rasi"] = rasi
    context.user_data["locality"] = raw_loc

    cache = {(r["bucket_type"], r["bucket_key"]): parse_payload_dict(r["payload"]) for r in rows}
    message_text = _build_card_message_from_cache(
        cache,
        lang,
        rasi,
        city,
        today_ist,
        show_gold_silver=show_gold,
        show_weather=show_weather,
    )

    await send_card_with_deity_image(
        update,
        context,
        message_text,
        reply_markup=build_daily_action_keyboard(telegram_id, lang, str(today_ist)),
        target_date=today_ist,
    )


async def rating_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()
    try:
        parts = query.data.split(":", 2)
        if len(parts) != 3:
            return
        _, edition_date_str, score_str = parts
        score = int(score_str)
        edition_date = date.fromisoformat(edition_date_str)
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO message_ratings (telegram_id, edition_date, rating)
                VALUES ($1, $2, $3)
                ON CONFLICT (telegram_id, edition_date)
                DO UPDATE SET rating = EXCLUDED.rating;
                """,
                update.effective_user.id,
                edition_date,
                score,
            )
    except Exception as exc:
        logger.warning("Rating save skipped: %s", exc)


async def translate_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not query.message:
        return
    await query.answer()
    try:
        _, _, edition_date_str = query.data.split(":")
        edition_date = date.fromisoformat(edition_date_str)
    except Exception:
        edition_date = datetime.now(IST).date()

    telegram_id = update.effective_user.id

    sub = {}
    rows = []
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM subscribers WHERE telegram_id = $1;", telegram_id)
            sub = record_to_dict(row)
            rows = await conn.fetch(
                "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                edition_date,
            )
    except Exception as exc:
        logger.warning("Translate lookup fallback: %s", exc)

    rasi = (sub.get("rasi") or "mesham").lower()
    raw_loc = sub.get("locality") or sub.get("city") or context.user_data.get("locality") or "chennai"
    city = normalize_city_key(raw_loc)
    show_gold, show_weather = _resolve_gold_weather_flags(sub, context)
    cache = {(r["bucket_type"], r["bucket_key"]): parse_payload_dict(r["payload"]) for r in rows}

    en_text = _build_card_message_from_cache(
        cache,
        "en",
        rasi,
        city,
        edition_date,
        show_gold_silver=show_gold,
        show_weather=show_weather,
    )
    close_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(bold_btn("❌ Close Translation"), callback_data="close_translation")]]
    )
    await query.message.reply_text(en_text, parse_mode=ParseMode.HTML, reply_markup=close_kb)


async def close_translation_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    if query.message:
        try:
            await query.message.delete()
        except Exception:
            pass


async def delete_data_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    telegram_id = update.effective_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM subscribers WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM support_feedback WHERE telegram_id = $1;", telegram_id)
            try:
                await conn.execute("DELETE FROM support_tickets WHERE telegram_id = $1;", telegram_id)
                await conn.execute("DELETE FROM message_ratings WHERE telegram_id = $1;", telegram_id)
                await conn.execute("DELETE FROM daily_deliveries WHERE telegram_id = $1;", telegram_id)
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Delete data command DB error: %s", exc)

    context.user_data.clear()
    c = copy_for(lang)
    hdr = get_card_header(lang)
    await update.message.reply_text(f"{hdr}{c['erased_msg']}", parse_mode=ParseMode.HTML)


async def delete_data_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    telegram_id = query.from_user.id
    lang, _ = await _get_user_lang_and_row(telegram_id, context.user_data.get("lang", "en"))
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM subscribers WHERE telegram_id = $1;", telegram_id)
            await conn.execute("DELETE FROM support_feedback WHERE telegram_id = $1;", telegram_id)
            try:
                await conn.execute("DELETE FROM support_tickets WHERE telegram_id = $1;", telegram_id)
                await conn.execute("DELETE FROM message_ratings WHERE telegram_id = $1;", telegram_id)
                await conn.execute("DELETE FROM daily_deliveries WHERE telegram_id = $1;", telegram_id)
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Delete data callback DB error: %s", exc)

    context.user_data.clear()
    c = copy_for(lang)
    hdr = get_card_header(lang)
    await safe_edit_or_reply(update, context, f"{hdr}{c['erased_msg']}")


# ---------------------------------------------------------------------------
# Health Check & Polling Runner (Render — Dedicated to Live Chat & Cards)
# ---------------------------------------------------------------------------
async def health_handler(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "aura-telegram-bot"})


async def post_init(application: Application) -> None:
    await ensure_subscribers_schema()
    admin_chat_id, admin_err = _parse_admin_support_chat_id(ADMIN_SUPPORT_CHAT_ID)
    if admin_err:
        logger.warning("Support forwarding configuration notice: %s", admin_err)
    else:
        logger.info("Support forwarding configured for ADMIN_SUPPORT_CHAT_ID=%s", admin_chat_id)
    logger.info(
        "Render bot initialized for live chat, UI panels & instant cards "
        "(04:30 AM IST morning broadcast owned by build_daily_cache.py + broadcast_daily.py)."
    )


def build_application() -> Application:
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .read_timeout(90)
        .write_timeout(90)
        .connect_timeout(30)
        .post_init(post_init)
        .build()
    )

    # Diagnostic update trace in group=-2 so every incoming callback/message is logged first
    app.add_handler(TypeHandler(Update, log_incoming_update_trace), group=-2)

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start_onboarding)],
        states={
            LANG: [
                CallbackQueryHandler(set_language_callback, pattern=r"^lang:"),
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
        },
        fallbacks=[
            CommandHandler("start", start_onboarding),
            CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"),
        ],
        per_message=False,
    )

    # Priority group=-1 ensures panel/action buttons always respond even mid-conversation
    app.add_handler(CallbackQueryHandler(open_profile_panel, pattern=r"^(panel|menu):(profile|settings)$"), group=-1)
    app.add_handler(CallbackQueryHandler(open_gold_weather_panel, pattern=r"^panel:gold_weather$"), group=-1)
    app.add_handler(CallbackQueryHandler(toggle_gold_weather_callback, pattern=r"^toggle_gw:(gold|weather)$"), group=-1)
    app.add_handler(CallbackQueryHandler(open_other_services_panel, pattern=r"^menu:other_services$"), group=-1)
    app.add_handler(CallbackQueryHandler(open_help_feedback_panel, pattern=r"^menu:help_feedback$"), group=-1)
    app.add_handler(CallbackQueryHandler(open_dpdpa_panel, pattern=r"^panel:dpdpa$"), group=-1)
    app.add_handler(CallbackQueryHandler(confirm_delete_callback, pattern=r"^action:confirm_delete$"), group=-1)
    app.add_handler(CallbackQueryHandler(delete_data_callback, pattern=r"^action:delete_data$"), group=-1)
    app.add_handler(CallbackQueryHandler(send_sample_card_callback, pattern=r"^send_sample_now$"), group=-1)
    app.add_handler(CallbackQueryHandler(rating_callback, pattern=r"^rate:"), group=-1)
    app.add_handler(CallbackQueryHandler(translate_callback, pattern=r"^translate:"), group=-1)
    app.add_handler(CallbackQueryHandler(close_translation_callback, pattern=r"^close_translation$"), group=-1)

    # Primary conversation & fallback handlers in group=0
    app.add_handler(conv, group=0)
    app.add_handler(CommandHandler("reply", admin_reply_command), group=0)
    app.add_handler(
        MessageHandler(filters.REPLY & filters.TEXT & ~filters.COMMAND, admin_reply_to_forwarded_message),
        group=0,
    )
    app.add_handler(CallbackQueryHandler(start_edit_field, pattern=r"^editfield:"), group=0)
    app.add_handler(CallbackQueryHandler(finish_edit_callback, pattern=r"^editval_(lang|rasi):"), group=0)
    app.add_handler(CommandHandler("delete_data", delete_data_command), group=0)
    app.add_handler(CommandHandler("stop", delete_data_command), group=0)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_free_text_input), group=0)
    app.add_handler(CallbackQueryHandler(set_language_callback, pattern=r"^lang:"), group=0)
    app.add_handler(CallbackQueryHandler(set_rasi_callback, pattern=r"^rasi:"), group=0)
    app.add_handler(CallbackQueryHandler(back_navigation_callback, pattern=r"^back:"), group=0)
    return app


async def main() -> None:
    application = build_application()
    await application.initialize()
    await application.bot.delete_webhook(drop_pending_updates=True)
    await application.start()
    await application.updater.start_polling(
        drop_pending_updates=True,
        allowed_updates=Update.ALL_TYPES,
    )

    web_app = web.Application()
    web_app.router.add_get("/health", health_handler)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("AURA bot polling + health server active on port %s", PORT)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    finally:
        logger.info("Shutting down AURA bot cleanly...")
        try:
            if application.updater and application.updater.running:
                await application.updater.stop()
        except Exception as exc:
            logger.warning("Updater stop notice: %s", exc)
        try:
            if application.running:
                await application.stop()
                await application.shutdown()
        except Exception as exc:
            logger.warning("Application shutdown notice: %s", exc)
        try:
            await runner.cleanup()
        except Exception as exc:
            logger.warning("Web runner cleanup notice: %s", exc)
        if DB_POOL and not DB_POOL._closed:
            await DB_POOL.close()
        logger.info("AURA bot shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
