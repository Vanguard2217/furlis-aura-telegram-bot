import asyncio
import csv
import io
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import aiohttp
import asyncpg

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("build_daily_cache")


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL environment variable is required.")
    return url


GOOGLE_SHEET_CSV_BASE_URL = os.environ.get("GOOGLE_SHEET_CSV_BASE_URL", "").strip()

IST = timezone(timedelta(hours=5, minutes=30))
EPOCH_ANCHOR_DATE = date(2026, 11, 25)

LANGS = ["en", "ta", "hi", "te", "kn", "ml"]

_TRANSLATION_CACHE: Dict[Tuple[str, str, str], str] = {}

CANONICAL_CITY_ALIASES: Dict[str, str] = {
    "chennai": "chennai",
    "madras": "chennai",
    "சென்னை": "chennai",
    "चेन्नई": "chennai",
    "చెన్నై": "chennai",
    "ಚೆನ್ನೈ": "chennai",
    "ചെന്നൈ": "chennai",
    "mumbai": "mumbai",
    "bombay": "mumbai",
    "மும்பை": "mumbai",
    "मुंबई": "mumbai",
    "ముంబై": "mumbai",
    "ಮುಂಬೈ": "mumbai",
    "മുംബൈ": "mumbai",
    "delhi": "delhi",
    "new_delhi": "delhi",
    "new delhi": "delhi",
    "டெல்லி": "delhi",
    "दिल्ली": "delhi",
    "ఢిల్లీ": "delhi",
    "ದೆಹಲಿ": "delhi",
    "ഡൽഹി": "delhi",
    "bengaluru": "bangalore",
    "bangalore": "bangalore",
    "பெங்களூரு": "bangalore",
    "बेंगलुरु": "bangalore",
    "बेंगलूरु": "bangalore",
    "బెంగళూరు": "bangalore",
    "ಬೆಂಗಳೂರು": "bangalore",
    "ബെംഗളൂരു": "bangalore",
    "hyderabad": "hyderabad",
    "ஹைதராபாத்": "hyderabad",
    "हैदराबाद": "hyderabad",
    "హైదరాబాద్": "hyderabad",
    "ಹೈದರಾಬಾದ್": "hyderabad",
    "ഹൈദരാബാദ്": "hyderabad",
    "kolkata": "kolkata",
    "calcutta": "kolkata",
    "கொல்கத்தா": "kolkata",
    "कोलकाता": "kolkata",
    "కోల్‌కతా": "kolkata",
    "ಕೊಲ್ಕತ್ತಾ": "kolkata",
    "കൊൽക്കത്ത": "kolkata",
    "pune": "pune",
    "புனே": "pune",
    "पुणे": "pune",
    "పూణే": "pune",
    "ಪುಣೆ": "pune",
    "പൂനെ": "pune",
    "coimbatore": "coimbatore",
    "கோயம்புத்தூர்": "coimbatore",
    "madurai": "madurai",
    "மதுரை": "madurai",
    "trichy": "trichy",
    "tiruchirappalli": "trichy",
    "திருச்சி": "trichy",
    "salem": "salem",
    "சேலம்": "salem",
    "tirunelveli": "tirunelveli",
    "திருநெல்வேலி": "tirunelveli",
    "kochi": "kochi",
    "cochin": "kochi",
    "கொச்சி": "kochi",
    "ahmedabad": "ahmedabad",
    "அகமதாபாத்": "ahmedabad",
    "avadi": "chennai",
    "ambattur": "chennai",
    "tambaram": "chennai",
    "velachery": "chennai",
    "anna nagar": "chennai",
    "t nagar": "chennai",
    "t. nagar": "chennai",
    "mylapore": "chennai",
    "porur": "chennai",
    "chromepet": "chennai",
    "guindy": "chennai",
    "adyar": "chennai",
    "saidapet": "chennai",
}

CITY_DEFAULT_COORDS: Dict[str, Tuple[float, float]] = {
    "chennai": (13.0827, 80.2707),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "bangalore": (12.9716, 77.5946),
    "hyderabad": (17.3850, 78.4867),
    "kolkata": (22.5726, 88.3639),
    "pune": (18.5204, 73.8567),
    "coimbatore": (11.0168, 76.9558),
    "madurai": (9.9252, 78.1198),
    "trichy": (10.7905, 78.7047),
    "salem": (11.6643, 78.1460),
    "tirunelveli": (8.7139, 77.7567),
    "kochi": (9.9312, 76.2673),
    "ahmedabad": (23.0225, 72.5714),
}

CITY_TO_BULLION_REGION: Dict[str, str] = {
    "chennai": "TAMIL_NADU",
    "coimbatore": "TAMIL_NADU",
    "madurai": "TAMIL_NADU",
    "trichy": "TAMIL_NADU",
    "salem": "TAMIL_NADU",
    "tirunelveli": "TAMIL_NADU",
    "mumbai": "MAHARASHTRA",
    "pune": "MAHARASHTRA",
    "delhi": "DELHI",
    "bangalore": "KARNATAKA",
    "hyderabad": "TELANGANA",
    "kolkata": "WEST_BENGAL",
    "kochi": "KERALA",
    "ahmedabad": "GUJARAT",
}

BULLION_REGION_LABELS: Dict[str, Dict[str, str]] = {
    "TAMIL_NADU": {
        "en": "Tamil Nadu / Chennai",
        "ta": "தமிழ்நாடு / சென்னை",
        "hi": "तमिलनाडु / चेन्नई",
        "te": "తమిళనాడు / చెన్నై",
        "kn": "ತಮಿಳುನಾಡು / ಚೆನ್ನೈ",
        "ml": "തമിഴ്നാട് / ചെന്നൈ",
    },
    "MAHARASHTRA": {
        "en": "Maharashtra / Mumbai",
        "ta": "மகாராஷ்டிரா / மும்பை",
        "hi": "महाराष्ट्र / मुंबई",
        "te": "మహారాష్ట్ర / ముంబై",
        "kn": "ಮಹಾರಾಷ್ಟ್ರ / ಮುಂಬೈ",
        "ml": "മഹാരാഷ്ട്ര / മുംബൈ",
    },
    "DELHI": {
        "en": "Delhi NCR",
        "ta": "டெல்லி NCR",
        "hi": "दिल्ली NCR",
        "te": "ఢిల్లీ NCR",
        "kn": "ದೆಹಲಿ NCR",
        "ml": "ഡൽഹി NCR",
    },
    "KARNATAKA": {
        "en": "Karnataka / Bengaluru",
        "ta": "கர்நாடகா / பெங்களூரு",
        "hi": "कर्नाटक / बेंगलुरु",
        "te": "కర్ణాటక / బెంగళూరు",
        "kn": "ಕರ್ನಾಟಕ / ಬೆಂಗಳೂರು",
        "ml": "കർണാടക / ബെംഗളൂരു",
    },
    "TELANGANA": {
        "en": "Telangana / Hyderabad",
        "ta": "தெலங்கானா / ஹைதராபாத்",
        "hi": "तेलंगाना / हैदराबाद",
        "te": "తెలంగాణ / హైదరాబాద్",
        "kn": "ತೆಲಂಗಾಣ / ಹೈದರಾಬಾದ್",
        "ml": "തെലങ്കാന / ഹൈദരാബാദ്",
    },
    "WEST_BENGAL": {
        "en": "West Bengal / Kolkata",
        "ta": "மேற்கு வங்காளம் / கொல்கத்தா",
        "hi": "पश्चिम बंगाल / कोलकाता",
        "te": "పశ్చిమ బెంగాల్ / కోల్‌కతా",
        "kn": "ಪಶ್ಚಿಮ ಬಂಗಾಳ / ಕೊಲ್ಕತ್ತಾ",
        "ml": "പശ്ചിമ ബംഗാൾ / കൊൽക്കത്ത",
    },
    "KERALA": {
        "en": "Kerala / Kochi",
        "ta": "கேரளா / கொச்சி",
        "hi": "केरल / कोच्चि",
        "te": "కేరళ / కొచ్చి",
        "kn": "ಕೇರಳ / ಕೊಚ್ಚಿ",
        "ml": "കേരളം / കൊച്ചി",
    },
    "GUJARAT": {
        "en": "Gujarat / Ahmedabad",
        "ta": "குஜராத் / அகமதாபாத்",
        "hi": "गुजरात / अहमदाबाद",
        "te": "గుజరాత్ / అహ్మదాబాద్",
        "kn": "ಗುಜರಾತ್ / ಅಹಮದಾಬಾದ್",
        "ml": "ഗുജറാത്ത് / അഹമ്മദാബാദ്",
    },
    "INDIA": {
        "en": "India Benchmark",
        "ta": "இந்தியா",
        "hi": "भारत",
        "te": "భారతదేశం",
        "kn": "ಭಾರತ",
        "ml": "ഇന്ത്യ",
    },
}

CITY_DISPLAY_NAMES: Dict[str, Dict[str, str]] = {
    "chennai": {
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
    "delhi": {
        "en": "Delhi",
        "ta": "டெல்லி",
        "hi": "दिल्ली",
        "te": "ఢిల్లీ",
        "kn": "ದೆಹಲಿ",
        "ml": "ഡൽഹി",
    },
    "bangalore": {
        "en": "Bangalore",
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
        "ml": "തിരുനെൽவேലി",
    },
    "kochi": {
        "en": "Kochi",
        "ta": "கொச்சி",
        "hi": "कोच्चि",
        "te": "కొచ్చి",
        "kn": "ಕೊಚ್ಚಿ",
        "ml": "കൊച്ചി",
    },
    "ahmedabad": {
        "en": "Ahmedabad",
        "ta": "அகமதாபாத்",
        "hi": "अहमदाबाद",
        "te": "అహ్మదాబాద్",
        "kn": "ಅಹಮದಾಬಾದ್",
        "ml": "അഹമ്മദാബാദ്",
    },
}

CURATED_LOCALITY_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    **CITY_DISPLAY_NAMES,
    "new delhi": {
        "en": "New Delhi",
        "ta": "புது தில்லி",
        "hi": "नई दिल्ली",
        "te": "న్యూ ఢిల్లీ",
        "kn": "ನವದೆಹಲಿ",
        "ml": "ന്യൂഡൽഹി",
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
    "omr": {
        "en": "OMR",
        "ta": "ஓ.எம்.ஆர்",
        "hi": "ओएमआर",
        "te": "ఓఎంఆర్",
        "kn": "ಒಎಂಆರ್",
        "ml": "ഒ.എം.ആർ",
    },
    "ecr": {
        "en": "ECR",
        "ta": "இ.சி.ஆர்",
        "hi": "ईसीआर",
        "te": "ఈసీఆర్",
        "kn": "ಇಸಿಆರ್",
        "ml": "ഇ.സി.ആർ",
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
    "saidapet": {
        "en": "Saidapet",
        "ta": "சைதாப்பேட்டை",
        "hi": "सैदापेट",
        "te": "సైదాపేట",
        "kn": "ಸೈದಾಪೇಟೆ",
        "ml": "സൈദാപ്പേട്ട്",
    },
    "jones road": {
        "en": "Jones Road",
        "ta": "ஜோன்ஸ் சாலை",
        "hi": "जोन्स रोड",
        "te": "జోన్స్ రోడ్",
        "kn": "ಜೋನ್ಸ್ ರಸ್ತೆ",
        "ml": "ജോൺസ് റോഡ്",
    },
}

STREET_ABBREV_EXPANSIONS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brd\.?\b", re.IGNORECASE), "Road"),
    (re.compile(r"\bst\.?\b", re.IGNORECASE), "Street"),
    (re.compile(r"\bave\.?\b", re.IGNORECASE), "Avenue"),
    (re.compile(r"\bblvd\.?\b", re.IGNORECASE), "Boulevard"),
    (re.compile(r"\bln\.?\b", re.IGNORECASE), "Lane"),
    (re.compile(r"\bdr\.?\b", re.IGNORECASE), "Drive"),
    (re.compile(r"\bextn\.?\b", re.IGNORECASE), "Extension"),
    (re.compile(r"\bngr\.?\b", re.IGNORECASE), "Nagar"),
]


def _expand_street_abbreviations(segment: str) -> str:
    expanded = segment
    for pat, repl in STREET_ABBREV_EXPANSIONS:
        expanded = pat.sub(repl, expanded)
    return re.sub(r"\s+", " ", expanded).strip()


def _contains_non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _contains_latin_words(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2,}", text or ""))


_SCRIPT_TABLES: Dict[str, Dict[str, Any]] = {
    "ta": {
        "vowels": {"aa": "ஆ", "ai": "ஐ", "au": "ஔ", "ee": "ஈ", "oo": "ஊ", "a": "அ", "e": "எ", "i": "இ", "o": "ஒ", "u": "உ"},
        "matras": {"aa": "ா", "ai": "ை", "au": "ௌ", "ee": "ீ", "oo": "ூ", "a": "", "e": "ெ", "i": "ி", "o": "ொ", "u": "ு"},
        "virama": "்",
        "cons": {
            "ksh": "க்ஷ", "ng": "ங", "nj": "ஞ", "th": "த", "dh": "த", "sh": "ஷ", "ch": "ச", "zh": "ழ",
            "k": "க", "g": "க", "c": "ச", "j": "ஜ", "t": "ட", "d": "ட", "n": "ந",
            "p": "ப", "b": "ப", "f": "ஃப", "m": "ம", "y": "ய", "r": "ர", "l": "ல",
            "v": "வ", "w": "வ", "s": "ச", "h": "ஹ", "z": "ஜ", "q": "க", "x": "க்ஸ",
        },
    },
    "hi": {
        "vowels": {"aa": "आ", "ai": "ऐ", "au": "औ", "ee": "ई", "oo": "ऊ", "a": "अ", "e": "ए", "i": "इ", "o": "ओ", "u": "उ"},
        "matras": {"aa": "ा", "ai": "ै", "au": "ौ", "ee": "ी", "oo": "ू", "a": "", "e": "े", "i": "ि", "o": "ो", "u": "ु"},
        "virama": "्",
        "cons": {
            "ksh": "क्ष", "kh": "ख", "gh": "घ", "ch": "च", "jh": "झ", "th": "थ", "dh": "ध", "ph": "फ", "bh": "भ", "sh": "श", "ng": "ङ",
            "k": "क", "g": "ग", "c": "क", "j": "ज", "t": "ट", "d": "ड", "n": "न",
            "p": "प", "b": "ब", "f": "फ", "m": "म", "y": "य", "r": "र", "l": "ल",
            "v": "व", "w": "व", "s": "स", "h": "ह", "z": "ज़", "q": "क़", "x": "क्स",
        },
    },
    "te": {
        "vowels": {"aa": "ఆ", "ai": "ఐ", "au": "ఔ", "ee": "ఈ", "oo": "ఊ", "a": "అ", "e": "ఎ", "i": "ఇ", "o": "ఒ", "u": "ఉ"},
        "matras": {"aa": "ా", "ai": "ై", "au": "ౌ", "ee": "ీ", "oo": "ూ", "a": "", "e": "ె", "i": "ి", "o": "ొ", "u": "ు"},
        "virama": "్",
        "cons": {
            "ksh": "క్ష", "kh": "ఖ", "gh": "ఘ", "ch": "చ", "jh": "ఝ", "th": "థ", "dh": "ధ", "ph": "ఫ", "bh": "భ", "sh": "శ", "ng": "ఙ",
            "k": "క", "g": "గ", "c": "క", "j": "జ", "t": "ట", "d": "డ", "n": "న",
            "p": "ప", "b": "బ", "f": "ఫ", "m": "మ", "y": "య", "r": "ర", "l": "ల",
            "v": "వ", "w": "వ", "s": "స", "h": "హ", "z": "జ", "q": "క", "x": "క్స",
        },
    },
    "kn": {
        "vowels": {"aa": "ಆ", "ai": "ಐ", "au": "ಔ", "ee": "ಈ", "oo": "ಊ", "a": "ಅ", "e": "ಎ", "i": "ಇ", "o": "ಒ", "u": "ಉ"},
        "matras": {"aa": "ಾ", "ai": "ೈ", "au": "ೌ", "ee": "ೀ", "oo": "ೂ", "a": "", "e": "ೆ", "i": "ಿ", "o": "ೊ", "u": "ು"},
        "virama": "್",
        "cons": {
            "ksh": "ಕ್ಷ", "kh": "ಖ", "gh": "ಘ", "ch": "ಚ", "jh": "ಝ", "th": "ಥ", "dh": "ಧ", "ph": "ಫ", "bh": "ಭ", "sh": "ಶ", "ng": "ಙ",
            "k": "ಕ", "g": "ಗ", "c": "ಕ", "j": "ಜ", "t": "ಟ", "d": "ಡ", "n": "ನ",
            "p": "ಪ", "b": "ಬ", "f": "ಫ", "m": "ಮ", "y": "ಯ", "r": "ರ", "l": "ಲ",
            "v": "ವ", "w": "ವ", "s": "ಸ", "h": "ಹ", "z": "ಜ", "q": "ಕ", "x": "ಕ್ಸ",
        },
    },
    "ml": {
        "vowels": {"aa": "ആ", "ai": "ഐ", "au": "ഔ", "ee": "ഈ", "oo": "ഊ", "a": "അ", "e": "എ", "i": "ഇ", "o": "ഒ", "u": "ഉ"},
        "matras": {"aa": "ാ", "ai": "ൈ", "au": "ൗ", "ee": "ീ", "oo": "ൂ", "a": "", "e": "െ", "i": "ി", "o": "ൊ", "u": "ു"},
        "virama": "്",
        "cons": {
            "ksh": "ക്ഷ", "kh": "ഖ", "gh": "ഘ", "ch": "ച", "jh": "ഝ", "th": "ഥ", "dh": "ധ", "ph": "ഫ", "bh": "ഭ", "sh": "ശ", "ng": "ങ",
            "k": "ക", "g": "ഗ", "c": "ക", "j": "ജ", "t": "ട", "d": "ഡ", "n": "ന",
            "p": "പ", "b": "ബ", "f": "ഫ", "m": "മ", "y": "യ", "r": "ര", "l": "ല",
            "v": "വ", "w": "വ", "s": "സ", "h": "ഹ", "z": "ജ", "q": "ക", "x": "ക്സ",
        },
    },
}


def _transliterate_latin_to_indic(text: str, target_lang: str) -> str:
    table = _SCRIPT_TABLES.get(target_lang)
    if not table:
        return text
    vowels = table["vowels"]
    matras = table["matras"]
    virama = table["virama"]
    cons = table["cons"]
    cons_keys = sorted(cons.keys(), key=len, reverse=True)
    vowel_keys = sorted(vowels.keys(), key=len, reverse=True)

    def _convert_word(word: str) -> str:
        if not re.search(r"[A-Za-z]", word):
            return word
        s = word.lower()
        out: List[str] = []
        i = 0
        n = len(s)
        while i < n:
            if not s[i].isalpha():
                out.append(word[i])
                i += 1
                continue
            matched_v = next((vk for vk in vowel_keys if s.startswith(vk, i)), None)
            if matched_v:
                out.append(vowels[matched_v])
                i += len(matched_v)
                continue
            matched_c = next((ck for ck in cons_keys if s.startswith(ck, i)), None)
            if matched_c:
                glyph = cons[matched_c]
                i += len(matched_c)
                if i < n and s.startswith(matched_c, i):
                    out.append(glyph + virama)
                    continue
                next_v = next((vk for vk in vowel_keys if s.startswith(vk, i)), None)
                if next_v:
                    out.append(glyph + matras[next_v])
                    i += len(next_v)
                else:
                    if i < n and s[i].isalpha():
                        out.append(glyph + virama)
                    else:
                        out.append(glyph)
                continue
            out.append(word[i])
            i += 1
        return "".join(out)

    return re.sub(r"[A-Za-z]+", lambda m: _convert_word(m.group(0)), text)


def _is_valid_translation(original: str, candidate: str, target_lang: str) -> bool:
    if not candidate or not candidate.strip():
        return False
    clean_orig = original.strip()
    clean_cand = candidate.strip()
    if target_lang != "en" and _contains_latin_words(clean_cand):
        return False
    if clean_cand.lower() == clean_orig.lower():
        if target_lang != "en" and _contains_latin_words(clean_orig):
            return False
        if target_lang == "en" and _contains_non_ascii(clean_orig):
            return False
    return True


def normalize_city_key(raw_loc: Optional[str]) -> str:
    if not raw_loc:
        return "chennai"
    city_part = raw_loc.split(",")[-1].strip().lower()
    if city_part in CANONICAL_CITY_ALIASES:
        return CANONICAL_CITY_ALIASES[city_part]
    cleaned = re.sub(r"[^a-z0-9]+", "_", city_part).strip("_")
    if cleaned in CANONICAL_CITY_ALIASES:
        return CANONICAL_CITY_ALIASES[cleaned]
    return cleaned or "chennai"


def normalize_locality_key(raw_loc: Optional[str]) -> str:
    if not raw_loc:
        return "chennai"
    parts = [p.strip().lower() for p in raw_loc.split(",") if p.strip()]
    if not parts:
        return "chennai"
    cleaned_parts = [re.sub(r"[^a-z0-9]+", "_", p).strip("_") for p in parts]
    cleaned_parts = [p for p in cleaned_parts if p]
    return "__".join(cleaned_parts) or normalize_city_key(raw_loc)


def extract_canonical_city_name(raw_loc: Optional[str]) -> str:
    key = normalize_city_key(raw_loc)
    if key in CITY_DISPLAY_NAMES:
        return CITY_DISPLAY_NAMES[key]["en"]
    fallback = (raw_loc or "Chennai").split(",")[-1].strip()
    return fallback.title() if fallback and fallback.isascii() else (fallback or "Chennai")


async def _fetch_google_gtx(
    session: aiohttp.ClientSession, text: str, src: str, tgt: str, client: str = "gtx"
) -> Optional[str]:
    params = {"client": client, "sl": src, "tl": tgt, "dt": "t", "q": text}
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
    }
    async with session.get(
        "https://translate.googleapis.com/translate_a/single",
        params=params,
        headers=headers,
        timeout=aiohttp.ClientTimeout(total=10),
    ) as resp:
        if resp.status != 200:
            return None
        data = await resp.json(content_type=None)
        if isinstance(data, list) and data and isinstance(data[0], list):
            translated = "".join(part[0] for part in data[0] if part and part[0]).strip()
            return translated or None
    return None


async def _fetch_mymemory(
    session: aiohttp.ClientSession, text: str, src: str, tgt: str
) -> Optional[str]:
    if src == "auto" or len(text) > 480:
        return None
    params = {"q": text, "langpair": f"{src}|{tgt}"}
    async with session.get(
        "https://api.mymemory.translated.net/get",
        params=params,
        timeout=aiohttp.ClientTimeout(total=10),
    ) as resp:
        if resp.status != 200:
            return None
        data = await resp.json(content_type=None)
        if isinstance(data, dict):
            resp_data = data.get("responseData") or {}
            translated = (resp_data.get("translatedText") or "").strip()
            if translated and "MYMEMORY WARNING" not in translated.upper():
                return translated
    return None


async def translate_text_resilient(
    text: str,
    source_lang: str = "auto",
    target_lang: str = "en",
    session: Optional[aiohttp.ClientSession] = None,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> str:
    """Multi-provider, exponential-backoff translator covering all 6 languages reliably."""
    raw = (text or "").strip()
    if not raw:
        return text or ""

    src = (source_lang or "auto").split("-")[0].lower()
    tgt = (target_lang or "en").split("-")[0].lower()
    if src == tgt:
        return raw

    cache_key = (src, tgt, raw)
    if cache_key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[cache_key]

    lines = raw.split("\n")
    if len(lines) > 1:
        translated_lines: List[str] = []
        for line in lines:
            if not line.strip():
                translated_lines.append(line)
            else:
                translated_lines.append(
                    await translate_text_resilient(
                        line, src, tgt, session=session, semaphore=semaphore
                    )
                )
        joined = "\n".join(translated_lines)
        _TRANSLATION_CACHE[cache_key] = joined
        return joined

    effective_src = "en" if (src == "auto" and raw.isascii()) else src
    attempts = [
        ("gtx", effective_src, 0.0),
        ("dict-chrome-ex", effective_src, 0.35),
        ("gtx", "auto", 0.75),
        ("mymemory", effective_src, 0.4),
    ]

    owns_session = session is None
    active_session = session or aiohttp.ClientSession()
    sem = semaphore or asyncio.Semaphore(8)

    try:
        for provider, attempt_src, delay in attempts:
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                async with sem:
                    if provider == "mymemory":
                        cand = await _fetch_mymemory(active_session, raw, attempt_src, tgt)
                    else:
                        cand = await _fetch_google_gtx(
                            active_session, raw, attempt_src, tgt, client=provider
                        )
                if cand and _is_valid_translation(raw, cand, tgt):
                    _TRANSLATION_CACHE[cache_key] = cand
                    return cand
            except Exception as exc:
                logger.debug(
                    "Translation attempt (%s %s->%s) failed: %s",
                    provider,
                    attempt_src,
                    tgt,
                    exc,
                )

        words = raw.split()
        if 1 <= len(words) <= 5 and tgt != "en":
            word_results: List[str] = []
            for w in words:
                try:
                    async with sem:
                        w_cand = await _fetch_google_gtx(active_session, w, "en", tgt, client="gtx")
                    clean_w = (w_cand or "").strip()
                    if clean_w and not _contains_latin_words(clean_w):
                        word_results.append(clean_w)
                    else:
                        word_results.append(_transliterate_latin_to_indic(w, tgt))
                except Exception:
                    word_results.append(_transliterate_latin_to_indic(w, tgt))
            stitched = " ".join(word_results).strip()
            if stitched and _is_valid_translation(raw, stitched, tgt):
                _TRANSLATION_CACHE[cache_key] = stitched
                return stitched
    finally:
        if owns_session:
            await active_session.close()

    if tgt != "en" and _contains_latin_words(raw):
        translit = _transliterate_latin_to_indic(raw, tgt)
        _TRANSLATION_CACHE[cache_key] = translit
        return translit

    return raw


async def translate_text_via_google(
    text: str,
    source_lang: str,
    target_lang: str,
    session: Optional[aiohttp.ClientSession] = None,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> str:
    return await translate_text_resilient(
        text,
        source_lang=source_lang,
        target_lang=target_lang,
        session=session,
        semaphore=semaphore,
    )


async def localize_city_label(
    raw_loc: Optional[str],
    target_lang: str,
    session: Optional[aiohttp.ClientSession] = None,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> str:
    tgt = (target_lang or "en").split("-")[0].lower()
    city_key = normalize_city_key(raw_loc)
    if city_key in CITY_DISPLAY_NAMES:
        return CITY_DISPLAY_NAMES[city_key].get(tgt) or CITY_DISPLAY_NAMES[city_key]["en"]
    canonical_en = extract_canonical_city_name(raw_loc)
    if tgt == "en":
        return canonical_en
    translated = await translate_text_resilient(
        canonical_en, "en", tgt, session=session, semaphore=semaphore
    )
    return (translated or canonical_en).strip() or canonical_en


async def localize_locality_label(
    raw_loc: Optional[str],
    target_lang: str,
    session: Optional[aiohttp.ClientSession] = None,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> str:
    """Deterministic + resilient localization for streets/localities/cities across all 6 languages."""
    tgt = (target_lang or "en").split("-")[0].lower()
    if tgt not in LANGS:
        tgt = "en"
    base_val = (raw_loc or "Chennai").strip() or "Chennai"
    parts = [p.strip() for p in base_val.split(",") if p.strip()]
    if not parts:
        return await localize_city_label(base_val, tgt, session=session, semaphore=semaphore)

    localized_parts: List[str] = []
    for part in parts:
        expanded_part = _expand_street_abbreviations(part)
        norm_raw = re.sub(r"\s+", " ", part.lower()).strip()
        norm_exp = re.sub(r"\s+", " ", expanded_part.lower()).strip()
        alias_key = CANONICAL_CITY_ALIASES.get(norm_raw) or CANONICAL_CITY_ALIASES.get(norm_exp)
        curated = (
            CURATED_LOCALITY_TRANSLATIONS.get(norm_raw)
            or CURATED_LOCALITY_TRANSLATIONS.get(norm_exp)
            or (
                CURATED_LOCALITY_TRANSLATIONS.get(alias_key)
                if alias_key and len(parts) == 1
                else None
            )
        )
        if curated:
            localized_parts.append(curated.get(tgt) or curated.get("en") or expanded_part)
        elif tgt == "en":
            if _contains_non_ascii(part):
                translated_en = await translate_text_resilient(
                    part, "auto", "en", session=session, semaphore=semaphore
                )
                localized_parts.append((translated_en or part).strip() or part)
            else:
                localized_parts.append(
                    expanded_part.title() if expanded_part.islower() else expanded_part
                )
        else:
            source_hint = "en" if expanded_part.isascii() else "auto"
            translated = await translate_text_resilient(
                expanded_part, source_hint, tgt, session=session, semaphore=semaphore
            )
            final_part = (translated or expanded_part).strip() or expanded_part
            if _contains_latin_words(final_part):
                final_part = _transliterate_latin_to_indic(final_part, tgt)
            localized_parts.append(final_part)

    return ", ".join(localized_parts)


# ---------------------------------------------------------------------------
# 1. Built-in 7-Day Deity Mantra Cycle (Repeats Weekly MON -> SUN)
# ---------------------------------------------------------------------------
WEEKDAY_CODES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

BUILT_IN_DEITY_7DAY: Dict[str, Dict[str, str]] = {
    "MON": {
        "en": "🪔 <b>Monday: 🔱 Lord Shiva Blessing 🔱</b>\n<i>🙏 Om Namah Shivaya 🙏</i> May Lord Chandrashekhara bless your mind with stillness, clarity, and inner strength today.",
        "ta": "🪔 <b>திங்கள்: 🔱 சிவபெருமான் அருள் 🔱</b>\n<i>🙏 ஓம் நம சிவாய 🙏</i> சந்திரசேகரப் பெருமான் இன்று உங்கள் மனதில் அமைதியும் தெளிவும் ஆற்றலும் பெருக அருளட்டும்.",
        "hi": "🪔 <b>सोमवार: 🔱 भगवान शिव आशीर्वाद 🔱</b>\n<i>🙏 ॐ नमः शिवाय 🙏</i> भगवान चंद्रशेखर आज आपके मन को शांति, स्पष्टता और आंतरिक शक्ति प्रदान करें।",
        "te": "🪔 <b>సోమవారం: 🔱 పరమశివుని ఆశీస్సులు 🔱</b>\n<i>🙏 ఓం నమః శివాయ 🙏</i> చంద్రశేఖర స్వామి నేడు మీ మనస్సుకు ప్రశాంతత, స్పష్టత మరియు ఆత్మబలం ప్రసాదించాలి.",
        "kn": "🪔 <b>ಸೋಮವಾರ: 🔱 ಶಿವನ ಆಶೀರ್ವಾದ 🔱</b>\n<i>🙏 ಓಂ ನಮಃ ಶಿವಾಯ 🙏</i> ಭಗವಾನ್ ಚಂದ್ರಶೇಖರ ಇಂದು ನಿಮ್ಮ ಮನಸ್ಸಿಗೆ ಶಾಂತಿ, ಸ್ಪಷ್ಟತೆ ಮತ್ತು ಆತ್ಮಬಲ ನೀಡಲಿ.",
        "ml": "🪔 <b>തിങ്കൾ: 🔱 പരമശിവന്റെ അനുഗ്രഹം 🔱</b>\n<i>🙏 ഓം നമഃ ശിവായ 🙏</i> ഭഗവാൻ ചന്ദ്രശേഖരൻ ഇന്ന് നിങ്ങളുടെ മനസ്സിന് സമാധാനവും വ്യക്തതയും ശക്തിയും നൽകട്ടെ.",
    },
    "TUE": {
        "en": "🪔 <b>Tuesday: 🦚 Lord Murugan Blessing 🦚 \❗️/ Hanuman Blessing \❗️/</b>\n<i>🙏 Om Saravanabhava 🙏 || 🙏 Om Hanumate Namaha 🙏</i> May courage, protection, and decisive energy remove every obstacle in your path.",
        "ta": "🪔 <b>செவ்வாய்: 🦚 முருகப்பெருமான் அருள் 🦚 \❗️/ அனுமன் அருள் \❗️/</b>\n<i>🙏 ஓம் சரவணபவ 🙏 || 🙏 ஓம் ஹனுமதே நமஹ 🙏</i> துணிச்சலும் பாதுகாப்பும் வெற்றியும் உங்கள் பாதையில் உள்ள அனைத்து தடைகளையும் நீக்கட்டும்.",
        "hi": "🪔 <b>मंगलवार: 🦚 भगवान मुरुगन आशीर्वाद 🦚 \❗️/ हनुमान आशीर्वाद \❗️/</b>\n<i>🙏 ॐ शरवणभव 🙏 || 🙏 ॐ हनुमते नमः 🙏</i> साहस, सुरक्षा और निर्णायक ऊर्जा आपके मार्ग की हर बाधा को दूर करे।",
        "te": "🪔 <b>మంగళవారం: 🦚 సుబ్రహ్మణ్య స్వామి ఆశీస్సులు 🦚 \❗️/ హనుమాన్ ఆశీస్సులు \❗️/</b>\n<i>🙏 ఓం శరవణభవ 🙏 || 🙏 ఓం హనుమతే నమః 🙏</i> ధైర్యం, రక్షణ మరియు నిర్ణయాత్మక శక్తి మీ మార్గంలోని ప్రతి అడ్డంకిని తొలగించాలి.",
        "kn": "🪔 <b>ಮಂಗಳವಾರ: 🦚 ಸುಬ್ರಹ್ಮಣ್ಯ ಆಶೀರ್ವಾದ 🦚 \❗️/ ಹನುಮಾನ್ ಆಶೀರ್ವಾದ \❗️/</b>\n<i>🙏 ಓಂ ಶರವಣಭವ 🙏 || 🙏 ಓಂ ಹನುಮತೇ ನಮಃ 🙏</i> ಧೈರ್ಯ, ರಕ್ಷಣೆ ಮತ್ತು ದೃಢ ಶಕ್ತಿ ನಿಮ್ಮ ಹಾದಿಯ ಪ್ರತಿಯೊಂದು ಅಡೆತಡೆಯನ್ನು ನಿವಾರಿಸಲಿ.",
        "ml": "🪔 <b>ചൊവ്വ: 🦚 സുബ്രഹ്മണ്യ സ്വാമി അനുഗ്രഹം 🦚 \❗️/ ഹനുമാൻ അനുഗ്രഹം \❗️/</b>\n<i>🙏 ഓം ശരവണഭവ 🙏 || 🙏 ഓം ഹനുമതേ നമഃ 🙏</i> ധൈര്യവും സംരക്ഷണവും നിശ്ചയദാർഢ്യവും നിങ്ങളുടെ പാതയിലെ എല്ലാ തടസ്സങ്ങളും നീക്കട്ടെ.",
    },
    "WED": {
        "en": "🪔 <b>Wednesday: 🥟 Lord Vinayagar Blessing 🥟 🪈 Krishna Blessing 🪈</b>\n<i>🙏 Om Gam Ganapataye Namaha 🙏 || 🙏 Om Namo Bhagavate Vasudevaya 🙏</i> May wisdom, harmony, and prosperous progress guide every decision today.",
        "ta": "🪔 <b>புதன்: 🥟 விநாயகப் பெருமான் அருள் 🥟 🪈 கிருஷ்ணர் அருள் 🪈</b>\n<i>🙏 ஓம் கம் கணபதயே நமஹ 🙏 || 🙏 ஓம் நமோ பகவதே வாசுதேவாய 🙏</i> விவேகமும் நல்லிணக்கமும் வளமான முன்னேற்றமும் இன்று உங்கள் ஒவ்வொரு முடிவையும் வழிநடத்தட்டும்.",
        "hi": "🪔 <b>बुधवार: 🥟 भगवान विनायक आशीर्वाद 🥟 🪈 श्रीकृष्ण आशीर्वाद 🪈</b>\n<i>🙏 ॐ गं गणपतये नमः 🙏 || 🙏 ॐ नमो भगवते वासुदेवाय 🙏</i> विवेक, सामंजस्य और समृद्ध प्रगति आज आपके हर निर्णय का मार्गदर्शन करे।",
        "te": "🪔 <b>బుధవారం: 🥟 వినాయక స్వామి ఆశీస్సులు 🥟 🪈 శ్రీకృష్ణుని ఆశీస్సులు 🪈</b>\n<i>🙏 ఓం గం గణపతయే నమః 🙏 || 🙏 ఓం నమో భగవతే వాసుదేవాయ 🙏</i> వివేకం, సామరస్యం మరియు శ్రేయస్సు నేడు మీ ప్రతి నిర్ణయాన్ని నడిపించాలి.",
        "kn": "🪔 <b>ಬುಧವಾರ: 🥟 ವಿನಾಯಕ ಆಶೀರ್ವಾದ 🥟 🪈 ಶ್ರೀಕೃಷ್ಣ ಆಶೀರ್ವಾದ 🪈</b>\n<i>🙏 ಓಂ ಗಂ ಗಣಪತಯೇ ನಮಃ 🙏 || 🙏 ಓಂ ನಮೋ ಭಗವತೇ ವಾಸುದೇವಾಯ 🙏</i> ವಿವೇಕ, ಸಾಮರಸ್ಯ ಮತ್ತು ಸಮೃದ್ಧ ಪ್ರಗತಿ ಇಂದು ನಿಮ್ಮ ಪ್ರತಿಯೊಂದು ನಿರ್ಧಾರವನ್ನು ಮುನ್ನಡೆಸಲಿ.",
        "ml": "🪔 <b>ബുധൻ: 🥟 വിനായക അനുഗ്രഹം 🥟 🪈 ശ്രീകൃഷ്ണ അനുഗ്രഹം 🪈</b>\n<i>🙏 ഓം ഗം ഗണപതയേ നമഃ 🙏 || 🙏 ഓം നമോ ഭഗവതേ വാസുദേവായ 🙏</i> വിവേകവും ഐക്യവും ഐശ്വര്യപൂർണ്ണമായ പുരോഗതിയും ഇന്ന് നിങ്ങളുടെ ഓരോ തീരുമാനത്തെയും നയിക്കട്ടെ.",
    },
    "THU": {
        "en": "🪔 <b>Thursday: \❗️/ Lord Vishnu Blessing \❗️/ 📜 Sri Dakshinamurthy Blessing 📜</b>\n<i>🙏 Om Namo Narayanaya 🙏 || 🙏 Om Dakshinamurtaye Namaha 🙏</i> May divine grace illuminate your intellect and bring wise counsel into your day.",
        "ta": "🪔 <b>வியாழன்: \❗️/ மகாவிஷ்ணு அருள் \❗️/ 📜 ஸ்ரீ தட்சிணாமூர்த்தி அருள் 📜</b>\n<i>🙏 ஓம் நமோ நாராயணாய 🙏 || 🙏 ஓம் தட்சிணாமூர்த்தயே நமஹ 🙏</i> தெய்வீக அருள் உங்கள் அறிவை ஒளிரச் செய்து இன்று நல்வழி காட்டட்டும்.",
        "hi": "🪔 <b>गुरुवार: \❗️/ भगवान विष्णु आशीर्वाद \❗️/ 📜 श्री दक्षिणामूर्ति आशीर्वाद 📜</b>\n<i>🙏 ॐ नमो नारायणाय 🙏 || 🙏 ॐ दक्षिणामूर्तये नमः 🙏</i> दिव्य कृपा आपकी बुद्धि को प्रकाशित करे और आपके दिन में सद्बुद्धि लाए।",
        "te": "🪔 <b>గురువారం: \❗️/ శ్రీ మహావిష్ణువు ఆశీస్సులు \❗️/ 📜 శ్రీ దక్షిణామూర్తి ఆశీస్సులు 📜</b>\n<i>🙏 ఓం నమో నారాయణాయ 🙏 || 🙏 ఓం దక్షిణామూర్తయే నమః 🙏</i> దైవ కృప మీ బుద్ధిని ప్రకాశింపజేసి నేడు సద్బుద్ధిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಗುರುವಾರ: \❗️/ ಶ್ರೀ ಮಹಾವಿಷ್ಣು ಆಶೀರ್ವಾದ \❗️/ 📜 ಶ್ರೀ ದಕ್ಷಿಣಾಮೂರ್ತಿ ಆಶೀರ್ವಾದ 📜</b>\n<i>🙏 ಓಂ ನಮೋ ನಾರಾಯಣಾಯ 🙏 || 🙏 ಓಂ ದಕ್ಷಿಣಾಮೂರ್ತಯೇ ನಮಃ 🙏</i> ದೈವ ಕೃಪೆ ನಿಮ್ಮ ಬುದ್ಧಿಯನ್ನು ಬೆಳಗಿಸಿ ಇಂದು ಸನ್ಮಾರ್ಗ ತೋರಲಿ.",
        "ml": "🪔 <b>വ്യാഴം: \❗️/ മഹാവിഷ്ണു അനുഗ്രഹം \❗️/ 📜 ശ്രീ ദക്ഷിണാമൂർത്തി അനുഗ്രഹം 📜</b>\n<i>🙏 ഓം നമോ നാരായണായ 🙏 || 🙏 ഓം ദക്ഷിണാമൂർത്തയേ നമഃ 🙏</i> ദിവ്യാനുഗ്രഹം നിങ്ങളുടെ ബുദ്ധിയെ പ്രകാശിപ്പിക്കുകയും ഇന്ന് നല്ല ഉപദേശം നൽകുകയും ചെയ്യട്ടെ.",
    },
    "FRI": {
        "en": "🪔 <b>Friday: 🪷 Goddess Mahalakshmi Blessing 🪷 🔱 Parashakti Blessing 🔱</b>\n<i>🙏 Om Dum Durgayei Namaha 🙏 || 🙏 Om Shreem Mahalakshmyai Namaha 🙏</i> May abundance, grace, and family well-being fill your home today.",
        "ta": "🪔 <b>வெள்ளி: 🪷 ஸ்ரீ மகாலட்சுமி அருள் 🪷 🔱 பராசக்தி அருள் 🔱</b>\n<i>🙏 ஓம் தும் துர்காயை நமஹ 🙏 || 🙏 ஓம் ஸ்ரீம் மகாலட்சுமியை நமஹ 🙏</i> ஐஸ்வர்யமும் அருளும் குடும்ப நலமும் இன்று உங்கள் இல்லத்தில் நிறையட்டும்.",
        "hi": "🪔 <b>शुक्रवार: 🪷 देवी महालक्ष्मी आशीर्वाद 🪷 🔱 पराशक्ति आशीर्वाद 🔱</b>\n<i>🙏 ॐ दुं दुर्गायै नमः 🙏 || 🙏 ॐ श्रीं महालक्ष्म्यै नमः 🙏</i> समृद्धि, कृपा और पारिवारिक कल्याण आज आपके घर को आलोकित करें।",
        "te": "🪔 <b>శుక్రవారం: 🪷 శ్రీ మహాలక్ష్మి ఆశీస్సులు 🪷 🔱 పరాశక్తి ఆశీస్సులు 🔱</b>\n<i>🙏 ఓం దుం దుర్గాయై నమః 🙏 || 🙏 ఓం శ్రీం మహాలక్ష్మ్యై నమః 🙏</i> ఐశ్వర్యం, అనుగ్రహం మరియు కుటుంబ శ్రేయస్సు నేడు మీ ఇంట నిండాలి.",
        "kn": "🪔 <b>ಶುಕ್ರವಾರ: 🪷 ಶ್ರೀ ಮಹಾಲಕ್ಷ್ಮಿ ಆಶೀರ್ವಾದ 🪷 🔱 ಪರಾಶಕ್ತಿ ಆಶೀರ್ವಾದ 🔱</b>\n<i>🙏 ಓಂ ದುಂ ದುರ್ಗಾಯೈ ನಮಃ 🙏 || 🙏 ಓಂ ಶ್ರೀಂ ಮಹಾಲಕ್ಷ್ಮ್ಯೈ ನಮಃ 🙏</i> ಸಮೃದ್ಧಿ, ಅನುಗ್ರಹ ಮತ್ತು ಕುಟುಂಬದ ಯೋಗಕ್ಷೇಮ ಇಂದು ನಿಮ್ಮ ಮನೆಯನ್ನು ತುಂಬಲಿ.",
        "ml": "🪔 <b>വെള്ളി: 🪷 ശ്രീ മഹാലക്ഷ്മി അനുഗ്രഹം 🪷 🔱 പരാശക്തി അനുഗ്രഹം 🔱</b>\n<i>🙏 ഓം ദും ദുർഗ്ഗായൈ നമഃ 🙏 || 🙏 ഓം ശ്രീം മഹാലക്ഷ്മ്യൈ നമഃ 🙏</i> ഐശ്വര്യവും അനുഗ്രഹവും കുടുംബക്ഷേമവും ഇന്ന് നിങ്ങളുടെ ഭവനത്തിൽ നിറയട്ടെ.",
    },
    "SAT": {
        "en": "🪔 <b>Saturday: \❗️/ Lord Venkateswara Blessing \❗️/</b>\n<i>🙏 Om Namo Venkatesaya 🙏</i> May Govinda's compassion steady your efforts and bless your perseverance with lasting peace.",
        "ta": "🪔 <b>சனி: \❗️/ ஸ்ரீ வெங்கடேசப் பெருமாள் அருள் \❗️/</b>\n<i>🙏 ஓம் நமோ வெங்கடேசாய 🙏</i> கோவிந்தனின் கருணை உங்கள் முயற்சிகளை உறுதிப்படுத்தி நிலையான அமைதியைத் தரட்டும்.",
        "hi": "🪔 <b>शनिवार: \❗️/ भगवान वेंकटेश्वर आशीर्वाद \❗️/</b>\n<i>🙏 ॐ नमो वेंकटेशाय 🙏</i> गोविंद की करुणा आपके प्रयासों को स्थिरता दे और आपके धैर्य को स्थायी शांति प्रदान करे।",
        "te": "🪔 <b>శనివారం: \❗️/ శ్రీ వేంకటేశ్వర స్వామి ఆశీస్సులు \❗️/</b>\n<i>🙏 ఓం నమో వేంకటేశాయ 🙏</i> గోవిందుని కరుణ మీ ప్రయత్నాలకు స్థిరత్వాన్ని ఇచ్చి శాశ్వత శాంతిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಶನಿವಾರ: \❗️/ ಶ್ರೀ ವೆಂಕಟೇಶ್ವರ ಆಶೀರ್ವಾದ \❗️/</b>\n<i>🙏 ಓಂ ನಮೋ ವೆಂಕಟೇಶಾಯ 🙏</i> ಗೋವಿಂದನ ಕರುಣೆ ನಿಮ್ಮ ಪ್ರಯತ್ನಗಳನ್ನು ಸ್ಥಿರಗೊಳಿಸಿ ಶಾಶ್ವತ ಶಾಂತಿಯನ್ನು ನೀಡಲಿ.",
        "ml": "🪔 <b>ശനി: \❗️/ ശ്രീ വെങ്കടേശ്വര അനുഗ്രഹം \❗️/</b>\n<i>🙏 ഓം നമോ വെങ്കടേശായ 🙏</i> ഗോവിന്ദന്റെ കരുണ നിങ്ങളുടെ പരിശ്രമങ്ങൾക്ക് സ്ഥിരതയും ശാശ്വത സമാധാനവും നൽകട്ടെ.",
    },
    "SUN": {
        "en": "🪔 <b>Sunday: ☀️ 🙏 Lord Surya Narayana Blessing 🙏 ☀️</b>\n<i>🙏 Om Suryaya Namaha 🙏</i> May the radiant grace of Surya Narayana bless you with vitality, good health, and clarity.",
        "ta": "🪔 <b>ஞாயிறு: ☀️ 🙏 ஸ்ரீ சூரிய நாராயணர் அருள் 🙏 ☀️</b>\n<i>🙏 ஓம் சூர்யாய நமஹ 🙏</i> சூரிய நாராயணரின் ஒளிமயமான அருள் உங்களுக்கு ஆரோக்கியமும் புத்துணர்ச்சியும் தெளிவும் தரட்டும்.",
        "hi": "🪔 <b>रविवार: ☀️ 🙏 भगवान सूर्यनारायण आशीर्वाद 🙏 ☀️</b>\n<i>🙏 ॐ सूर्याय नमः 🙏</i> भगवान सूर्यनारायण की तेजस्वी कृपा आपको स्फूर्ति, उत्तम स्वास्थ्य और स्पष्टता प्रदान करे।",
        "te": "🪔 <b>ఆదివారం: ☀️ 🙏 శ్రీ సూర్యనారాయణ ఆశీస్సులు 🙏 ☀️</b>\n<i>🙏 ఓం సూర్యాయ నమః 🙏</i> సూర్యనారాయణుని తేజోమయ అనుగ్రహం మీకు ఉత్సాహం, ఆరోగ్యం మరియు స్పష్టతను ప్రసాదించాలి.",
        "kn": "🪔 <b>ಭಾನುವಾರ: ☀️ 🙏 ಶ್ರೀ ಸೂರ್ಯನಾರಾಯಣ ಆಶೀರ್ವಾದ 🙏 ☀️</b>\n<i>🙏 ಓಂ ಸೂರ್ಯಾಯ ನಮಃ 🙏</i> ಸೂರ್ಯನಾರಾಯಣನ ತೇಜಸ್ವಿ ಕೃಪೆ ನಿಮಗೆ ಚೈತನ್ಯ, ಉತ್ತಮ ಆರೋಗ್ಯ ಮತ್ತು ಸ್ಪಷ್ಟತೆಯನ್ನು ನೀಡಲಿ.",
        "ml": "🪔 <b>ഞായർ: ☀️ 🙏 ശ്രീ സൂര്യനാരായണ അനുഗ്രഹം 🙏 ☀️</b>\n<i>🙏 ഓം സൂര്യായ നമഃ 🙏</i> സൂര്യനാരായണന്റെ തേജസ്സാർന്ന അനുഗ്രഹം നിങ്ങൾക്ക് ഊർജ്ജവും ആരോഗ്യവും വ്യക്തതയും നൽകട്ടെ.",
    },
}

# ---------------------------------------------------------------------------
# 2. Built-in Scripture Bank (Bhagavad Gita, Upanishads & Vedas)
# ---------------------------------------------------------------------------
BUILT_IN_SCRIPTURE_QUOTES: List[Dict[str, Dict[str, str]]] = [
    {
        "source": {
            "en": "Bhagavad Gita (2.47)",
            "ta": "பகவத் கீதை (2.47)",
            "hi": "भगवद्गीता (2.47)",
            "te": "భగవద్గీత (2.47)",
            "kn": "ಭಗವದ್ಗೀತೆ (2.47)",
            "ml": "ഭഗവദ്ഗീത (2.47)",
        },
        "text": {
            "en": "You have a right to perform your prescribed duty, but never to the fruits of action.",
            "ta": "கடமையைச் செய்வதற்கே உனக்கு அதிகாரம் உண்டு; அதன் பலன்களில் ஒருபோதும் இல்லை.",
            "hi": "कर्म करने में ही तुम्हारा अधिकार है, उसके फलों में कभी नहीं।",
            "te": "నీ విధిని నిర్వర్తించే హక్కు మాత్రమే నీకు ఉంది, ఫలితాలపై ఎన్నడూ లేదు.",
            "kn": "ನಿನ್ನ ಕರ್ತವ್ಯವನ್ನು ಮಾಡಲು ಮಾತ್ರ ನಿನಗೆ ಹಕ್ಕಿದೆ, ಅದರ ಫಲಗಳ ಮೇಲೆ ಎಂದಿಗೂ ಇಲ್ಲ.",
            "ml": "കർമ്മം ചെയ്യാൻ മാത്രമേ നിനക്ക് അധികാരമുള്ളൂ, അതിന്റെ ഫലങ്ങളിലൊരിക്കലുമില്ല.",
        },
    },
    {
        "source": {
            "en": "Katha Upanishad (1.3.14)",
            "ta": "கடோபநிஷத் (1.3.14)",
            "hi": "कठोपनिषद (1.3.14)",
            "te": "కఠోపనిషత్తు (1.3.14)",
            "kn": "ಕಠೋಪನಿಷತ್ತು (1.3.14)",
            "ml": "കഠോപനിഷത്ത് (1.3.14)",
        },
        "text": {
            "en": "Arise, awake, and stop not till the goal is reached.",
            "ta": "எழுமின், விழிமின், குறிக்கோளை அடையும் வரை நில்லாதீர்.",
            "hi": "उठो, जागो और तब तक मत रुको जब तक लक्ष्य की प्राप्ति न हो जाए।",
            "te": "లెండి, మేల్కొనండి, గమ్యం చేరే వరకు ఆగకండి.",
            "kn": "ಏಳಿ, ಎಚ್ಚರಗೊಳ್ಳಿ, ಗುರಿ ತಲುಪುವವರೆಗೆ ನಿಲ್ಲದಿರಿ.",
            "ml": "ഉണരുക, എഴുന്നേൽക്കുക, ലക്ഷ്യത്തിലെത്തുന്നതുവരെ വിശ്രമിക്കാതിരിക്കുക.",
        },
    },
    {
        "source": {
            "en": "Rigveda (1.89.1)",
            "ta": "ரிக் வேதம் (1.89.1)",
            "hi": "ऋग्वेद (1.89.1)",
            "te": "ఋగ్వేదం (1.89.1)",
            "kn": "ಋಗ್ವೇದ (1.89.1)",
            "ml": "ഋഗ്വേദം (1.89.1)",
        },
        "text": {
            "en": "Let noble thoughts come to us from every side of the universe.",
            "ta": "எல்லா திசைகளிலிருந்தும் உயரிய எண்ணங்கள் நம்மை வந்தடையட்டும்.",
            "hi": "हमें चारों दिशाओं से श्रेष्ठ और कल्याणकारी विचार प्राप्त हों।",
            "te": "అన్ని వైపుల నుండి ఉన్నతమైన ఆలోచనలు మనకు కలగాలి.",
            "kn": "ಎಲ್ಲಾ ದಿಕ್ಕುಗಳಿಂದಲೂ ಶ್ರೇಷ್ಠವಾದ ಆಲೋಚನೆಗಳು ನಮಗೆ ಬರಲಿ.",
            "ml": "എല്ലാ ദിക്കുകളിൽ നിന്നും ശ്രേഷ്ഠമായ ചിന്തകൾ നമ്മിലേക്ക് വരട്ടെ.",
        },
    },
    {
        "source": {
            "en": "Bhagavad Gita (6.5)",
            "ta": "பகவத் கீதை (6.5)",
            "hi": "भगवद्गीता (6.5)",
            "te": "భగవద్గీత (6.5)",
            "kn": "ಭಗವದ್ಗೀತೆ (6.5)",
            "ml": "ഭഗവദ്ഗീത (6.5)",
        },
        "text": {
            "en": "Elevate yourself through the power of your own mind, and never degrade yourself.",
            "ta": "உன் மனதின் வலிமையால் உன்னை உயர்த்திக் கொள்; ஒருபோதும் உன்னைத் தாழ்த்திக் கொள்ளாதே.",
            "hi": "अपने मन की शक्ति से अपना उद्धार स्वयं करें, स्वयं को कभी नीचे न गिरने दें।",
            "te": "నీ మనస్సు శక్తితో నిన్ను నీవు ఉద్ధరించుకో, ఎన్నడూ నిన్ను నీవు తగ్గించుకోకు.",
            "kn": "ನಿನ್ನ ಮನಸ್ಸಿನ ಶಕ್ತಿಯಿಂದ ನಿನ್ನನ್ನು ನೀನೇ ಉದ್ಧರಿಸಿಕೋ, ಎಂದಿಗೂ ಕುಗ್ಗಬೇಡ.",
            "ml": "നിന്റെ മനസ്സിന്റെ ശക്തിയാൽ നിന്നെത്തന്നെ ഉയർത്തുക, ഒരിക്കലും തളരാതിരിക്കുക.",
        },
    },
    {
        "source": {
            "en": "Brihadaranyaka Upanishad (1.3.28)",
            "ta": "பிருகதாரண்யக உபநிடதம் (1.3.28)",
            "hi": "बृहदारण्यक उपनिषद (1.3.28)",
            "te": "బృహదారణ్యక ఉపనిషత్తు (1.3.28)",
            "kn": "ಬೃಹದಾರಣ್ಯಕ ಉಪನಿಷತ್ತು (1.3.28)",
            "ml": "ബൃഹദാരണ്യക ഉപനിഷത്ത് (1.3.28)",
        },
        "text": {
            "en": "Lead me from the unreal to the real, from darkness to light, from death to immortality.",
            "ta": "பொய்மையிலிருந்து மெய்மைக்கும், இருளிலிருந்து ஒளிக்கும், மரணத்திலிருந்து அமரத்துவத்திற்கும் என்னை வழிநடத்துவாயாக.",
            "hi": "हमें असत्य से सत्य की ओर, अंधकार से प्रकाश की ओर, मृत्यु से अमरता की ओर ले चलो।",
            "te": "అసత్యం నుండి సత్యం వైపు, చీకటి నుండి వెలుగు వైపు, మరణం నుండి అమరత్వం వైపు నడిపించు.",
            "kn": "ಅಸತ್ಯದಿಂದ ಸತ್ಯದತ್ತ, ಕತ್ತಲೆಯಿಂದ ಬೆಳಕಿನತ್ತ, ಮೃತ್ಯುವಿನಿಂದ ಅಮರತ್ವದತ್ತ ನಮ್ಮನ್ನು ನಡೆಸು.",
            "ml": "അസത്യത്തിൽ നിന്ന് സത്യത്തിലേക്കും ഇരുട്ടിൽ നിന്ന് വെളിച്ചത്തിലേക്കും മരണത്തിൽ നിന്ന് അമരത്വത്തിലേക്കും നയിക്കേണമേ.",
        },
    },
    {
        "source": {
            "en": "Isha Upanishad (1)",
            "ta": "ஈசாவாஸ்ய உபநிடதம் (1)",
            "hi": "ईशावास्य उपनिषद (1)",
            "te": "ఈశావాస్య ఉపనిషత్తు (1)",
            "kn": "ಈಶಾವಾಸ್ಯ ಉಪನಿಷತ್ತು (1)",
            "ml": "ഈശാവാസ്യ ഉപനിഷത്ത് (1)",
        },
        "text": {
            "en": "All this universe is pervaded by the Divine; enjoy what is given with detachment and gratitude.",
            "ta": "இப்பிரபஞ்சம் முழுவதும் இறைவனால் நிறைந்துள்ளது; நன்றியுடனும் பற்றற்ற மனதுடனும் வாழ்க.",
            "hi": "यह संपूर्ण ब्रह्मांड ईश्वर से व्याप्त है; कृतज्ञता और अनासक्ति के साथ जीवन जिएं।",
            "te": "ఈ విశ్వమంతా దైవంతో నిండి ఉంది; కృతజ్ఞతతో, నిస్వార్థంగా జీవించండి.",
            "kn": "ಈ ಇಡೀ ವಿಶ್ವವು ದೈವದಿಂದ ವ್ಯಾಪಿಸಿದೆ; ಕೃತಜ್ಞತೆಯಿಂದ ಜೀವಿಸಿ.",
            "ml": "ഈ പ്രപഞ്ചമെല്ലാം ഈശ്വരനാൽ നിറഞ്ഞിരിക്കുന്നു; കൃതജ്ഞതയോടെ ജീവിക്കുക.",
        },
    },
    {
        "source": {
            "en": "Yajurveda (36.17)",
            "ta": "யஜுர் வேதம் (36.17)",
            "hi": "यजुर्वेद (36.17)",
            "te": "యజుర్వేదం (36.17)",
            "kn": "ಯಜುರ್ವೇದ (36.17)",
            "ml": "യജുർവേദം (36.17)",
        },
        "text": {
            "en": "May there be peace in the heavens, peace in the atmosphere, and peace upon the earth.",
            "ta": "விண்ணிலும், காற்றிலும், மண்ணிலும் அமைதி நிலவட்டும்.",
            "hi": "अंतरिक्ष में शांति हो, पृथ्वी पर शांति हो, सर्वत्र शांति का वास हो।",
            "te": "ఆకాశంలో, వాతావరణంలో మరియు భూమిపై శాంతి నెలకొనాలి.",
            "kn": "ಆಕಾಶದಲ್ಲಿ, ವಾತಾವರಣದಲ್ಲಿ ಮತ್ತು ಭೂಮಿಯ ಮೇಲೆ ಶಾಂತಿ ನೆಲೆಸಲಿ.",
            "ml": "ആകാശത്തും അന്തരീക്ഷത്തിലും ഭൂമിയിലും സമാധാനം നിലനിൽക്കട്ടെ.",
        },
    },
]

SCRIPTURE_SOURCE_LABELS: Dict[str, Dict[str, str]] = {
    "bhagavad gita": {
        "en": "Bhagavad Gita",
        "ta": "பகவத் கீதை",
        "hi": "भगवद्गीता",
        "te": "భగవద్గీత",
        "kn": "ಭಗವದ್ಗೀತೆ",
        "ml": "ഭഗവദ്ഗീത",
    },
    "katha upanishad": {
        "en": "Katha Upanishad",
        "ta": "கடோபநிஷத்",
        "hi": "कठोपनिषद",
        "te": "కఠోపనిషత్తు",
        "kn": "ಕಠೋಪನಿಷತ್ತು",
        "ml": "കഠോപനിഷത്ത്",
    },
    "brihadaranyaka upanishad": {
        "en": "Brihadaranyaka Upanishad",
        "ta": "பிருகதாரண்யக உபநிடதம்",
        "hi": "बृहदारण्यक उपनिषद",
        "te": "బృహదారణ్యక ఉపనిషత్తు",
        "kn": "ಬೃಹದಾರಣ್ಯಕ ಉಪನಿಷತ್ತು",
        "ml": "ബൃഹദാരണ്യക ഉപനിഷത്ത്",
    },
    "isha upanishad": {
        "en": "Isha Upanishad",
        "ta": "ஈசாவாஸ்ய உபநிடதம்",
        "hi": "ईशावास्य उपनिषद",
        "te": "ఈశావాస్య ఉపనిషత్తు",
        "kn": "ಈಶಾವಾಸ್ಯ ಉಪನಿಷತ್ತು",
        "ml": "ഈശാവാസ്യ ഉപനിഷത്ത്",
    },
    "rigveda": {
        "en": "Rigveda",
        "ta": "ரிக் வேதம்",
        "hi": "ऋग्वेद",
        "te": "ఋగ్వేదం",
        "kn": "ಋಗ್ವೇದ",
        "ml": "ഋഗ്വേദം",
    },
    "yajurveda": {
        "en": "Yajurveda",
        "ta": "யஜுர் வேதம்",
        "hi": "यजुर्वेद",
        "te": "యజుర్వేదం",
        "kn": "ಯಜುರ್ವೇದ",
        "ml": "യജുർവേദം",
    },
    "sacred scripture": {
        "en": "Sacred Scripture",
        "ta": "புனித நூல்",
        "hi": "पवित्र शास्त्र",
        "te": "పవిత్ర గ్రంథం",
        "kn": "ಪವಿತ್ರ ಗ್ರಂಥ",
        "ml": "വിശുദ്ധ ഗ്രന്ഥം",
    },
}


def localize_scripture_citation(raw_citation: str, lang: str) -> str:
    clean = (raw_citation or "Sacred Scripture").strip()
    if lang == "en":
        return clean
    lower_clean = clean.lower()
    for eng_key, lang_map in SCRIPTURE_SOURCE_LABELS.items():
        if eng_key in lower_clean:
            localized_name = lang_map.get(lang) or lang_map["en"]
            pattern = re.compile(re.escape(eng_key), flags=re.IGNORECASE)
            return pattern.sub(localized_name, clean, count=1)
    return clean


QUOTE_HEADERS = {
    "en": "🌟 <b>Quote:</b>",
    "ta": "🌟 <b>பொன்மொழி:</b>",
    "hi": "🌟 <b>अनमोल वचन:</b>",
    "te": "🌟 <b>సూక్తి:</b>",
    "kn": "🌟 <b>ನುಡಿಮುತ್ತು:</b>",
    "ml": "🌟 <b>സന്ദേശം:</b>",
}

WOW_HEADERS = {
    "en": "✨ <b>WoW [Words of Wisdom]:</b>",
    "ta": "✨ <b>WoW [ஞான மொழிகள்]:</b>",
    "hi": "✨ <b>WoW [ज्ञान की बातें]:</b>",
    "te": "✨ <b>WoW [జ్ఞాన వాక్కులు]:</b>",
    "kn": "✨ <b>WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]:</b>",
    "ml": "✨ <b>WoW [ജ്ഞാനവാക്കുകൾ]:</b>",
}

RASI_DISPLAY_NAMES: Dict[str, Dict[str, str]] = {
    "mesham": {"en": "Aries", "ta": "மேஷம்", "hi": "मेष", "te": "మేషం", "kn": "ಮೇಷ", "ml": "മേടം"},
    "rishabam": {"en": "Taurus", "ta": "ரிஷபம்", "hi": "वृषभ", "te": "వృషభం", "kn": "ವೃಷಭ", "ml": "ഇടവം"},
    "mithunam": {"en": "Gemini", "ta": "மிதுனம்", "hi": "मिथुन", "te": "మిథునం", "kn": "ಮಿಥುನ", "ml": "മിഥുനം"},
    "kadagam": {"en": "Cancer", "ta": "கடகம்", "hi": "कर्क", "te": "కర్కాటకం", "kn": "ಕಟಕ", "ml": "കർക്കിടകം"},
    "simmam": {"en": "Leo", "ta": "சிம்மம்", "hi": "सिंह", "te": "సింహం", "kn": "ಸಿಂಹ", "ml": "ചിങ്ങം"},
    "kanni": {"en": "Virgo", "ta": "கன்னி", "hi": "कन्या", "te": "కన్య", "kn": "ಕನ್ಯಾ", "ml": "കന്നി"},
    "thulam": {"en": "Libra", "ta": "துலாம்", "hi": "तुला", "te": "తుల", "kn": "ತುಲಾ", "ml": "തുലാം"},
    "vrischikam": {"en": "Scorpio", "ta": "விருச்சிகம்", "hi": "वृश्चिक", "te": "వృశ్చికం", "kn": "ವೃಶ್ಚಿಕ", "ml": "വൃശ്ചികം"},
    "dhanusu": {"en": "Sagittarius", "ta": "தனுசு", "hi": "धनु", "te": "ధనుస్సు", "kn": "ಧನುಸ್ಸು", "ml": "ധനു"},
    "magaram": {"en": "Capricorn", "ta": "மகரம்", "hi": "मकर", "te": "మకరం", "kn": "ಮಕರ", "ml": "മകരം"},
    "kumbam": {"en": "Aquarius", "ta": "கும்பம்", "hi": "कुंभ", "te": "కుంభం", "kn": "ಕುಂಭ", "ml": "കുംഭം"},
    "meenam": {"en": "Pisces", "ta": "மீனம்", "hi": "मीन", "te": "మీనం", "kn": "ಮೀನ", "ml": "മീനം"},
}

RASI_SYMBOLS: Dict[str, Tuple[str, str]] = {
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

RASI_SPECIFIC_POINTS: Dict[str, Dict[str, List[str]]] = {
    "mesham": {
        "en": [
            "Bold initiative opens a promising door early",
            "Channel high energy into one clear priority",
            "Direct, honest words resolve a pending matter",
        ],
        "ta": [
            "துணிச்சலான தொடக்கம் இன்று புதிய வாய்ப்பைத் திறக்கும்",
            "உங்கள் ஆற்றலை ஒரே முக்கிய இலக்கில் செலுத்துங்கள்",
            "நேர்மையான பேச்சு நிலுவையில் உள்ள விஷயத்தைத் தீர்க்கும்",
        ],
        "hi": [
            "साहसी पहल आज एक नया अवसर खोलेगी",
            "अपनी ऊर्जा को एक स्पष्ट प्राथमिकता पर केंद्रित करें",
            "स्पष्ट और ईमानदार संवाद से रुका कार्य सुलझेगा",
        ],
        "te": [
            "ధైర్యమైన అడుగు నేడు కొత్త అవకాశాన్ని తెరుస్తుంది",
            "మీ శక్తిని ఒక ముఖ్యమైన లక్ష్యంపై కేంద్రీకరించండి",
            "స్పష్టమైన మాటలు పెండింగ్ పనిని పరిష్కరిస్తాయి",
        ],
        "kn": [
            "ಧೈರ್ಯಶಾಲಿ ಹೆಜ್ಜೆ ಇಂದು ಹೊಸ ಅವಕಾಶವನ್ನು ತೆರೆಯುತ್ತದೆ",
            "ನಿಮ್ಮ ಶಕ್ತಿಯನ್ನು ಒಂದು ಸ್ಪಷ್ಟ ಗುರಿಯತ್ತ ಹರಿಸಿ",
            "ನೇರ ಮಾತು ಬಾಕಿ ಇರುವ ವಿಷಯವನ್ನು ಬಗೆಹರಿಸುತ್ತದೆ",
        ],
        "ml": [
            "ധീരമായ തുടക്കം ഇന്ന് പുതിയ അവസരം തുറക്കും",
            "നിങ്ങളുടെ ഊർജ്ജം ഒരു പ്രധാന ലക്ഷ്യത്തിൽ കേന്ദ്രീകരിക്കുക",
            "വ്യക്തമായ സംസാരം നിലവിലുള്ള കാര്യം പരിഹരിക്കും",
        ],
    },
    "rishabam": {
        "en": [
            "Patient persistence strengthens financial and practical plans",
            "Grounded decisions bring lasting comfort at home",
            "Steady craftsmanship earns quiet appreciation",
        ],
        "ta": [
            "பொறுமையான முயற்சி நடைமுறைத் திட்டங்களை வலுப்படுத்தும்",
            "நிதானமான முடிவுகள் இல்லத்தில் அமைதியைத் தரும்",
            "உங்கள் நேர்த்தியான உழைப்பு பாராட்டைப் பெறும்",
        ],
        "hi": [
            "धैर्यपूर्ण प्रयास से व्यावहारिक योजनाएं मजबूत होंगी",
            "संतुलित निर्णय घर-परिवार में सुख-शांति लाएंगे",
            "आपकी लगन और कार्यकुशलता को सराहना मिलेगी",
        ],
        "te": [
            "ఓర్పుతో కూడిన కృషి ఆచరణాత్మక ప్రణాళికలను బలపరుస్తుంది",
            "స్థిరమైన నిర్ణయాలు ఇంట్లో ప్రశాంతతను తెస్తాయి",
            "మీ శ్రద్ధతో కూడిన పని ప్రశంసలు అందుకుంటుంది",
        ],
        "kn": [
            "ತಾಳ್ಮೆಯ ಪ್ರಯತ್ನ ಪ್ರಾಯೋಗಿಕ ಯೋಜನೆಗಳನ್ನು ಬಲಪಡಿಸುತ್ತದೆ",
            "ಸ್ಥಿರ ನಿರ್ಧಾರಗಳು ಮನೆಯಲ್ಲಿ ನೆಮ್ಮದಿ ತರುತ್ತವೆ",
            "ನಿಮ್ಮ ಶ್ರದ್ಧೆಯ ಕೆಲಸ ಮೆಚ್ಚುಗೆ ಗಳಿಸುತ್ತದೆ",
        ],
        "ml": [
            "ക്ഷമയോടെയുള്ള പരിശ്രമം പ്രായോഗിക പദ്ധതികളെ ശക്തിപ്പെടുത്തും",
            "ഉറച്ച തീരുമാനങ്ങൾ വീട്ടിൽ സമാധാനം നൽകും",
            "നിങ്ങളുടെ ആത്മാർത്ഥമായ പ്രവർത്തനം പ്രശംസ നേടും",
        ],
    },
    "mithunam": {
        "en": [
            "Agile thinking turns a quick conversation into a fresh idea",
            "Organize notes and messages before committing",
            "Curiosity connects you with helpful people today",
        ],
        "ta": [
            "சுறுசுறுப்பான சிந்தனை உரையாடலைப் புதிய யோசனையாக மாற்றும்",
            "முடிவெடுக்கும் முன் தகவல்களை ஒழுங்குபடுத்துங்கள்",
            "புதிய விஷயங்களை அறியும் ஆர்வம் நல்ல தொடர்புகளைத் தரும்",
        ],
        "hi": [
            "तीव्र सोच आज एक संक्षिप्त संवाद को नए विचार में बदलेगी",
            "प्रतिबद्धता से पहले अपनी जानकारी व्यवस्थित करें",
            "जिज्ञासा आज आपको सहयोगी लोगों से जोड़ेगी",
        ],
        "te": [
            "చురుకైన ఆలోచన సంభాషణను కొత్త ఆలోచనగా మారుస్తుంది",
            "నిర్ణయం తీసుకునే ముందు వివరాలను క్రమబద్ధీకరించండి",
            "జిజ్ఞాస నేడు సహాయపడే వ్యక్తులతో కలుపుతుంది",
        ],
        "kn": [
            "ಚುರುಕಾದ ಆಲೋಚನೆ ಸಂಭಾಷಣೆಯನ್ನು ಹೊಸ ಕಲ್ಪನೆಯಾಗಿಸುತ್ತದೆ",
            "ನಿರ್ಧಾರಕ್ಕೂ ಮುನ್ನ ಮಾಹಿತಿಯನ್ನು ವ್ಯವಸ್ಥಿತಗೊಳಿಸಿ",
            "ಕುತೂಹಲ ಇಂದು ಸಹಾಯಕ ಜನರೊಂದಿಗೆ ಸಂಪರ್ಕ ಕಲ್ಪಿಸುತ್ತದೆ",
        ],
        "ml": [
            "ചുറുചുറുക്കുള്ള ചിന്ത സംഭാഷണത്തെ പുതിയ ആശയമാക്കി മാറ്റും",
            "തീരുമാനമെടുക്കുന്നതിന് മുൻപ് വിവരങ്ങൾ ക്രമീകരിക്കുക",
            "അറിയാനുള്ള ആകാംക്ഷ ഇന്ന് നല്ല ബന്ധങ്ങൾ നൽകും",
        ],
    },
    "kadagam": {
        "en": [
            "Thoughtful care deepens trust with family and close allies",
            "Trust your intuition when pacing personal commitments",
            "A calm home routine restores emotional clarity",
        ],
        "ta": [
            "அக்கறையான அணுகுமுறை குடும்ப உறவுகளில் நம்பிக்கையை வளர்க்கும்",
            "முக்கிய முடிவுகளில் உங்கள் உள்ளுணர்வை நம்புங்கள்",
            "அமைதியான இல்லச் சூழல் மனத் தெளிவைத் தரும்",
        ],
        "hi": [
            "संवेदनशील देखभाल परिवार और अपनों के बीच विश्वास बढ़ाएगी",
            "व्यक्तिगत निर्णयों में अपनी अंतर्ज्ञान शक्ति पर भरोसा रखें",
            "शांत दिनचर्या मन को स्पष्टता और सुकून देगी",
        ],
        "te": [
            "శ్రద్ధతో కూడిన ప్రవర్తన కుటుంబంలో నమ్మకాన్ని పెంచుతుంది",
            "వ్యక్తిగత నిర్ణయాలలో మీ అంతర్దృష్టిని నమ్మండి",
            "ప్రశాంతమైన దినచర్య మనస్సుకు స్పష్టతను ఇస్తుంది",
        ],
        "kn": [
            "ಕಾಳಜಿಯುಳ್ಳ ನಡೆ ಕುಟುಂಬದಲ್ಲಿ ನಂಬಿಕೆಯನ್ನು ಹೆಚ್ಚಿಸುತ್ತದೆ",
            "ವೈಯಕ್ತಿಕ ನಿರ್ಧಾರಗಳಲ್ಲಿ ನಿಮ್ಮ ಒಳಮನಸ್ಸನ್ನು ನಂಬಿ",
            "ಶಾಂತ ದಿನಚರಿ ಮನಸ್ಸಿಗೆ ಸ್ಪಷ್ಟತೆ ನೀಡುತ್ತದೆ",
        ],
        "ml": [
            "കരുതലോടെയുള്ള സമീപനം കുടുംബബന്ധങ്ങളിൽ വിശ്വാസം വർദ്ധിപ്പിക്കും",
            "വ്യക്തിപരമായ തീരുമാനങ്ങളിൽ ഉൾക്കാഴ്ചയെ വിശ്വസിക്കുക",
            "ശാന്തമായ ദിനചര്യ മനസ്സിന് വ്യക്തത നൽകും",
        ],
    },
    "simmam": {
        "en": [
            "Confident leadership inspires cooperation around your goals",
            "Generous encouragement uplifts someone on your team",
            "Creative visibility highlights your strengths today",
        ],
        "ta": [
            "தன்னம்பிக்கையான தலைமை உங்கள் இலக்குகளுக்கு ஒத்துழைப்பைத் தரும்",
            "உங்கள் ஊக்கமளிக்கும் வார்த்தைகள் மற்றவர்களை உயர்த்தும்",
            "படைப்பாற்றல் இன்று உங்கள் திறமையை வெளிப்படுத்தும்",
        ],
        "hi": [
            "आत्मविश्वासपूर्ण नेतृत्व आपके लक्ष्यों में सहयोग दिलाएगा",
            "आपका प्रोत्साहन किसी सहयोगी का मनोबल बढ़ाएगा",
            "रचनात्मक अभिव्यक्ति आज आपकी प्रतिभा को चमकाएगी",
        ],
        "te": [
            "ఆత్మవిశ్వాసంతో కూడిన నాయకత్వం సహకారాన్ని పెంచుతుంది",
            "మీ ప్రోత్సాహం తోటివారిలో ఉత్సాహాన్ని నింపుతుంది",
            "సృజనాత్మకత నేడు మీ ప్రతిభను వెలుగులోకి తెస్తుంది",
        ],
        "kn": [
            "ಆತ್ಮವಿಶ್ವಾಸದ ನಾಯಕತ್ವ ಸಹಕಾರವನ್ನು ಸೆಳೆಯುತ್ತದೆ",
            "ನಿಮ್ಮ ಪ್ರೋತ್ಸಾಹ ಸಹೋದ್ಯೋಗಿಗಳಿಗೆ ಸ್ಫೂರ್ತಿ ನೀಡುತ್ತದೆ",
            "ಸೃಜನಶೀಲತೆ ಇಂದು ನಿಮ್ಮ ಸಾಮರ್ಥ್ಯವನ್ನು ಎತ್ತಿ ತೋರಿಸುತ್ತದೆ",
        ],
        "ml": [
            "ആത്മവിശ്വാസത്തോടെയുള്ള നേതൃത്വം സഹകരണം നേടിത്തരും",
            "നിങ്ങളുടെ പ്രോത്സാഹനം മറ്റുള്ളവർക്ക് ഊർജ്ജം നൽകും",
            "സർഗ്ഗാത്മകത ഇന്ന് നിങ്ങളുടെ കഴിവുകൾ തെളിയിക്കും",
        ],
    },
    "kanni": {
        "en": [
            "Careful attention to detail prevents avoidable delays",
            "Methodical planning brings order to a busy schedule",
            "Practical refinement elevates the quality of your work",
        ],
        "ta": [
            "நுணுக்கமான கவனம் தேவையற்ற தாமதங்களைத் தவிர்க்கும்",
            "திட்டமிட்ட செயல்பாடு பரபரப்பான நாளை ஒழுங்குபடுத்தும்",
            "நடைமுறைச் சீரமைப்பு உங்கள் பணியின் தரத்தை உயர்த்தும்",
        ],
        "hi": [
            "सूक्ष्म विवरणों पर ध्यान अनावश्यक देरी को रोकेगा",
            "व्यवस्थित योजना व्यस्त दिनचर्या को सुचारू बनाएगी",
            "व्यावहारिक सुधार आपके कार्य की गुणवत्ता बढ़ाएगा",
        ],
        "te": [
            "చిన్న వివరాలపై శ్రద్ధ అనవసర ఆలస్యాన్ని నివారిస్తుంది",
            "క్రమబద్ధమైన ప్రణాళిక బిజీ షెడ్యూల్‌ను సులభతరం చేస్తుంది",
            "ఆచరణాత్మక మెరుగుదల మీ పని నాణ్యతను పెంచుతుంది",
        ],
        "kn": [
            "ಸೂಕ್ಷ್ಮ ವಿವರಗಳ ಮೇಲಿನ ಗಮನ ಅನಗತ್ಯ ವಿಳಂಬ ತಪ್ಪಿಸುತ್ತದೆ",
            "ವ್ಯವಸ್ಥಿತ ಯೋಜನೆ ಬಿಡುವಿಲ್ಲದ ದಿನವನ್ನು ಸುಗಮಗೊಳಿಸುತ್ತದೆ",
            "ಪ್ರಾಯೋಗಿಕ ಸುಧಾರಣೆ ನಿಮ್ಮ ಕೆಲಸದ ಗುಣಮಟ್ಟ ಹೆಚ್ಚಿಸುತ್ತದೆ",
        ],
        "ml": [
            "സൂക്ഷ്മമായ ശ്രദ്ധ അനാവശ്യ കാലതാമസം ഒഴിവാക്കും",
            "കൃത്യമായ ആസൂത്രണം തിരക്കേറിയ ദിവസത്തെ ക്രമീകരിക്കും",
            "പ്രായോഗിക മെച്ചപ്പെടുത്തൽ ജോലിയുടെ ഗുണനിലവാരം ഉയർത്തും",
        ],
    },
    "thulam": {
        "en": [
            "Balanced judgment helps you weigh choices fairly",
            "Harmonious dialogue bridges differing viewpoints",
            "Graceful poise keeps priorities steady all day",
        ],
        "ta": [
            "சமநிலையான சிந்தனை சரியான முடிவெடுக்க உதவும்",
            "இணக்கமான உரையாடல் கருத்து வேறுபாடுகளை இணைக்கும்",
            "அமைதியான நிதானம் நாள் முழுவதும் முன்னுரிமைகளைக் காக்கும்",
        ],
        "hi": [
            "संतुलित निर्णय क्षमता विकल्पों को सही तरह तौलने में मदद करेगी",
            "सौहार्दपूर्ण संवाद मतभेदों को सुलझाएगा",
            "संयम और संतुलन दिन भर प्राथमिकताओं को स्थिर रखेंगे",
        ],
        "te": [
            "సమతుల్య ఆలోచన సరైన నిర్ణయాలు తీసుకోవడానికి తోడ్పడుతుంది",
            "సామరస్యపూర్వక సంభాషణ భిన్నాభిప్రాయాలను కలుపుతుంది",
            "ప్రశాంతమైన నిగ్రహం రోజంతా ప్రాధాన్యతలను నిలబెడుతుంది",
        ],
        "kn": [
            "ಸಮತೋಲಿತ ವಿವೇಚನೆ ಆಯ್ಕೆಗಳನ್ನು ಸರಿಯಾಗಿ ತೂಗಲು ನೆರವಾಗುತ್ತದೆ",
            "ಸೌಹಾರ್ದಯುತ ಸಂಭಾಷಣೆ ಭಿನ್ನಾಭಿಪ್ರಾಯಗಳನ್ನು ಬೆಸೆಯುತ್ತದೆ",
            "ಶಾಂತ ನಿಲುವು ದಿನವಿಡೀ ಆದ್ಯತೆಗಳನ್ನು ಸ್ಥಿರವಾಗಿಡುತ್ತದೆ",
        ],
        "ml": [
            "സന്തുലിതമായ വിവേചനം ശരിയായ തീരുമാനമെടുക്കാൻ സഹായിക്കും",
            "സൗഹാർദ്ദപരമായ സംഭാഷണം ഭിന്നാഭിപ്രായങ്ങളെ യോജിപ്പിക്കും",
            "ശാന്തമായ സമീപനം ദിവസം മുഴുവൻ മുൻഗണനകൾ നിലനിർത്തും",
        ],
    },
    "vrischikam": {
        "en": [
            "Deep concentration uncovers the root of a complex task",
            "Quiet determination moves a strategic goal forward",
            "Measured discretion protects your momentum today",
        ],
        "ta": [
            "ஆழ்ந்த கவனம் சிக்கலான பணியின் தீர்வை வெளிப்படுத்தும்",
            "அமைதியான உறுதி முக்கிய இலக்கை முன்னேற்றும்",
            "நிதானமான அணுகுமுறை உங்கள் வேகத்தைப் பாதுகாக்கும்",
        ],
        "hi": [
            "गहरी एकाग्रता जटिल कार्य की जड़ तक पहुँचने में मदद करेगी",
            "शांत दृढ़ संकल्प रणनीतिक लक्ष्य को आगे बढ़ाएगा",
            "संयमित विवेक आज आपकी गति को सुरक्षित रखेगा",
        ],
        "te": [
            "లోతైన ఏకాగ్రత క్లిష్టమైన పని మూలాన్ని గుర్తిస్తుంది",
            "నిశ్శబ్ద దృఢ సంకల్పం వ్యూహాత్మక లక్ష్యాన్ని ముందుకు నడిపిస్తుంది",
            "సమయస్ఫూర్తి నేడు మీ వేగాన్ని కాపాడుతుంది",
        ],
        "kn": [
            "ಆಳವಾದ ಏಕಾಗ್ರತೆ ಸಂಕೀರ್ಣ ಕೆಲಸದ ಪರಿಹಾರ ತೋರಿಸುತ್ತದೆ",
            "ಶಾಂತ ದೃಢಸಂಕಲ್ಪ ಪ್ರಮುಖ ಗುರಿಯನ್ನು ಮುಂದಕ್ಕೆ ಕೊಂಡೊಯ್ಯುತ್ತದೆ",
            "ವಿವೇಕಯುತ ನಡೆ ಇಂದು ನಿಮ್ಮ ವೇಗವನ್ನು ಕಾಪಾಡುತ್ತದೆ",
        ],
        "ml": [
            "ആഴത്തിലുള്ള ഏകാഗ്രത സങ്കീർണ്ണമായ കാര്യത്തിന് പരിഹാരം കാണും",
            "ശാന്തമായ നിശ്ചയദാർഢ്യം പ്രധാന ലക്ഷ്യത്തെ മുന്നോട്ട് നയിക്കും",
            "വിവേകപൂർണ്ണമായ സമീപനം ഇന്ന് നിങ്ങളുടെ മുന്നേറ്റം സംരക്ഷിക്കും",
        ],
    },
    "dhanusu": {
        "en": [
            "Broad perspective reveals an encouraging path ahead",
            "Purposeful learning enriches your plans today",
            "Optimistic candor sparks constructive momentum",
        ],
        "ta": [
            "பரந்த பார்வை முன்னால் உள்ள நல்ல பாதையைக் காட்டும்",
            "நோக்கத்துடன் கூடிய கற்றல் உங்கள் திட்டங்களை வளப்படுத்தும்",
            "நேர்மறையான வெளிப்படைத்தன்மை ஆக்கப்பூர்வ வேகத்தைத் தரும்",
        ],
        "hi": [
            "व्यापक दृष्टिकोण आगे का उत्साहजनक मार्ग दिखाएगा",
            "उद्देश्यपूर्ण सीख आज आपकी योजनाओं को समृद्ध करेगी",
            "सकारात्मक स्पष्टवादिता रचनात्मक गति प्रदान करेगी",
        ],
        "te": [
            "విశాల దృక్పథం ముందుకు సాగే ప్రోత్సాహకర మార్గాన్ని చూపుతుంది",
            "లక్ష్యంతో కూడిన అభ్యాసం నేడు మీ ప్రణాళికలను బలపరుస్తుంది",
            "సానుకూల స్పష్టత నిర్మాణాత్మక వేగాన్ని ఇస్తుంది",
        ],
        "kn": [
            "ವಿಶಾಲ ದೃಷ್ಟಿಕೋನ ಮುಂದಿನ ಆಶಾದಾಯಕ ಹಾದಿಯನ್ನು ತೋರಿಸುತ್ತದೆ",
            "ಉದ್ದೇಶಪೂರ್ವಕ ಕಲಿಕೆ ಇಂದು ನಿಮ್ಮ ಯೋಜನೆಗಳನ್ನು ಶ್ರೀಮಂತಗೊಳಿಸುತ್ತದೆ",
            "ಆಶಾವಾದಿ ಸ್ಪಷ್ಟತೆ ರಚನಾತ್ಮಕ ವೇಗವನ್ನು ನೀಡುತ್ತದೆ",
        ],
        "ml": [
            "വിശാലമായ കാഴ്ചപ്പാട് മുന്നിലുള്ള നല്ല വഴി തെളിയിക്കും",
            "ലക്ഷ്യബോധത്തോടെയുള്ള പഠനം ഇന്ന് പദ്ധതികളെ സമ്പന്നമാക്കും",
            "ശുഭാപ്തിവിശ്വാസം ക്രിയാത്മകമായ മുന്നേറ്റം നൽകും",
        ],
    },
    "magaram": {
        "en": [
            "Disciplined structure turns long-term goals into steady milestones",
            "Reliable follow-through strengthens professional trust",
            "Calm stewardship keeps resources well balanced",
        ],
        "ta": [
            "ஒழுங்கான திட்டமிடல் நீண்டகால இலக்குகளை மைல்கற்களாக மாற்றும்",
            "நம்பகமான செயல்பாடு தொழில்முறை நம்பிக்கையை வலுப்படுத்தும்",
            "நிதானமான நிர்வாகம் வளங்களைச் சமநிலையில் வைத்திருக்கும்",
        ],
        "hi": [
            "अनुशासित कार्यशैली दीर्घकालिक लक्ष्यों को ठोस उपलब्धियों में बदलेगी",
            "विश्वसनीय निरंतरता पेशेवर विश्वास को मजबूत करेगी",
            "शांत प्रबंधन संसाधनों को संतुलित रखेगा",
        ],
        "te": [
            "క్రమశిక్షణతో కూడిన ప్రణాళిక దీర్ఘకాలిక లక్ష్యాలను సాధిస్తుంది",
            "నమ్మకమైన పనితీరు వృత్తిపరమైన విశ్వాసాన్ని పెంచుతుంది",
            "ప్రశాంత నిర్వహణ వనరులను సమతుల్యంగా ఉంచుతుంది",
        ],
        "kn": [
            "ಶಿಸ್ತುಬದ್ಧ ಯೋಜನೆ ದೀರ್ಘಕಾಲೀನ ಗುರಿಗಳನ್ನು ಸಾಧಿಸುತ್ತದೆ",
            "ವಿಶ್ವಾಸಾರ್ಹ ಕಾರ್ಯನಿರ್ವಹಣೆ ವೃತ್ತಿಪರ ನಂಬಿಕೆಯನ್ನು ಬಲಪಡಿಸುತ್ತದೆ",
            "ಶಾಂತ ನಿರ್ವಹಣೆ ಸಂಪನ್ಮೂಲಗಳನ್ನು ಸಮತೋಲನದಲ್ಲಿಡುತ್ತದೆ",
        ],
        "ml": [
            "അച്ചടക്കമുള്ള ആസൂത്രണം ദീർഘകാല ലക്ഷ്യങ്ങളെ നേട്ടങ്ങളാക്കും",
            "വിശ്വസനീയമായ പ്രവർത്തനം തൊഴിൽപരമായ വിശ്വാസം വർദ്ധിപ്പിക്കും",
            "ശാന്തമായ പരിപാലനം വിഭവങ്ങളെ സന്തുലിതമായി നിലനിർത്തും",
        ],
    },
    "kumbam": {
        "en": [
            "Original thinking offers a smart solution to an old routine",
            "Collaborative exchange brings fresh perspective",
            "Forward-looking planning keeps you ahead of the curve",
        ],
        "ta": [
            "புதுமையான சிந்தனை பழைய நடைமுறைக்குச் சிறந்த தீர்வைத் தரும்",
            "கூட்டு ஆலோசனை புதிய கண்ணோட்டத்தைக் கொடுக்கும்",
            "தொலைநோக்குத் திட்டமிடல் உங்களை முன்னிலையில் வைத்திருக்கும்",
        ],
        "hi": [
            "मौलिक सोच पुरानी दिनचर्या के लिए एक स्मार्ट समाधान देगी",
            "सहयोगात्मक संवाद नया दृष्टिकोण लाएगा",
            "दूरदर्शी योजना आपको समय से आगे रखेगी",
        ],
        "te": [
            "వినూత్న ఆలోచన పాత పద్ధతికి తెలివైన పరిష్కారాన్ని ఇస్తుంది",
            "సహకార చర్చలు కొత్త దృక్కోణాన్ని అందిస్తాయి",
            "దూరదృష్టి ప్రణాళిక మిమ్మల్ని ముందంజలో ఉంచుతుంది",
        ],
        "kn": [
            "ಮೂಲಭೂತ ಆಲೋಚನೆ ಹಳೆಯ ಕ್ರಮಕ್ಕೆ ಚತುರ ಪರಿಹಾರ ನೀಡುತ್ತದೆ",
            "ಸಹಯೋಗದ ಚರ್ಚೆ ಹೊಸ ದೃಷ್ಟಿಕೋನ ತರುತ್ತದೆ",
            "ದೂರದೃಷ್ಟಿಯ ಯೋಜನೆ ನಿಮ್ಮನ್ನು ಮುಂದಿಡುತ್ತದೆ",
        ],
        "ml": [
            "നൂതനമായ ചിന്ത പഴയ രീതികൾക്ക് മികച്ച പരിഹാരം നൽകും",
            "സഹകരണത്തോടെയുള്ള ആശയവിനിമയം പുതിയ കാഴ്ചപ്പാട് നൽകും",
            "ദീർഘവീക്ഷണമുള്ള ആസൂത്രണം നിങ്ങളെ മുന്നിൽ നിർത്തും",
        ],
    },
    "meenam": {
        "en": [
            "Compassionate listening brings peace to meaningful conversations",
            "Gentle reflection clarifies your next creative step",
            "Serene patience turns subtle inspiration into steady action",
        ],
        "ta": [
            "கனிவான செவிமடுத்தல் அர்த்தமுள்ள உரையாடல்களில் அமைதி தரும்",
            "அமைதியான சிந்தனை அடுத்த படைப்புப் படியைத் தெளிவுபடுத்தும்",
            "நிதானமான பொறுமை உள்ளுணர்வைச் செயலாக மாற்றும்",
        ],
        "hi": [
            "सहानुभूतिपूर्ण श्रवण सार्थक संवादों में शांति लाएगा",
            "शांत चिंतन आपके अगले रचनात्मक कदम को स्पष्ट करेगा",
            "सौम्य धैर्य प्रेरणा को स्थिर कार्य में बदलेगा",
        ],
        "te": [
            "సానుభూతితో వినడం అర్థవంతమైన సంభాషణలలో శాంతిని తెస్తుంది",
            "ప్రశాంత ఆలోచన మీ తదుపరి సృజనాత్మక అడుగును స్పష్టం చేస్తుంది",
            "సున్నితమైన ఓర్పు ప్రేరణను స్థిరమైన కార్యాచరణగా మారుస్తుంది",
        ],
        "kn": [
            "ಸಹಾನುಭೂತಿಯ ಆಲಿಸುವಿಕೆ ಅರ್ಥಪೂರ್ಣ ಸಂಭಾಷಣೆಗಳಿಗೆ ಶಾಂತಿ ತರುತ್ತದೆ",
            "ಶಾಂತ ಚಿಂತನೆ ನಿಮ್ಮ ಮುಂದಿನ ಸೃಜನಶೀಲ ಹೆಜ್ಜೆಯನ್ನು ಸ್ಪಷ್ಟಪಡಿಸುತ್ತದೆ",
            "ಸೌಮ್ಯ ತಾಳ್ಮೆ ಪ್ರೇರಣೆಯನ್ನು ಸ್ಥಿರ ಕ್ರಿಯೆಯಾಗಿ ಬದಲಾಯಿಸುತ್ತದೆ",
        ],
        "ml": [
            "കരുണയോടെയുള്ള ശ്രവണം അർത്ഥവത്തായ സംഭാഷണങ്ങളിൽ സമാധാനം നൽകും",
            "ശാന്തമായ ചിന്ത അടുത്ത സർഗ്ഗാത്മക ചുവട് വ്യക്തമാക്കും",
            "സൗമ്യമായ ക്ഷമ പ്രചോദനത്തെ സ്ഥിരമായ പ്രവർത്തനമാക്കി മാറ്റും",
        ],
    },
}


def format_rasi_header_line(rasi_code: str, lang: str) -> str:
    rasi_name = (
        RASI_DISPLAY_NAMES.get(rasi_code, {}).get(lang)
        or RASI_DISPLAY_NAMES.get(rasi_code, {}).get("en", rasi_code.title())
    )
    emblem, glyph = RASI_SYMBOLS.get(rasi_code, ("✨", "🔮"))
    return f"• <b>{emblem}/{glyph} {rasi_name}:</b>"


def format_rasi_wow_block(rasi_code: str, lang: str) -> str:
    header_line = format_rasi_header_line(rasi_code, lang)
    points = (
        RASI_SPECIFIC_POINTS.get(rasi_code, {}).get(lang)
        or RASI_SPECIFIC_POINTS.get(rasi_code, {}).get("en")
        or [
            "Clear focus on key priorities",
            "Supportive conversations with family & peers",
            "Steady progress through patient effort",
        ]
    )
    numbered_lines = "\n".join(f"{idx}. {line}" for idx, line in enumerate(points, start=1))
    return f"{header_line}\n{numbered_lines}"


def _normalize_rasi_body_header(raw_body: str, rasi_code: str, lang: str) -> str:
    standard_header = format_rasi_header_line(rasi_code, lang)
    lines = (raw_body or "").strip().splitlines()
    if not lines:
        return format_rasi_wow_block(rasi_code, lang)
    if lines[0].lstrip().startswith("•"):
        lines[0] = standard_header
        return "\n".join(lines)
    return f"{standard_header}\n" + "\n".join(lines)


AUSPICIOUS_HEADERS = {
    "en": "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b>",
    "ta": "⏰ <b>நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]:</b>",
    "hi": "⏰ <b>शुभ समय [अपने निर्णयों की योजना बनाएं]:</b>",
    "te": "⏰ <b>శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]:</b>",
    "kn": "⏰ <b>ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]:</b>",
    "ml": "⏰ <b>ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]:</b>",
}

WEATHER_HEADERS = {
    "en": "🌦 <b>Weather [Plan Your Day]:</b>",
    "ta": "🌤 <b>வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]:</b>",
    "hi": "🌦 <b>मौसम [दिन की योजना]:</b>",
    "te": "🌦 <b>వాతావరణం [రోజు ప్రణాళిక]:</b>",
    "kn": "🌦 <b>ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]:</b>",
    "ml": "🌦 <b>കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]:</b>",
}


# ---------------------------------------------------------------------------
# 3. Locality/City Weather Telemetry (Geocoding + Open-Meteo Forecast)
# ---------------------------------------------------------------------------
WMO_WEATHER_LABELS: Dict[int, Dict[str, str]] = {
    0: {"en": "Clear sky", "ta": "தெளிவான வானம்", "hi": "साफ आसमान", "te": "నిర్మలమైన ఆకాశం", "kn": "ಸ್ಪಷ್ಟ ಆಕಾಶ", "ml": "തെളിഞ്ഞ ആകാശം"},
    1: {"en": "Mainly clear", "ta": "பெரும்பாலும் தெளிவான வானம்", "hi": "मुख्यतः साफ", "te": "ప్రధానంగా నిర్మలం", "kn": "ಮುಖ್ಯವಾಗಿ ಸ್ಪಷ್ಟ", "ml": "പ്രധാനമായും തെളിഞ്ഞത്"},
    2: {"en": "Partly cloudy", "ta": "லேசான மேகமூட்டம்", "hi": "आंशिक बादल", "te": "పాక్షిక మేఘావృతం", "kn": "ಭಾಗಶಃ ಮೋಡ", "ml": "ഭാഗികമായി മേഘാവൃതം"},
    3: {"en": "Overcast", "ta": "மேகமூட்டமான வானிலை", "hi": "घने बादल", "te": "మేఘావృతం", "kn": "ಮೋಡ ಕವಿದ ವಾತಾವರಣ", "ml": "മേഘാവൃതം"},
    45: {"en": "Morning mist/fog", "ta": "காலை பனிமூட்டம்", "hi": "सुबह का कोहरा", "te": "ఉదయపు పొగమంచు", "kn": "ಮುಂಜಾನೆ ಮಂಜು", "ml": "പ്രഭാത മൂടൽമഞ്ഞ്"},
    51: {"en": "Light drizzle", "ta": "லேசான தூறல்", "hi": "हल्की फुहार", "te": "తేలికపాటి చినుకులు", "kn": "ತುಂತುರು ಮಳೆ", "ml": "ചെറിയ ചാറ്റൽമഴ"},
    61: {"en": "Light rain", "ta": "லேசான மழை", "hi": "हल्की बारिश", "te": "తేలికపాటి వర్షం", "kn": "ಸಾಧಾರಣ ಮಳೆ", "ml": "ചെറിയ മഴ"},
    63: {"en": "Moderate rain", "ta": "மிதமான மழை", "hi": "मध्यम बारिश", "te": "మోస్తరు వర్షం", "kn": "ಮಧ್ಯಮ ಮಳೆ", "ml": "മിതമായ മഴ"},
    80: {"en": "Passing showers", "ta": "விட்டுவிட்டு மழை", "hi": "बौछारें", "te": "జల్లులు", "kn": "ಮಳೆ ತುಂತುರು", "ml": "മഴച്ചാറ്റൽ"},
    95: {"en": "Thunderstorm alert", "ta": "இடியுடன் கூடிய மழை", "hi": "गरज के साथ बारिश", "te": "ఉరుములతో కూడిన వర్షం", "kn": "ಗುಡುಗು ಸಹಿತ ಮಳೆ", "ml": "ഇടിമിന്നലോടുകൂടിയ മഴ"},
}


def _describe_wmo_code(code: int, lang: str) -> str:
    bucket = 0
    if code in WMO_WEATHER_LABELS:
        bucket = code
    elif code in (45, 48):
        bucket = 45
    elif 51 <= code <= 57:
        bucket = 51
    elif code in (61, 66, 80):
        bucket = 61
    elif code in (63, 65, 67, 81, 82):
        bucket = 63
    elif code >= 95:
        bucket = 95
    elif code == 3:
        bucket = 3
    elif code in (1, 2):
        bucket = 2
    return WMO_WEATHER_LABELS[bucket].get(lang) or WMO_WEATHER_LABELS[bucket]["en"]


async def ensure_locality_geocode_schema(conn: asyncpg.Connection) -> None:
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS locality_geocode_cache (
            locality_key VARCHAR(160) PRIMARY KEY,
            raw_label TEXT NOT NULL,
            resolved_name TEXT,
            latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            admin_state TEXT,
            updated_at TIMESTAMPTZ DEFAULT NOW()
        );
        """
    )


async def geocode_locality_cached(
    conn: asyncpg.Connection,
    session: aiohttp.ClientSession,
    raw_loc: str,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> Tuple[float, float, Optional[str]]:
    loc_key = normalize_locality_key(raw_loc)
    cached = await conn.fetchrow(
        """
        SELECT latitude, longitude, admin_state
        FROM locality_geocode_cache
        WHERE locality_key = $1;
        """,
        loc_key,
    )
    if cached:
        return float(cached["latitude"]), float(cached["longitude"]), cached["admin_state"]

    parts = [p.strip() for p in (raw_loc or "Chennai").split(",") if p.strip()]
    queries: List[str] = []
    if len(parts) >= 2:
        queries.append(f"{parts[0]}, {parts[-1]}, India")
        queries.append(f"{parts[-1]}, India")
    elif parts:
        queries.append(f"{parts[0]}, India")

    lat: Optional[float] = None
    lon: Optional[float] = None
    admin_state: Optional[str] = None
    resolved_name: str = raw_loc
    sem = semaphore or asyncio.Semaphore(8)

    for q in queries:
        try:
            async with sem:
                async with session.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": q, "count": 1, "language": "en", "format": "json"},
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        results = data.get("results") or []
                        if results:
                            top = results[0]
                            lat = float(top["latitude"])
                            lon = float(top["longitude"])
                            admin_state = (top.get("admin1") or "").strip() or None
                            resolved_name = (top.get("name") or raw_loc).strip()
                            break
        except Exception as exc:
            logger.debug("Open-Meteo geocode failed for '%s': %s", q, exc)

    if lat is None or lon is None:
        ck = normalize_city_key(raw_loc)
        lat, lon = CITY_DEFAULT_COORDS.get(ck, (13.0827, 80.2707))

    try:
        await conn.execute(
            """
            INSERT INTO locality_geocode_cache (
                locality_key, raw_label, resolved_name, latitude, longitude, admin_state, updated_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, NOW())
            ON CONFLICT (locality_key)
            DO UPDATE SET
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude,
                admin_state = EXCLUDED.admin_state,
                updated_at = NOW();
            """,
            loc_key,
            raw_loc,
            resolved_name,
            lat,
            lon,
            admin_state,
        )
    except Exception as exc:
        logger.debug("Geocode cache upsert skipped for '%s': %s", loc_key, exc)

    return lat, lon, admin_state


async def fetch_open_meteo_weather(
    session: aiohttp.ClientSession,
    lat: float,
    lon: float,
    raw_loc: str,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> Optional[Dict[str, str]]:
    sem = semaphore or asyncio.Semaphore(8)
    try:
        async with sem:
            async with session.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,weather_code",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                    "timezone": "Asia/Kolkata",
                    "forecast_days": 1,
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)

        daily = data.get("daily") or {}
        current = data.get("current") or {}
        t_min = (daily.get("temperature_2m_min") or [None])[0]
        t_max = (daily.get("temperature_2m_max") or [None])[0]
        rain_prob = (daily.get("precipitation_probability_max") or [0])[0] or 0
        w_code = int(
            (daily.get("weather_code") or [current.get("weather_code") or 1])[0] or 1
        )
        if t_min is None or t_max is None:
            return None

        t_min_i = round(float(t_min))
        t_max_i = round(float(t_max))
        rain_i = round(float(rain_prob))

        rain_labels = {
            "en": f"Rain chance: {rain_i}%",
            "ta": f"மழை வாய்ப்பு: {rain_i}%",
            "hi": f"बारिश की संभावना: {rain_i}%",
            "te": f"వర్షం అవకాశం: {rain_i}%",
            "kn": f"ಮಳೆ ಸಾಧ್ಯತೆ: {rain_i}%",
            "ml": f"മഴ സാധ്യത: {rain_i}%",
        }
        payload: Dict[str, str] = {}
        for lang in LANGS:
            loc_display = await localize_locality_label(
                raw_loc, lang, session=session, semaphore=sem
            )
            cond_text = _describe_wmo_code(w_code, lang)
            payload[lang] = (
                f"{WEATHER_HEADERS[lang]}\n"
                f"📍 {loc_display}: {t_min_i}°C – {t_max_i}°C • {cond_text} | {rain_labels[lang]}"
            )
        return payload
    except Exception as exc:
        logger.debug("Open-Meteo weather fetch failed for (%s, %s): %s", lat, lon, exc)
        return None


# ---------------------------------------------------------------------------
# 4. Gold & Silver Rates ([As of DATE]) — City/State Bucket + Safe Fallback
# ---------------------------------------------------------------------------
def compute_bullion_as_of_date(now_ist: datetime) -> str:
    d = now_ist.date()
    if now_ist.hour < 10:
        d = d - timedelta(days=1)
    if d.weekday() == 6:
        d = d - timedelta(days=1)
    return d.strftime("%d %b %Y")


def resolve_bullion_region(raw_loc: Optional[str], admin_state: Optional[str] = None) -> str:
    ck = normalize_city_key(raw_loc)
    if ck in CITY_TO_BULLION_REGION:
        return CITY_TO_BULLION_REGION[ck]
    if admin_state:
        st = admin_state.strip().lower()
        if "tamil" in st:
            return "TAMIL_NADU"
        if "maharashtra" in st:
            return "MAHARASHTRA"
        if "delhi" in st:
            return "DELHI"
        if "karnataka" in st:
            return "KARNATAKA"
        if "telangana" in st:
            return "TELANGANA"
        if "bengal" in st:
            return "WEST_BENGAL"
        if "kerala" in st:
            return "KERALA"
        if "gujarat" in st:
            return "GUJARAT"
    return "INDIA"


async def fetch_sheet_rows(
    session: aiohttp.ClientSession,
    tab_name: str,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> List[Dict[str, str]]:
    if not GOOGLE_SHEET_CSV_BASE_URL:
        return []
    sem = semaphore or asyncio.Semaphore(8)
    try:
        sep = "&" if "?" in GOOGLE_SHEET_CSV_BASE_URL else "?"
        url = f"{GOOGLE_SHEET_CSV_BASE_URL}{sep}sheet={tab_name}"
        async with sem:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                resp.raise_for_status()
                text = await resp.text()
        return list(csv.DictReader(io.StringIO(text)))
    except Exception as exc:
        logger.warning("Sheet tab '%s' unavailable (%s); using built-in bank.", tab_name, exc)
        return []


def format_bullion_payload(
    g22: str,
    g24: str,
    silver: str,
    as_of_str: str,
    region_key: str = "INDIA",
) -> Dict[str, Any]:
    region_names = BULLION_REGION_LABELS.get(region_key) or BULLION_REGION_LABELS["INDIA"]
    return {
        "region_key": region_key,
        "gold_22k": g22,
        "gold_24k": g24,
        "silver": silver,
        "as_of_date": as_of_str,
        "en": f"🟡 <b>Gold Rate ⚪️ Silver Rate [{region_names['en']} • As of {as_of_str}]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ Silver: {silver}",
        "ta": f"🟡 <b>தங்கம் விலை ⚪️ வெள்ளி விலை [{region_names['ta']} • {as_of_str} நிலவரப்படி]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ வெள்ளி: {silver}",
        "hi": f"🟡 <b>सोना भाव ⚪️ चांदी भाव [{region_names['hi']} • {as_of_str} तक]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ चांदी: {silver}",
        "te": f"🟡 <b>బంగారం ధర ⚪️ వెండి ధర [{region_names['te']} • {as_of_str} నాటికి]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ వెండి: {silver}",
        "kn": f"🟡 <b>ಚಿನ್ನ ದರ ⚪️ ಬೆಳ್ಳಿ ದರ [{region_names['kn']} • {as_of_str} ರಂತೆ]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ ಬೆಳ್ಳಿ: {silver}",
        "ml": f"🟡 <b>സ്വർണ്ണ നിരക്ക് ⚪️ വെള്ളി നിരക്ക് [{region_names['ml']} • {as_of_str} പ്രകാരം]:</b>\n22K: {g22} | 24K: {g24} | ⚪️ വെള്ളി: {silver}",
    }


async def _fetch_prior_bullion_from_cache(
    conn: Optional[asyncpg.Connection],
    region_key: str,
    today_ist: Optional[date],
) -> Optional[Dict[str, Any]]:
    if conn is None or today_ist is None:
        return None
    candidate_keys = (region_key, "INDIA") if region_key != "INDIA" else ("INDIA",)
    for candidate_key in candidate_keys:
        try:
            cached_payload = await conn.fetchval(
                """
                SELECT payload
                FROM daily_shared_cache
                WHERE bucket_type = 'GOLD_INR'
                  AND bucket_key = $1
                  AND edition_date < $2
                ORDER BY edition_date DESC
                LIMIT 1;
                """,
                candidate_key,
                today_ist,
            )
            if cached_payload:
                if isinstance(cached_payload, str):
                    parsed = json.loads(cached_payload)
                    if isinstance(parsed, dict):
                        return parsed
                elif isinstance(cached_payload, dict):
                    return cached_payload
        except Exception as exc:
            logger.debug(
                "Prior GOLD_INR cache lookup failed for key=%s before %s: %s",
                candidate_key,
                today_ist,
                exc,
            )
    return None


async def build_bullion_payloads_by_region(
    session: aiohttp.ClientSession,
    now_ist: datetime,
    regions: Set[str],
    semaphore: Optional[asyncio.Semaphore] = None,
    conn: Optional[asyncpg.Connection] = None,
    today_ist: Optional[date] = None,
) -> Dict[str, Dict[str, Any]]:
    effective_today = today_ist or now_ist.date()
    as_of_str = compute_bullion_as_of_date(now_ist)
    default_g22 = "₹7,140/g"
    default_g24 = "₹7,789/g"
    default_silver = "₹91.50/g"

    sheet_rows = await fetch_sheet_rows(session, "Bullion_Rates", semaphore=semaphore)
    region_overrides: Dict[str, Dict[str, str]] = {}
    for row in sheet_rows:
        rk = (
            row.get("region_key") or row.get("state") or row.get("city") or ""
        ).strip().upper()
        if rk:
            mapped = (
                resolve_bullion_region(rk, rk) if rk not in BULLION_REGION_LABELS else rk
            )
            region_overrides[mapped] = row

    all_regions = set(regions) | {"INDIA"}
    out: Dict[str, Dict[str, Any]] = {}
    for rk in all_regions:
        row = region_overrides.get(rk) or region_overrides.get("INDIA")
        if row:
            g22 = (row.get("gold_22k") or default_g22).strip()
            g24 = (row.get("gold_24k") or default_g24).strip()
            silver = (row.get("silver") or default_silver).strip()
            row_date = (row.get("as_of_date") or "").strip() or as_of_str
        else:
            prior = await _fetch_prior_bullion_from_cache(conn, rk, effective_today)
            if prior:
                g22 = str(prior.get("gold_22k") or default_g22).strip()
                g24 = str(prior.get("gold_24k") or default_g24).strip()
                silver = str(prior.get("silver") or default_silver).strip()
                row_date = str(prior.get("as_of_date") or "").strip() or as_of_str
            else:
                g22, g24, silver, row_date = default_g22, default_g24, default_silver, as_of_str
        out[rk] = format_bullion_payload(g22, g24, silver, row_date, region_key=rk)
    return out


async def select_today_deity(
    sheet_rows: List[Dict[str, str]], today_ist: date
) -> Dict[str, str]:
    day_code = WEEKDAY_CODES[today_ist.weekday()]
    builtin_day = BUILT_IN_DEITY_7DAY[day_code]
    for row in sheet_rows:
        if (row.get("template_type") or "").strip().upper() == "DEITY_DAY" and (
            row.get("key_code") or row.get("lookup_key") or ""
        ).strip().upper() == day_code:
            out: Dict[str, str] = {
                "weekday_code": day_code,
                "weekday": str(today_ist.weekday()),
                "day": day_code.lower(),
            }
            for lang in LANGS:
                body_text = (
                    row.get(f"body_{lang}")
                    or row.get(f"three_words_or_slogan_{lang}")
                    or row.get("body_en")
                    or row.get("three_words_or_slogan_en")
                    or ""
                ).strip()
                if not body_text:
                    out[lang] = builtin_day[lang]
                else:
                    title_text = (
                        row.get(f"title_{lang}")
                        or row.get("title_en")
                        or row.get("display_name_en")
                        or "Daily Blessing"
                    ).strip()
                    out[lang] = f"🪔 <b>{title_text}:</b>\n{body_text}"
            return out
    return {
        "weekday_code": day_code,
        "weekday": str(today_ist.weekday()),
        "day": day_code.lower(),
        **builtin_day,
    }


async def select_today_scripture(
    session: aiohttp.ClientSession,
    today_ist: date,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> Dict[str, str]:
    sheet_rows = [
        r
        for r in await fetch_sheet_rows(session, "Quotes_Bank", semaphore=semaphore)
        if (r.get("active_flag") or "TRUE").strip().upper() == "TRUE"
    ]
    day_offset = max(0, (today_ist - EPOCH_ANCHOR_DATE).days)

    if sheet_rows:
        chosen = sheet_rows[day_offset % len(sheet_rows)]
        raw_src = (
            chosen.get("citation") or chosen.get("scripture_source") or "Sacred Scripture"
        ).strip()
        out_sheet: Dict[str, str] = {}
        for lang in LANGS:
            quote_body = (
                chosen.get(f"{lang}_translation")
                or chosen.get(f"quote_{lang}")
                or chosen.get(f"body_{lang}")
                or chosen.get("en_translation")
                or chosen.get("quote_en")
                or ""
            ).strip()
            localized_src = (
                (chosen.get(f"citation_{lang}") or chosen.get(f"source_{lang}") or "").strip()
                or localize_scripture_citation(raw_src, lang)
            )
            out_sheet[lang] = f'{QUOTE_HEADERS[lang]}\n"{quote_body}" — <i>{localized_src}</i>'
        return out_sheet

    chosen_builtin = BUILT_IN_SCRIPTURE_QUOTES[day_offset % len(BUILT_IN_SCRIPTURE_QUOTES)]
    src_map = chosen_builtin["source"]
    txt_map = chosen_builtin["text"]
    return {
        lang: (
            f'{QUOTE_HEADERS[lang]}\n'
            f'"{(txt_map.get(lang) or txt_map["en"]).strip()}" '
            f'— <i>{(src_map.get(lang) or localize_scripture_citation(src_map["en"], lang)).strip()}</i>'
        )
        for lang in LANGS
    }


def build_wow_map(sheet_rows: List[Dict[str, str]]) -> Dict[str, Dict[str, str]]:
    sheet_rasi_lookup: Dict[str, Dict[str, str]] = {}
    for row in sheet_rows:
        if (row.get("template_type") or "").strip().upper() == "RASI":
            key = (row.get("key_code") or row.get("lookup_key") or "").strip().lower()
            if key:
                sheet_rasi_lookup[key] = row

    out: Dict[str, Dict[str, str]] = {}
    for rasi in RASI_DISPLAY_NAMES.keys():
        if rasi in sheet_rasi_lookup:
            row = sheet_rasi_lookup[rasi]
            out[rasi] = {}
            for lang in LANGS:
                raw_body = (
                    row.get(f"body_{lang}")
                    or row.get(f"three_words_or_slogan_{lang}")
                    or row.get("body_en")
                    or ""
                ).strip()
                body_block = (
                    _normalize_rasi_body_header(raw_body, rasi, lang)
                    if raw_body
                    else format_rasi_wow_block(rasi, lang)
                )
                out[rasi][lang] = f"{WOW_HEADERS[lang]}\n{body_block}"
        else:
            out[rasi] = {
                lang: f"{WOW_HEADERS[lang]}\n{format_rasi_wow_block(rasi, lang)}"
                for lang in LANGS
            }
    return out


def build_default_city_payloads() -> Tuple[Dict[str, str], Dict[str, str]]:
    auspicious_default = {
        "en": (
            f"{AUSPICIOUS_HEADERS['en']}\n"
            "• Nalla Neram: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• Rahukalam: 12:00 PM – 01:30 PM"
        ),
        "ta": (
            f"{AUSPICIOUS_HEADERS['ta']}\n"
            "• நல்ல நேரம்: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• ராகு காலம்: 12:00 PM – 01:30 PM"
        ),
        "hi": (
            f"{AUSPICIOUS_HEADERS['hi']}\n"
            "• शुभ मुहूर्त: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• राहुकाल: 12:00 PM – 01:30 PM"
        ),
        "te": (
            f"{AUSPICIOUS_HEADERS['te']}\n"
            "• శుభ సమయం: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• రాహుకాలం: 12:00 PM – 01:30 PM"
        ),
        "kn": (
            f"{AUSPICIOUS_HEADERS['kn']}\n"
            "• ಶುಭ ಸಮಯ: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• ರಾಹುಕಾಲ: 12:00 PM – 01:30 PM"
        ),
        "ml": (
            f"{AUSPICIOUS_HEADERS['ml']}\n"
            "• ശുഭ സമയം: 07:45 AM – 08:45 AM | 04:45 PM – 05:45 PM\n"
            "• രാഹുകാലം: 12:00 PM – 01:30 PM"
        ),
    }
    weather_default = {
        "en": f"{WEATHER_HEADERS['en']}\n27°C • Partly cloudy morning, light coastal breeze",
        "ta": f"{WEATHER_HEADERS['ta']}\n27°C • லேசான மேகமூட்டத்துடன் இனிமையான காலை தென்றல்",
        "hi": f"{WEATHER_HEADERS['hi']}\n27°C • हल्के बादल और सुहावनी सुबह की हवा",
        "te": f"{WEATHER_HEADERS['te']}\n27°C • పాక్షిక మేఘావృతమైన ఉదయం, తేలికపాటి గాలి",
        "kn": f"{WEATHER_HEADERS['kn']}\n27°C • ಭಾಗಶಃ ಮೋಡ ಕವಿದ ಮುಂಜಾನೆ, ತಂಪಾದ ಗಾಳಿ",
        "ml": f"{WEATHER_HEADERS['ml']}\n27°C • ഭാഗികമായി മേഘാവൃതമായ പ്രഭാതം, ഇളം കാറ്റ്",
    }
    return auspicious_default, weather_default


# ---------------------------------------------------------------------------
# 5. Self-Healing Supabase Schema Guard for daily_shared_cache
# ---------------------------------------------------------------------------
async def ensure_daily_shared_cache_schema(conn: asyncpg.Connection) -> None:
    expected_cols = {"edition_date", "bucket_type", "bucket_key", "payload", "created_at"}
    existing_rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'daily_shared_cache';
        """
    )
    existing_cols = {r["column_name"] for r in existing_rows}

    pk_cols_rows = await conn.fetch(
        """
        SELECT kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        WHERE tc.table_schema = 'public'
          AND tc.table_name = 'daily_shared_cache'
          AND tc.constraint_type = 'PRIMARY KEY';
        """
    )
    pk_cols = {r["column_name"] for r in pk_cols_rows}
    expected_pk = {"edition_date", "bucket_type", "bucket_key"}

    if existing_cols and (not expected_cols.issubset(existing_cols) or pk_cols != expected_pk):
        logger.warning(
            "Schema mismatch detected on daily_shared_cache (cols=%s, pk=%s). Recreating cache table cleanly...",
            sorted(existing_cols),
            sorted(pk_cols),
        )
        await conn.execute("DROP TABLE IF EXISTS daily_shared_cache;")

    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_shared_cache (
            edition_date DATE NOT NULL,
            bucket_type VARCHAR(32) NOT NULL,
            bucket_key VARCHAR(128) NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (edition_date, bucket_type, bucket_key)
        );
        """
    )


async def fetch_active_subscriber_locations(
    conn: asyncpg.Connection,
) -> Tuple[Set[str], Dict[str, str]]:
    """Returns (city_keys, {locality_key: raw_locality_label})."""
    city_keys: Set[str] = {"chennai"}
    locality_map: Dict[str, str] = {"chennai": "Chennai"}

    sub_table_exists = await conn.fetchval(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'subscribers'
        );
        """
    )
    if not sub_table_exists:
        return city_keys, locality_map

    sub_cols = {
        r["column_name"]
        for r in await conn.fetch(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'subscribers';
            """
        )
    }
    select_parts: List[str] = []
    if "locality" in sub_cols:
        select_parts.append(asyncpg.quote_ident("locality"))
    if "city" in sub_cols:
        select_parts.append(asyncpg.quote_ident("city"))
    if not select_parts:
        return city_keys, locality_map

    where_clause = "WHERE COALESCE(is_active, TRUE) = TRUE" if "is_active" in sub_cols else ""
    rows = await conn.fetch(
        f"SELECT {', '.join(select_parts)} FROM public.subscribers {where_clause};"
    )
    for r in rows:
        raw_loc = (r.get("locality") or r.get("city") or "").strip()
        if raw_loc:
            ck = normalize_city_key(raw_loc)
            lk = normalize_locality_key(raw_loc)
            city_keys.add(ck)
            locality_map[lk] = raw_loc
            if ck not in locality_map:
                locality_map[ck] = extract_canonical_city_name(raw_loc)
    return city_keys, locality_map


# ---------------------------------------------------------------------------
# Main Async Cache Builder (Callable directly or by broadcast_daily.py)
# ---------------------------------------------------------------------------
async def build_daily_cache_for_date(target_date_ist: Optional[date] = None) -> int:
    started_at = time.monotonic()
    now_ist = datetime.now(IST)
    today_ist = target_date_ist or now_ist.date()
    today_weekday_code = WEEKDAY_CODES[today_ist.weekday()]
    database_url = _get_database_url()

    logger.info(
        "=== build_daily_cache START | edition_date=%s (%s) | now_ist=%s ===",
        today_ist,
        today_weekday_code,
        now_ist.isoformat(),
    )

    upserted_count = 0
    all_cities: Set[str] = {"chennai"}
    records: List[Tuple[date, str, str, str]] = []
    http_semaphore = asyncio.Semaphore(8)

    raw_conn = await asyncpg.connect(
        dsn=database_url,
        statement_cache_size=0,
        command_timeout=30,
    )
    try:
        async with raw_conn:
            await ensure_daily_shared_cache_schema(raw_conn)
            await ensure_locality_geocode_schema(raw_conn)

            active_cities, locality_map = await fetch_active_subscriber_locations(raw_conn)

            async with aiohttp.ClientSession() as session:
                template_rows = await fetch_sheet_rows(
                    session, "Rasi_Deity_Templates", semaphore=http_semaphore
                )
                deity_payload = await select_today_deity(template_rows, today_ist)
                deity_payload = {
                    **deity_payload,
                    "weekday_code": today_weekday_code,
                    "weekday": str(today_ist.weekday()),
                    "day": today_weekday_code.lower(),
                }
                quote_payload = await select_today_scripture(
                    session, today_ist, semaphore=http_semaphore
                )
                wow_map = build_wow_map(template_rows)
                city_sheet_rows = await fetch_sheet_rows(
                    session, "City_Panchang_Weather", semaphore=http_semaphore
                )

                city_sheet_lookup: Dict[str, Dict[str, str]] = {}
                for row in city_sheet_rows:
                    ck = normalize_city_key(row.get("city_key") or row.get("city") or "")
                    if ck:
                        city_sheet_lookup[ck] = row
                        if ck not in locality_map:
                            locality_map[ck] = extract_canonical_city_name(ck)

                all_cities = active_cities.union(city_sheet_lookup.keys())

                bullion_regions: Set[str] = {"INDIA"}
                for ck in all_cities:
                    bullion_regions.add(resolve_bullion_region(ck))

                locality_weather_payloads: Dict[str, Dict[str, str]] = {}
                for lk, raw_label in sorted(locality_map.items()):
                    lat, lon, admin_state = await geocode_locality_cached(
                        raw_conn, session, raw_label, semaphore=http_semaphore
                    )
                    bullion_regions.add(resolve_bullion_region(raw_label, admin_state))
                    live_w = await fetch_open_meteo_weather(
                        session, lat, lon, raw_label, semaphore=http_semaphore
                    )
                    if live_w:
                        locality_weather_payloads[lk] = live_w

                bullion_by_region = await build_bullion_payloads_by_region(
                    session,
                    now_ist,
                    bullion_regions,
                    semaphore=http_semaphore,
                    conn=raw_conn,
                    today_ist=today_ist,
                )

            auspicious_default, weather_default = build_default_city_payloads()
            deity_json = json.dumps(deity_payload, ensure_ascii=False)

            records = [
                (today_ist, "DEITY_DAY", "TODAY", deity_json),
                (today_ist, "DEITY_DAY", today_weekday_code, deity_json),
                (today_ist, "DEITY_DAY", f"TODAY_{today_weekday_code}", deity_json),
                (today_ist, "QUOTE", "TODAY", json.dumps(quote_payload, ensure_ascii=False)),
            ]

            for rk, b_payload in bullion_by_region.items():
                records.append(
                    (today_ist, "GOLD_INR", rk, json.dumps(b_payload, ensure_ascii=False))
                )

            for ck in sorted(all_cities):
                if ck in city_sheet_lookup:
                    crow = city_sheet_lookup[ck]
                    ausp_payload = {
                        lang: (
                            f"{AUSPICIOUS_HEADERS[lang]}\n"
                            f"{(crow.get(f'auspicious_{lang}') or crow.get('auspicious_en') or auspicious_default[lang].split(chr(10), 1)[1]).strip()}"
                        )
                        for lang in LANGS
                    }
                    weath_payload = locality_weather_payloads.get(ck) or {
                        lang: (
                            f"{WEATHER_HEADERS[lang]}\n"
                            f"{(crow.get(f'weather_{lang}') or crow.get('weather_en') or weather_default[lang].split(chr(10), 1)[1]).strip()}"
                        )
                        for lang in LANGS
                    }
                else:
                    ausp_payload = auspicious_default
                    weath_payload = locality_weather_payloads.get(ck) or weather_default

                records.append(
                    (today_ist, "AUSPICIOUS", ck, json.dumps(ausp_payload, ensure_ascii=False))
                )
                records.append(
                    (today_ist, "WEATHER", ck, json.dumps(weath_payload, ensure_ascii=False))
                )

            for lk, w_payload in sorted(locality_weather_payloads.items()):
                if lk not in all_cities:
                    records.append(
                        (today_ist, "WEATHER", lk, json.dumps(w_payload, ensure_ascii=False))
                    )

            for rasi_key, payload in wow_map.items():
                records.append(
                    (today_ist, "RASI", rasi_key, json.dumps(payload, ensure_ascii=False))
                )

            for edition_dt, b_type, b_key, payload_json in records:
                try:
                    await raw_conn.execute(
                        """
                        INSERT INTO daily_shared_cache (edition_date, bucket_type, bucket_key, payload)
                        VALUES ($1, $2, $3, $4::jsonb)
                        ON CONFLICT (edition_date, bucket_type, bucket_key)
                        DO UPDATE SET payload = EXCLUDED.payload, created_at = NOW();
                        """,
                        edition_dt,
                        b_type,
                        b_key,
                        payload_json,
                    )
                    upserted_count += 1
                except Exception as row_exc:
                    logger.warning(
                        "Cache upsert skipped for date=%s type=%s key=%s: %s",
                        edition_dt,
                        b_type,
                        b_key,
                        row_exc,
                    )
    finally:
        if not raw_conn.is_closed():
            await raw_conn.close()

    elapsed = time.monotonic() - started_at
    logger.info(
        "=== build_daily_cache COMPLETE | edition_date=%s (%s) | cities=%d | upserted=%d/%d | elapsed=%.2fs ===",
        today_ist,
        today_weekday_code,
        len(all_cities),
        upserted_count,
        len(records),
        elapsed,
    )
    return upserted_count


async def main() -> None:
    await build_daily_cache_for_date()


if __name__ == "__main__":
    asyncio.run(main())
