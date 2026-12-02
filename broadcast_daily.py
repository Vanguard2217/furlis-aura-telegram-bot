# broadcast_daily.py — AURA Daily Broadcaster with Full Regional Localization, Plain Action Buttons & Gold/Weather Toggles
import asyncio
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Set

import aiohttp
import asyncpg

from build_daily_cache import (
    build_daily_cache_for_date,
    localize_locality_label as _cache_localize_locality_label,
    normalize_locality_key,
    resolve_bullion_region,
    translate_text_resilient as _cache_translate_text_resilient,
)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("broadcast_daily")


def _get_required_env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"{name} environment variable is required.")
    return val


BOT_TOKEN = _get_required_env("TELEGRAM_BOT_TOKEN")
DATABASE_URL = _get_required_env("DATABASE_URL")
UPI_CHECKOUT_BASE_URL = os.environ.get("UPI_GATEWAY_CHECKOUT_URL", "https://example.com/upi").strip()
IST = timezone(timedelta(hours=5, minutes=30))
TELEGRAM_API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
BATCH_CONCURRENCY = 25

WEEKDAY_CODES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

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
    "madurai": "madurai",
    "trichy": "trichy",
    "tiruchirappalli": "trichy",
    "salem": "salem",
    "tirunelveli": "tirunelveli",
    "kochi": "kochi",
    "cochin": "kochi",
    "ahmedabad": "ahmedabad",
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
        "ml": "തിരുനെൽവേലി",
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
        "en": "🪔 <b>Tuesday: 🦚 Lord Murugan Blessing 🦚 &amp; Hanuman Blessing</b>\n<i>🙏 Om Saravanabhava 🙏 || 🙏 Om Hanumate Namaha 🙏</i> May courage, protection, and decisive energy remove every obstacle in your path.",
        "ta": "🪔 <b>செவ்வாய்: 🦚 முருகப்பெருமான் அருள் 🦚 &amp; அனுமன் அருள்</b>\n<i>🙏 ஓம் சரவணபவ 🙏 || 🙏 ஓம் ஹனுமதே நமஹ 🙏</i> துணிச்சலும் பாதுகாப்பும் வெற்றியும் உங்கள் பாதையில் உள்ள அனைத்து தடைகளையும் நீக்கட்டும்.",
        "hi": "🪔 <b>मंगलवार: 🦚 भगवान मुरुगन आशीर्वाद 🦚 &amp; हनुमान आशीर्वाद</b>\n<i>🙏 ॐ शरवणभव 🙏 || 🙏 ॐ हनुमते नमः 🙏</i> साहस, सुरक्षा और निर्णायक ऊर्जा आपके मार्ग की हर बाधा को दूर करे।",
        "te": "🪔 <b>మంగళవారం: 🦚 సుబ్రహ్మణ్య స్వామి ఆశీస్సులు 🦚 &amp; హనుమాన్ ఆశీస్సులు</b>\n<i>🙏 ఓం శరవణభవ 🙏 || 🙏 ఓం హనుమతే నమః 🙏</i> ధైర్యం, రక్షణ మరియు నిర్ణయాత్మక శక్తి మీ మార్గంలోని ప్రతి అడ్డంకిని తొలగించాలి.",
        "kn": "🪔 <b>ಮಂಗಳವಾರ: 🦚 ಸುಬ್ರಹ್ಮಣ್ಯ ಆಶೀರ್ವಾದ 🦚 &amp; ಹನುಮಾನ್ ಆಶೀರ್ವಾದ</b>\n<i>🙏 ಓಂ ಶರವಣಭವ 🙏 || 🙏 ಓಂ ಹನುಮತೇ ನಮಃ 🙏</i> ಧೈರ್ಯ, ರಕ್ಷಣೆ ಮತ್ತು ದೃಢ ಶಕ್ತಿ ನಿಮ್ಮ ಹಾದಿಯ ಪ್ರತಿಯೊಂದು ಅಡೆತಡೆಯನ್ನು ನಿವಾರಿಸಲಿ.",
        "ml": "🪔 <b>ചൊവ്വ: 🦚 സുബ്രഹ്മണ്യ സ്വാമി അനുഗ്രഹം 🦚 &amp; ഹനുമാൻ അനുഗ്രഹം</b>\n<i>🙏 ഓം ശരവണഭവ 🙏 || 🙏 ഓം ഹനുമതേ നമഃ 🙏</i> ധൈര്യവും സംരക്ഷണവും നിശ്ചയദാർഢ്യവും നിങ്ങളുടെ പാതയിലെ എല്ലാ തടസ്സങ്ങളും നീക്കട്ടെ.",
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
        "en": "🪔 <b>Thursday: 🙏 Lord Vishnu Blessing 🙏 📜 Sri Dakshinamurthy Blessing 📜</b>\n<i>🙏 Om Namo Narayanaya 🙏 || 🙏 Om Dakshinamurtaye Namaha 🙏</i> May divine grace illuminate your intellect and bring wise counsel into your day.",
        "ta": "🪔 <b>வியாழன்: 🙏 மகாவிஷ்ணு அருள் 🙏 📜 ஸ்ரீ தட்சிணாமூர்த்தி அருள் 📜</b>\n<i>🙏 ஓம் நமோ நாராயணாய 🙏 || 🙏 ஓம் தட்சிணாமூர்த்தயே நமஹ 🙏</i> தெய்வீக அருள் உங்கள் அறிவை ஒளிரச் செய்து இன்று நல்வழி காட்டட்டும்.",
        "hi": "🪔 <b>गुरुवार: 🙏 भगवान विष्णु आशीर्वाद 🙏 📜 श्री दक्षिणामूर्ति आशीर्वाद 📜</b>\n<i>🙏 ॐ नमो नारायणाय 🙏 || 🙏 ॐ दक्षिणामूर्तये नमः 🙏</i> दिव्य कृपा आपकी बुद्धि को प्रकाशित करे और आपके दिन में सद्बुद्धि लाए।",
        "te": "🪔 <b>గురువారం: 🙏 శ్రీ మహావిష్ణువు ఆశీస్సులు 🙏 📜 శ్రీ దక్షిణామూర్తి ఆశీస్సులు 📜</b>\n<i>🙏 ఓం నమో నారాయణాయ 🙏 || 🙏 ఓం దక్షిణామూర్తయే నమః 🙏</i> దైవ కృప మీ బుద్ధిని ప్రకాశింపజేసి నేడు సద్బుద్ధిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಗುರುವಾರ: 🙏 ಶ್ರೀ ಮಹಾವಿಷ್ಣು ಆಶೀರ್ವಾದ 🙏 📜 ಶ್ರೀ ದಕ್ಷಿಣಾಮೂರ್ತಿ ಆಶೀರ್ವಾದ 📜</b>\n<i>🙏 ಓಂ ನಮೋ ನಾರಾಯಣಾಯ 🙏 || 🙏 ಓಂ ದಕ್ಷಿಣಾಮೂರ್ತಯೇ ನಮಃ 🙏</i> ದೈವ ಕೃಪೆ ನಿಮ್ಮ ಬುದ್ಧಿಯನ್ನು ಬೆಳಗಿಸಿ ಇಂದು ಸನ್ಮಾರ್ಗ ತೋರಲಿ.",
        "ml": "🪔 <b>വ്യാഴം: 🙏 മഹാവിഷ്ണു അനുഗ്രഹം 🙏 📜 ശ്രീ ദക്ഷിണാമൂർത്തി അനുഗ്രഹം 📜</b>\n<i>🙏 ഓം നമോ നാരായണായ 🙏 || 🙏 ഓം ദക്ഷിണാമൂർത്തയേ നമഃ 🙏</i> ദിവ്യാനുഗ്രഹം നിങ്ങളുടെ ബുദ്ധിയെ പ്രകാശിപ്പിക്കുകയും ഇന്ന് നല്ല ഉപദേശം നൽകുകയും ചെയ്യട്ടെ.",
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
        "en": "🪔 <b>Saturday: 🙏 Lord Venkateswara Blessing 🙏</b>\n<i>🙏 Om Namo Venkatesaya 🙏</i> May Govinda's compassion steady your efforts and bless your perseverance with lasting peace.",
        "ta": "🪔 <b>சனி: 🙏 ஸ்ரீ வெங்கடேசப் பெருமாள் அருள் 🙏</b>\n<i>🙏 ஓம் நமோ வெங்கடேசாய 🙏</i> கோவிந்தனின் கருணை உங்கள் முயற்சிகளை உறுதிப்படுத்தி நிலையான அமைதியைத் தரட்டும்.",
        "hi": "🪔 <b>शनिवार: 🙏 भगवान वेंकटेश्वर आशीर्वाद 🙏</b>\n<i>🙏 ॐ नमो वेंकटेशाय 🙏</i> गोविंद की करुणा आपके प्रयासों को स्थिरता दे और आपके धैर्य को स्थायी शांति प्रदान करे।",
        "te": "🪔 <b>శనివారం: 🙏 శ్రీ వేంకటేశ్వర స్వామి ఆశీస్సులు 🙏</b>\n<i>🙏 ఓం నమో వేంకటేశాయ 🙏</i> గోవిందుని కరుణ మీ ప్రయత్నాలకు స్థిరత్వాన్ని ఇచ్చి శాశ్వత శాంతిని ప్రసాదించాలి.",
        "kn": "🪔 <b>ಶನಿವಾರ: 🙏 ಶ್ರೀ ವೆಂಕಟೇಶ್ವರ ಆಶೀರ್ವಾದ 🙏</b>\n<i>🙏 ಓಂ ನಮೋ ವೆಂಕಟೇಶಾಯ 🙏</i> ಗೋವಿಂದನ ಕರುಣೆ ನಿಮ್ಮ ಪ್ರಯತ್ನಗಳನ್ನು ಸ್ಥಿರಗೊಳಿಸಿ ಶಾಶ್ವತ ಶಾಂತಿಯನ್ನು ನೀಡಲಿ.",
        "ml": "🪔 <b>ശനി: 🙏 ശ്രീ വെങ്കടേശ്വര അനുഗ്രഹം 🙏</b>\n<i>🙏 ഓം നമോ വെങ്കടേശായ 🙏</i> ഗോവിന്ദന്റെ കരുണ നിങ്ങളുടെ പരിശ്രമങ്ങൾക്ക് സ്ഥിരതയും ശാശ്വത സമാധാനവും നൽകട്ടെ.",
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

AURA_HEADERS = {
    "en": "ॐ AURA | Daily Morning Grace &amp; Divine Blessings ॐ",
    "ta": "ॐ AURA | காலை அருளும் தெய்வீக ஆசீர்வாதங்களும் ॐ",
    "hi": "ॐ AURA | प्रातः की कृपा और दिव्य आशीर्वाद ॐ",
    "te": "ॐ AURA | ఉదయ కృప మరియు దివ్య ఆశీర్వాదాలు ॐ",
    "kn": "ॐ AURA | ಮುಂಜಾನೆಯ ಕೃಪೆ ಮತ್ತು ದಿವ್ಯ ಆಶೀರ್ವಾದಗಳು ॐ",
    "ml": "ॐ AURA | പ്രഭാത കൃപയും ദിവ്യ അനുഗ്രഹങ്ങളും ॐ",
}
DIVIDER = "━━━━━━━━━━━━━━━━━━━━━━━━━━"

SHORT_DISCLAIMER = (
    "⚖️ <i>General info only (incl. devotional, Rasi, indicative bullion &amp; weather); "
    "not financial, medical, legal, or safety advice. Verify independently.</i>"
)

CARD_LABELS = {
    "en": {
        "blessing_with": "Daily Blessing",
        "gold_rate": "Gold Rate",
        "silver_rate": "Silver Rate",
        "auspicious": "Auspicious Timing [Plan Your Decisions]",
        "wow": "WoW [Words of Wisdom]",
        "quote": "Quote",
        "weather": "Weather [Plan Your Day]",
        "rain_suffix": " • {pct}% rain chance",
        "caution": "⚠️ <b>CAUTION:</b> Heavy rain / snow / low visibility possible—plan extra travel buffer.",
        "umbrella": "☂️ <b>Umbrella Notice:</b> Carry an umbrella or rain cover before stepping out.",
        "care_caution": "💛 <i>Care: Your safety comes first today—travel unhurriedly.</i>",
        "care_umbrella": "💛 <i>Care: May your steps stay dry, safe, and peaceful today.</i>",
        "care_normal": "💛 <i>Care: Wishing you a calm, healthy, and steady day ahead.</i>",
        "btn_profile": "👤 Profile",
        "btn_other": "📣 Other Services",
        "btn_12pillars": "🏛️ 12 Pillars View",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 Help & Feedback",
        "btn_privacy": "🔒 Privacy & Data (DPDPA)",
        "btn_delete": "🗑️ Delete My Data (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
    "ta": {
        "blessing_with": "தினசரி ஆசீர்வாதம்",
        "gold_rate": "தங்கம் விலை",
        "silver_rate": "வெள்ளி விலை",
        "auspicious": "நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]",
        "wow": "WoW [ஞான மொழிகள்]",
        "quote": "பொன்மொழி",
        "weather": "வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]",
        "rain_suffix": " • {pct}% மழை வாய்ப்பு",
        "caution": "⚠️ <b>எச்சரிக்கை:</b> கனமழை / பனி / குறைந்த பார்வை வாய்ப்பு—கவனமாக பயணிக்கவும்.",
        "umbrella": "☂️ <b>குடை அறிவிப்பு:</b> வெளியே செல்லும் முன் குடை எடுத்துச் செல்லவும்.",
        "care_caution": "💛 <i>அக்கறை: உங்கள் பாதுகாப்பே முக்கியம்—அவசரமின்றி பயணிக்கவும்.</i>",
        "care_umbrella": "💛 <i>அக்கறை: இன்று உங்கள் பயணம் பாதுகாப்பாகவும் அமைதியாகவும் அமையட்டும்.</i>",
        "care_normal": "💛 <i>அக்கறை: இன்று அமைதியான, ஆரோக்கியமான நாளாக அமைய வாழ்த்துகள்.</i>",
        "btn_profile": "👤 சுயவிவரம்",
        "btn_other": "📣 மற்ற சேவைகள்",
        "btn_12pillars": "🏛️ 12 தூண்கள் பார்வை",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 உதவி & கருத்து",
        "btn_privacy": "🔒 தனியுரிமை & தரவு (DPDPA)",
        "btn_delete": "🗑️ என் தரவை நீக்கு (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
    "hi": {
        "blessing_with": "दैनिक आशीर्वाद",
        "gold_rate": "सोना भाव",
        "silver_rate": "चांदी भाव",
        "auspicious": "शुभ समय [अपने निर्णयों की योजना बनाएं]",
        "wow": "WoW [ज्ञान की बातें]",
        "quote": "अनमोल वचन",
        "weather": "मौसम [दिन की योजना]",
        "rain_suffix": " • {pct}% बारिश की संभावना",
        "caution": "⚠️ <b>सावधानी:</b> भारी बारिश / कोहरा संभव—यात्रा में अतिरिक्त समय रखें।",
        "umbrella": "☂️ <b>छाता सूचना:</b> बाहर निकलने से पहले छाता या रेन कवर साथ रखें।",
        "care_caution": "💛 <i>देखभाल: आपकी सुरक्षा सर्वोपरि है—संभलकर यात्रा करें।</i>",
        "care_umbrella": "💛 <i>देखभाल: आज आपके कदम सुरक्षित और शांतिपूर्ण रहें।</i>",
        "care_normal": "💛 <i>देखभाल: आपका दिन शांत, स्वस्थ और मंगलमय हो।</i>",
        "btn_profile": "👤 प्रोफ़ाइल",
        "btn_other": "📣 अन्य सेवाएं",
        "btn_12pillars": "🏛️ 12 पिलर्स दृश्य",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 सहायता व प्रतिक्रिया",
        "btn_privacy": "🔒 गोपनीयता व डेटा (DPDPA)",
        "btn_delete": "🗑️ मेरा डेटा हटाएं (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
    "te": {
        "blessing_with": "రోజువారీ ఆశీర్వాదం",
        "gold_rate": "బంగారం ధర",
        "silver_rate": "వెండి ధర",
        "auspicious": "శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]",
        "wow": "WoW [జ్ఞాన వాక్కులు]",
        "quote": "సూక్తి",
        "weather": "వాతావరణం [రోజు ప్రణాళిక]",
        "rain_suffix": " • {pct}% వర్షం అవకాశం",
        "caution": "⚠️ <b>జాగ్రత్త:</b> భారీ వర్షం / పొగమంచు అవకాశం—జాగ్రత్తగా ప్రయాణించండి.",
        "umbrella": "☂️ <b>గొడుగు సూచన:</b> బయటకు వెళ్లే ముందు గొడుగు వెంట తీసుకెళ్లండి.",
        "care_caution": "💛 <i>శ్రద్ధ: మీ భద్రతే ముఖ్యం—నిదానంగా, సురక్షితంగా ప్రయాణించండి.</i>",
        "care_umbrella": "💛 <i>శ్రద్ధ: నేటి మీ ప్రయాణం సురక్షితంగా, ప్రశాంతంగా సాగుగాక.</i>",
        "care_normal": "💛 <i>శ్రద్ధ: మీకు ప్రశాంతమైన, ఆరోగ్యకరమైన రోజు కలగాలని కోరుకుంటున్నాము.</i>",
        "btn_profile": "👤 ప్రొఫైల్",
        "btn_other": "📣 ఇతర సేవలు",
        "btn_12pillars": "🏛️ 12 పిల్లర్స్ వీక్షణ",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 సహాయం & అభిప్రాయం",
        "btn_privacy": "🔒 గోప్యత & డేటా (DPDPA)",
        "btn_delete": "🗑️ నా డేటా తొలగించండి (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
    "kn": {
        "blessing_with": "ದೈನಂದಿನ ಆಶೀರ್ವಾದ",
        "gold_rate": "ಚಿನ್ನ ದರ",
        "silver_rate": "ಬೆಳ್ಳಿ ದರ",
        "auspicious": "ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]",
        "wow": "WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]",
        "quote": "ನುಡಿಮುತ್ತು",
        "weather": "ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]",
        "rain_suffix": " • {pct}% ಮಳೆ ಸಾಧ್ಯತೆ",
        "caution": "⚠️ <b>ಎಚ್ಚರಿಕೆ:</b> ಭಾರೀ ಮಳೆ / ಮಂಜು ಸಾಧ್ಯತೆ—ಜಾಗರೂಕತೆಯಿಂದ ಪ್ರಯಾಣಿಸಿ.",
        "umbrella": "☂️ <b>ಛತ್ರಿ ಸೂಚನೆ:</b> ಹೊರಗೆ ಹೋಗುವ ಮುನ್ನ ಛತ್ರಿ ಜೊತೆಯಲ್ಲಿಡಿ.",
        "care_caution": "💛 <i>ಕಾಳಜಿ: ನಿಮ್ಮ ಸುರಕ್ಷತೆಯೇ ಮುಖ್ಯ—ನಿದಾನವಾಗಿ ಪ್ರಯಾಣಿಸಿ.</i>",
        "care_umbrella": "💛 <i>ಕಾಳಜಿ: ಇಂದಿನ ನಿಮ್ಮ ಹೆಜ್ಜೆಗಳು ಸುರಕ್ಷಿತ ಮತ್ತು ಶಾಂತಿಯುತವಾಗಿರಲಿ.</i>",
        "care_normal": "💛 <i>ಕಾಳಜಿ: ನಿಮಗೆ ಶಾಂತ, ಆರೋಗ್ಯಕರ ಮತ್ತು ಶುಭ ದಿನವಾಗಲಿ.</i>",
        "btn_profile": "👤 ಪ್ರೊಫೈಲ್",
        "btn_other": "📣 ಇತರೆ ಸೇವೆಗಳು",
        "btn_12pillars": "🏛️ 12 ಪಿಲ್ಲರ್ಸ್ ವೀಕ್ಷಣೆ",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 ಬೆಂಬಲ & ಪ್ರತಿಕ್ರಿಯೆ",
        "btn_privacy": "🔒 ಗೌಪ್ಯತೆ ಮತ್ತು ಡೇಟಾ (DPDPA)",
        "btn_delete": "🗑️ ನನ್ನ ಡೇಟಾ ಅಳಿಸಿ (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
    "ml": {
        "blessing_with": "ദൈനംദിന അനുഗ്രഹം",
        "gold_rate": "സ്വർണ്ണ നിരക്ക്",
        "silver_rate": "വെള്ളി നിരക്ക്",
        "auspicious": "ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]",
        "wow": "WoW [ജ്ഞാനവാക്കുകൾ]",
        "quote": "സന്ദേശം",
        "weather": "കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]",
        "rain_suffix": " • {pct}% മഴ സാധ്യത",
        "caution": "⚠️ <b>ജാഗ്രത:</b> കനത്ത മഴ / മൂടൽമഞ്ഞ് സാധ്യത—യാത്രയിൽ ശ്രദ്ധിക്കുക.",
        "umbrella": "☂️ <b>കുട അറിയിപ്പ്:</b> പുറത്തിറങ്ങുന്നതിന് മുൻപ് കുട കരുതുക.",
        "care_caution": "💛 <i>കരുതൽ: നിങ്ങളുടെ സുരക്ഷയാണ് പ്രധാനം—ശ്രദ്ധയോടെ യാത്ര ചെയ്യുക.</i>",
        "care_umbrella": "💛 <i>കരുതൽ: ഇന്നത്തെ യാത്ര സുരക്ഷിതവും സമാധാനപരവുമാകട്ടെ.</i>",
        "care_normal": "💛 <i>കരുതൽ: ശാന്തവും ആരോഗ്യകരവുമായ ഒരു നല്ല ദിവസം ആശംസിക്കുന്നു.</i>",
        "btn_profile": "👤 പ്രൊഫൈൽ",
        "btn_other": "📣 മറ്റ് സേവനങ്ങൾ",
        "btn_12pillars": "🏛️ 12 പില്ലേഴ്സ് കാഴ്ച",
        "btn_pay": "🛍 Shop",
        "btn_support": "💬 സഹായവും പ്രതികരണവും",
        "btn_privacy": "🔒 സ്വകാര്യത & ഡാറ്റ (DPDPA)",
        "btn_delete": "🗑️ എന്റെ ഡാറ്റ നീക്കം ചെയ്യുക (DPDPA)",
        "btn_translate": "🌐 Translate [ENG]",
    },
}

LOCALIZED_FALLBACK_BLOCKS = {
    "en": {
        "deity": "🪔 <b>Daily Blessing:</b> Om Namah Shivaya",
        "wow": "✨ <b>WoW [Words of Wisdom]:</b> Stay steady and focused today.",
        "ausp": "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b> Morning 06:00–07:30 AM",
        "gold": "🟡 <b>Gold Rate ⚪️ Silver Rate [As of {date}]:</b> Updating shortly",
        "weather": "🌦 <b>Weather [Plan Your Day]:</b> Pleasant morning breeze",
        "quote": "🌟 <b>Quote:</b> Stay calm and mindful today.",
    },
    "ta": {
        "deity": "🪔 <b>தினசரி ஆசீர்வாதம்:</b> ஓம் நம சிவாய",
        "wow": "✨ <b>WoW [ஞான மொழிகள்]:</b> இன்று அமைதியுடனும் தெளிவான கவனத்துடனும் செயல்படுங்கள்.",
        "ausp": "⏰ <b>நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]:</b> காலை 06:00–07:30 AM",
        "gold": "🟡 <b>தங்கம் விலை ⚪️ வெள்ளி விலை [{date} நிலவரப்படி]:</b> விரைவில் புதுப்பிக்கப்படும்",
        "weather": "🌦 <b>வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]:</b> இனிமையான காலை தென்றல்",
        "quote": "🌟 <b>பொன்மொழி:</b> இன்று அமைதியுடனும் விழிப்புணர்வுடனும் செயல்படுங்கள்.",
    },
    "hi": {
        "deity": "🪔 <b>दैनिक आशीर्वाद:</b> ॐ नमः शिवाय",
        "wow": "✨ <b>WoW [ज्ञान की बातें]:</b> आज शांत मन और एकाग्रता के साथ आगे बढ़ें।",
        "ausp": "⏰ <b>शुभ समय [अपने निर्णयों की योजना बनाएं]:</b> प्रातः 06:00–07:30 AM",
        "gold": "🟡 <b>सोना भाव ⚪️ चांदी भाव [{date} तक]:</b> शीघ्र अपडेट हो रहा है",
        "weather": "🌦 <b>मौसम [दिन की योजना]:</b> सुहावनी सुबह की हवा",
        "quote": "🌟 <b>अनमोल वचन:</b> आज शांत और सजग रहें।",
    },
    "te": {
        "deity": "🪔 <b>రోజువారీ ఆశీర్వాదం:</b> ఓం నమః శివాయ",
        "wow": "✨ <b>WoW [జ్ఞాన వాక్కులు]:</b> నేడు ప్రశాంతంగా మరియు స్పష్టమైన దృష్టితో ముందుకు సాగండి.",
        "ausp": "⏰ <b>శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]:</b> ఉదయం 06:00–07:30 AM",
        "gold": "🟡 <b>బంగారం ధర ⚪️ వెండి ధర [{date} నాటికి]:</b> త్వరలో నవీకరించబడుతుంది",
        "weather": "🌦 <b>వాతావరణం [రోజు ప్రణాళిక]:</b> ఆహ్లాదకరమైన ఉదయపు గాలి",
        "quote": "🌟 <b>సూక్తి:</b> నేడు ప్రశాంతంగా, ఏకాగ్రతతో ఉండండి.",
    },
    "kn": {
        "deity": "🪔 <b>ದೈನಂದಿನ ಆಶೀರ್ವಾದ:</b> ಓಂ ನಮಃ ಶಿವಾಯ",
        "wow": "✨ <b>WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]:</b> ಇಂದು ಶಾಂತವಾಗಿ ಮತ್ತು ಸ್ಪಷ್ಟ ಗಮನದಿಂದ ಮುನ್ನಡೆಯಿರಿ.",
        "ausp": "⏰ <b>ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]:</b> ಬೆಳಿಗ್ಗೆ 06:00–07:30 AM",
        "gold": "🟡 <b>ಚಿನ್ನ ದರ ⚪️ ಬೆಳ್ಳಿ ದರ [{date} ರಂತೆ]:</b> ಶೀಘ್ರದಲ್ಲೇ ನವೀಕರಿಸಲಾಗುವುದು",
        "weather": "🌦 <b>ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]:</b> ಆಹ್ಲಾದಕರ ಮುಂಜಾನೆಯ ಗಾಳಿ",
        "quote": "🌟 <b>ನುಡಿಮುತ್ತು:</b> ಇಂದು ಶಾಂತವಾಗಿ ಮತ್ತು ಜಾಗರೂಕರಾಗಿರಿ.",
    },
    "ml": {
        "deity": "🪔 <b>ദൈനംദിന അനുഗ്രഹം:</b> ഓം നമഃ ശിവായ",
        "wow": "✨ <b>WoW [ജ്ഞാനവാക്കുകൾ]:</b> ഇന്ന് ശാന്തമായും വ്യക്തമായ ശ്രദ്ധയോടെയും മുന്നോട്ട് പോകുക.",
        "ausp": "⏰ <b>ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]:</b> രാവിലെ 06:00–07:30 AM",
        "gold": "🟡 <b>സ്വർണ്ണ നിരക്ക് ⚪️ വെള്ളി നിരക്ക് [{date} പ്രകാരം]:</b> ഉടൻ അപ്‌ഡേറ്റ് ചെയ്യുന്നതാണ്",
        "weather": "🌦 <b>കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]:</b> പ്രസന്നമായ പ്രഭാത കാറ്റ്",
        "quote": "🌟 <b>സന്ദേശം:</b> ഇന്ന് ശാന്തതയോടെയും ശ്രദ്ധയോടെയും മുന്നോട്ട് നീങ്ങുക.",
    },
}

RASI_DISPLAY_NAMES = {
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


def get_rasi_symbol_header(rasi_code: str, lang: str) -> str:
    code = (rasi_code or "mesham").lower()
    name_label = (
        RASI_DISPLAY_NAMES.get(code, {}).get(lang)
        or RASI_DISPLAY_NAMES.get(code, {}).get("en", code.title())
    )
    emblem, glyph = RASI_SYMBOLS.get(code, ("✨", "🔮"))
    return f"{emblem}/{glyph} {name_label}"


def bold_btn(label: str) -> str:
    """Returns plain unbolded button text without raw HTML tags."""
    return re.sub(r"</?b>", "", label, flags=re.IGNORECASE)


def lbl(lang: str) -> dict:
    return CARD_LABELS.get(lang) or CARD_LABELS["en"]


def get_aura_header(lang: str) -> str:
    return AURA_HEADERS.get(lang) or AURA_HEADERS["en"]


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


def extract_canonical_city_name(raw_loc: Optional[str]) -> str:
    key = normalize_city_key(raw_loc)
    if key in CITY_DISPLAY_NAMES:
        return CITY_DISPLAY_NAMES[key]["en"]
    fallback = (raw_loc or "Chennai").split(",")[-1].strip()
    return fallback.title() if fallback and fallback.isascii() else (fallback or "Chennai")


async def translate_text_via_google(text: str, source_lang: str, target_lang: str) -> str:
    return await _cache_translate_text_resilient(text, source_lang=source_lang, target_lang=target_lang)


async def localize_locality_label(raw_loc: Optional[str], target_lang: str) -> str:
    """Delegates to build_daily_cache's deterministic + resilient locality localizer."""
    return await _cache_localize_locality_label(raw_loc, target_lang)


def parse_payload(raw_payload) -> dict:
    if isinstance(raw_payload, dict):
        return raw_payload
    if isinstance(raw_payload, str):
        try:
            parsed = json.loads(raw_payload)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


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


def _is_under_18(sub: dict, today_ist: date) -> bool:
    if "is_adult" in sub and sub["is_adult"] is not None:
        if _parse_bool_flag(sub["is_adult"], True) is False:
            return True
    dob_raw = sub.get("date_of_birth") or sub.get("dob")
    if not dob_raw:
        return False
    dob_dt: Optional[date] = None
    if isinstance(dob_raw, date) and not isinstance(dob_raw, datetime):
        dob_dt = dob_raw
    elif isinstance(dob_raw, datetime):
        dob_dt = dob_raw.date()
    else:
        for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                dob_dt = datetime.strptime(str(dob_raw).strip(), fmt).date()
                break
            except ValueError:
                continue
    if not dob_dt:
        return False
    age = (
        today_ist.year
        - dob_dt.year
        - ((today_ist.month, today_ist.day) < (dob_dt.month, dob_dt.day))
    )
    return age < 18


def resolve_same_day_deity_payload(
    cache: dict,
    cache_source_date_str: str,
    fallback_date: date,
) -> dict:
    """Resolves DEITY_DAY strictly for the same weekday as the cache date/target date."""
    try:
        effective_dt = date.fromisoformat(cache_source_date_str)
    except Exception:
        effective_dt = fallback_date
    weekday_code = WEEKDAY_CODES[effective_dt.weekday()]
    builtin_day = BUILT_IN_DEITY_7DAY.get(weekday_code) or BUILT_IN_DEITY_7DAY["MON"]

    day_bucket = (
        cache.get(("DEITY_DAY", weekday_code))
        or cache.get(("DEITY_DAY", f"TODAY_{weekday_code}"))
        or {}
    )
    today_bucket = cache.get(("DEITY_DAY", "TODAY")) or {}
    payload_weekday = str(today_bucket.get("weekday_code") or "").strip().upper()

    merged: dict = {"weekday_code": weekday_code}
    for lang in AURA_HEADERS.keys():
        val = ""
        if day_bucket.get(lang):
            val = day_bucket[lang]
        elif payload_weekday == weekday_code and today_bucket.get(lang):
            val = today_bucket[lang]
        elif not payload_weekday and not day_bucket and today_bucket.get(lang):
            val = today_bucket[lang]
        merged[lang] = val or builtin_day.get(lang) or builtin_day["en"]
    return merged


def build_inline_keyboard_dict(edition_date: str, telegram_id: int, lang: str) -> dict:
    L = lbl(lang)
    sep = "&" if "?" in UPI_CHECKOUT_BASE_URL else "?"
    upi_url = f"{UPI_CHECKOUT_BASE_URL}{sep}uid={telegram_id}&ref={edition_date}"
    rows = [
        [
            {"text": bold_btn(L["btn_profile"]), "callback_data": "panel:profile"},
            {"text": bold_btn(L["btn_other"]), "callback_data": "menu:other_services"},
        ],
        [
            {"text": bold_btn(L["btn_pay"]), "url": upi_url},
            {"text": bold_btn(L["btn_support"]), "callback_data": "menu:help_feedback"},
        ],
    ]
    if lang != "en":
        rows.append(
            [{"text": bold_btn(L["btn_translate"]), "callback_data": f"translate:en:{edition_date}"}]
        )
    return {"inline_keyboard": rows}


def render_message(
    deity_payload: dict,
    rasi_payload: dict,
    ausp_payload: dict,
    gold_payload: dict,
    weather_payload: dict,
    quote_payload: dict,
    lang: str,
    edition_date: str,
    display_date: str = "",
    show_gold_silver: bool = True,
    show_weather: bool = True,
    rasi_key: str = "mesham",
) -> str:
    L = lbl(lang)
    wow = L["wow"]
    quote = L["quote"]
    defaults = LOCALIZED_FALLBACK_BLOCKS.get(lang) or LOCALIZED_FALLBACK_BLOCKS["en"]
    hdr = get_aura_header(lang)
    fallback_date_str = display_date or edition_date

    deity_block = deity_payload.get(lang) or defaults["deity"]

    raw_wow = rasi_payload.get(lang) or defaults["wow"]
    wow_block = raw_wow.replace("🌟 <b>Rasi Guidance:</b>", f"✨ <b>{wow}:</b>")
    symbol_header = get_rasi_symbol_header(rasi_key, lang)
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

    raw_ausp = ausp_payload.get(lang) or defaults["ausp"]
    ausp_block = raw_ausp.replace("⏳ <b>Auspicious Timing", "⏰ <b>Auspicious Timing")

    gold_block = gold_payload.get(lang) or defaults["gold"].format(date=fallback_date_str)
    weather_block = weather_payload.get(lang) or defaults["weather"]

    raw_quote = quote_payload.get(lang) or defaults["quote"]
    quote_block = raw_quote.replace(f"✨ <b>{wow}:</b>", f"🌟 <b>{quote}:</b>").replace(
        "✨ <b>WoW [Words of Wisdom]:</b>", f"🌟 <b>{quote}:</b>"
    )

    blocks = [
        f"<b>{hdr}</b>\n{DIVIDER}",
        deity_block,
        wow_block,
        ausp_block,
    ]
    if show_gold_silver:
        blocks.append(gold_block)
    if show_weather:
        blocks.append(weather_block)
    blocks.append(quote_block)

    max_len = 4096 - len(SHORT_DISCLAIMER) - 4
    body = "\n\n".join(blocks)
    while len(body) > max_len and len(blocks) > 2:
        blocks.pop()
        body = "\n\n".join(blocks)

    if len(body) > max_len:
        safe_plain = re.sub(r"<[^>]+>", "", body)
        body = safe_plain[: max_len - 3].rsplit(" ", 1)[0] + "..."

    return f"{body}\n\n{SHORT_DISCLAIMER}"


async def ensure_subscribers_schema(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscribers (
                telegram_id BIGINT PRIMARY KEY,
                preferred_language VARCHAR(16) DEFAULT 'en',
                locality TEXT,
                city TEXT,
                rasi VARCHAR(32) DEFAULT 'mesham',
                show_gold_silver BOOLEAN DEFAULT TRUE,
                show_weather BOOLEAN DEFAULT TRUE,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
            """
        )
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS preferred_language VARCHAR(16) DEFAULT 'en';"
        )
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS locality TEXT;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS city TEXT;")
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS rasi VARCHAR(32) DEFAULT 'mesham';"
        )
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS show_gold_silver BOOLEAN DEFAULT TRUE;"
        )
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS show_weather BOOLEAN DEFAULT TRUE;"
        )
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;"
        )
        await conn.execute(
            "ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();"
        )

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

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_deliveries (
                telegram_id BIGINT NOT NULL,
                edition_date DATE NOT NULL,
                message_id BIGINT,
                delivered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (telegram_id, edition_date)
            );
            """
        )
        await conn.execute("ALTER TABLE daily_deliveries ADD COLUMN IF NOT EXISTS message_id BIGINT;")


async def fetch_already_delivered_ids(pool: asyncpg.Pool, edition_date_obj: date) -> Set[int]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT telegram_id FROM daily_deliveries WHERE edition_date = $1;",
            edition_date_obj,
        )
        return {int(r["telegram_id"]) for r in rows}


async def record_confirmed_delivery(
    pool: asyncpg.Pool,
    telegram_id: int,
    edition_date_obj: date,
    message_id: Optional[int] = None,
) -> None:
    """Recorded strictly AFTER Telegram returns HTTP 200 OK."""
    async with pool.acquire() as conn:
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


async def _get_pinned_message_id(session: aiohttp.ClientSession, chat_id: int) -> Optional[int]:
    try:
        async with session.post(
            f"{TELEGRAM_API_BASE}/getChat",
            json={"chat_id": chat_id},
            timeout=aiohttp.ClientTimeout(total=8),
        ) as resp:
            if resp.status == 200:
                data = await resp.json()
                pinned = (data.get("result") or {}).get("pinned_message") or {}
                pid = pinned.get("message_id")
                return int(pid) if pid is not None else None
    except Exception as exc:
        logger.debug("Could not inspect pinned message for %s: %s", chat_id, exc)
    return None


async def cleanup_previous_unpinned_cards(
    session: aiohttp.ClientSession,
    pool: asyncpg.Pool,
    telegram_id: int,
    today_ist: date,
) -> None:
    """Deletes previous daily cards for this user while keeping any pinned card exempt."""
    async with pool.acquire() as conn:
        prior_rows = await conn.fetch(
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
    if not prior_rows:
        return

    pinned_id = await _get_pinned_message_id(session, telegram_id)
    deleted_dates: List[date] = []

    for r in prior_rows:
        msg_id = int(r["message_id"])
        ed_dt = r["edition_date"]
        if pinned_id is not None and msg_id == pinned_id:
            logger.info(
                "Skipping delete of pinned card msg_id=%s (edition=%s) for user %s.",
                msg_id,
                ed_dt,
                telegram_id,
            )
            continue
        try:
            async with session.post(
                f"{TELEGRAM_API_BASE}/deleteMessage",
                json={"chat_id": telegram_id, "message_id": msg_id},
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                if resp.status == 200:
                    deleted_dates.append(ed_dt)
        except Exception as exc:
            logger.debug("Prior card delete skipped for user %s msg %s: %s", telegram_id, msg_id, exc)

    if deleted_dates:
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


def _is_permanent_block_error(status: int, err_text: str) -> bool:
    if status == 403:
        return True
    if status == 400:
        lower = (err_text or "").lower()
        return any(
            phrase in lower
            for phrase in (
                "bot was blocked by the user",
                "user is deactivated",
                "chat not found",
                "forbidden",
            )
        )
    return False


async def send_telegram_message(
    session: aiohttp.ClientSession,
    pool: asyncpg.Pool,
    telegram_id: int,
    edition_date_obj: date,
    text: str,
    reply_markup: dict,
    semaphore: asyncio.Semaphore,
) -> str:
    """Returns 'delivered', 'blocked', or 'failed'."""
    url = f"{TELEGRAM_API_BASE}/sendMessage"
    payload = {
        "chat_id": telegram_id,
        "text": text,
        "parse_mode": "HTML",
        "reply_markup": reply_markup,
        "disable_web_page_preview": True,
    }
    async with semaphore:
        await cleanup_previous_unpinned_cards(session, pool, telegram_id, edition_date_obj)
        for attempt in range(3):
            try:
                async with session.post(
                    url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    if resp.status == 200:
                        msg_id: Optional[int] = None
                        try:
                            resp_json = await resp.json()
                            raw_mid = (resp_json.get("result") or {}).get("message_id")
                            if raw_mid is not None:
                                msg_id = int(raw_mid)
                        except Exception:
                            msg_id = None
                        await record_confirmed_delivery(
                            pool, telegram_id, edition_date_obj, message_id=msg_id
                        )
                        return "delivered"
                    if resp.status == 429:
                        data = await resp.json()
                        retry_after = data.get("parameters", {}).get("retry_after", 2)
                        await asyncio.sleep(float(retry_after))
                        continue
                    err_text = await resp.text()
                    if _is_permanent_block_error(resp.status, err_text):
                        logger.warning(
                            "Deactivating blocked/unreachable user %s (HTTP %s): %s",
                            telegram_id,
                            resp.status,
                            err_text[:200],
                        )
                        async with pool.acquire() as conn:
                            await conn.execute(
                                "UPDATE subscribers SET is_active = FALSE, updated_at = NOW() WHERE telegram_id = $1;",
                                telegram_id,
                            )
                        return "blocked"
                    logger.error(
                        "Telegram HTTP %s for %s: %s",
                        resp.status,
                        telegram_id,
                        err_text[:200],
                    )
            except Exception as exc:
                logger.warning(
                    "Transient failure attempt %s for %s: %s", attempt + 1, telegram_id, exc
                )
                await asyncio.sleep(1.5)
    return "failed"


async def _process_subscriber_row(
    row,
    session: aiohttp.ClientSession,
    pool: asyncpg.Pool,
    today_ist: date,
    edition_str: str,
    display_date_str: str,
    already_delivered_ids: Set[int],
    cache: dict,
    deity_payload: dict,
    gold_by_region: dict,
    quote_payload: dict,
    semaphore: asyncio.Semaphore,
) -> str:
    sub = dict(row)
    telegram_id = int(sub["telegram_id"])

    if telegram_id in already_delivered_ids:
        return "skipped_delivered"

    if _is_under_18(sub, today_ist):
        logger.info("Skipping subscriber %s due to 18+ age restriction.", telegram_id)
        return "skipped_underage"

    lang = (sub.get("preferred_language") or "en").strip().lower()
    if lang not in AURA_HEADERS:
        lang = "en"
    rasi_key = (sub.get("rasi") or "mesham").strip().lower()
    raw_loc = (sub.get("locality") or sub.get("city") or "chennai").strip()
    city_key = normalize_city_key(raw_loc)
    locality_key = normalize_locality_key(raw_loc)
    region_key = resolve_bullion_region(raw_loc)
    show_gold = _parse_bool_flag(sub.get("show_gold_silver"), True)
    show_weather = _parse_bool_flag(sub.get("show_weather"), True)

    rasi_payload = cache.get(("RASI", rasi_key)) or cache.get(("RASI", "mesham")) or {}
    ausp_payload = (
        cache.get(("AUSPICIOUS", city_key))
        or cache.get(("AUSPICIOUS", "chennai"))
        or {}
    )
    weather_payload = (
        cache.get(("WEATHER", locality_key))
        or cache.get(("WEATHER", city_key))
        or cache.get(("WEATHER", "chennai"))
        or {}
    )
    gold_payload = (
        gold_by_region.get(region_key)
        or gold_by_region.get("INDIA")
        or {}
    )

    text = render_message(
        deity_payload=deity_payload,
        rasi_payload=rasi_payload,
        ausp_payload=ausp_payload,
        gold_payload=gold_payload,
        weather_payload=weather_payload,
        quote_payload=quote_payload,
        lang=lang,
        edition_date=edition_str,
        display_date=display_date_str,
        show_gold_silver=show_gold,
        show_weather=show_weather,
        rasi_key=rasi_key,
    )
    kb = build_inline_keyboard_dict(edition_str, telegram_id, lang)
    return await send_telegram_message(
        session=session,
        pool=pool,
        telegram_id=telegram_id,
        edition_date_obj=today_ist,
        text=text,
        reply_markup=kb,
        semaphore=semaphore,
    )


async def main() -> None:
    started_mono = time.monotonic()
    now_ist = datetime.now(IST)
    today_ist = now_ist.date()
    edition_str = today_ist.isoformat()
    display_date_str = today_ist.strftime("%d %b %Y")
    cache_source_date = edition_str
    used_fallback_cache = False

    logger.info(
        "=== broadcast_daily START | edition_date=%s | now_ist=%s ===",
        edition_str,
        now_ist.isoformat(),
    )

    pool = await asyncpg.create_pool(
        dsn=DATABASE_URL, min_size=2, max_size=10, statement_cache_size=0
    )
    try:
        await ensure_subscribers_schema(pool)
        already_delivered_ids = await fetch_already_delivered_ids(pool, today_ist)

        async with pool.acquire() as conn:
            cache_rows = await conn.fetch(
                "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                today_ist,
            )

        if not cache_rows:
            logger.warning(
                "Cache for %s missing at broadcast time; invoking inline cache builder first...",
                edition_str,
            )
            try:
                await build_daily_cache_for_date(today_ist)
                async with pool.acquire() as conn:
                    cache_rows = await conn.fetch(
                        "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                        today_ist,
                    )
            except Exception as exc:
                logger.error("Inline cache build failed for %s: %s", edition_str, exc)

        async with pool.acquire() as conn:
            if not cache_rows:
                used_fallback_cache = True
                logger.warning(
                    "No cache rows found for exact date %s even after inline build; falling back to latest edition.",
                    edition_str,
                )
                cache_rows = await conn.fetch(
                    """
                    SELECT bucket_type, bucket_key, payload
                    FROM daily_shared_cache
                    WHERE edition_date = (SELECT MAX(edition_date) FROM daily_shared_cache);
                    """
                )
                if cache_rows:
                    latest_dt = await conn.fetchval(
                        "SELECT MAX(edition_date) FROM daily_shared_cache;"
                    )
                    cache_source_date = str(latest_dt)

            subscribers = await conn.fetch(
                "SELECT * FROM subscribers WHERE COALESCE(is_active, TRUE) = TRUE;"
            )

        active_count = len(subscribers)
        if not subscribers:
            logger.info("No active subscribers found. Exiting cleanly.")
            return

        cache = {
            (r["bucket_type"], r["bucket_key"]): parse_payload(r["payload"])
            for r in cache_rows
        }
        deity_payload = resolve_same_day_deity_payload(cache, cache_source_date, today_ist)
        if used_fallback_cache:
            logger.warning(
                "Using fallback cache date %s (%s) while edition_date is %s (%s).",
                cache_source_date,
                deity_payload.get("weekday_code"),
                edition_str,
                WEEKDAY_CODES[today_ist.weekday()],
            )
        gold_by_region = {
            b_key: payload
            for (b_type, b_key), payload in cache.items()
            if b_type == "GOLD_INR"
        }
        quote_payload = cache.get(("QUOTE", "TODAY")) or {}

        semaphore = asyncio.Semaphore(BATCH_CONCURRENCY)
        tasks = []

        async with aiohttp.ClientSession() as session:
            for row in subscribers:
                tasks.append(
                    _process_subscriber_row(
                        row=row,
                        session=session,
                        pool=pool,
                        today_ist=today_ist,
                        edition_str=edition_str,
                        display_date_str=display_date_str,
                        already_delivered_ids=already_delivered_ids,
                        cache=cache,
                        deity_payload=deity_payload,
                        gold_by_region=gold_by_region,
                        quote_payload=quote_payload,
                        semaphore=semaphore,
                    )
                )

            results = await asyncio.gather(*tasks, return_exceptions=True)

        skipped_delivered = sum(1 for r in results if r == "skipped_delivered")
        skipped_underage = sum(1 for r in results if r == "skipped_underage")
        delivered_count = sum(1 for r in results if r == "delivered")
        blocked_count = sum(1 for r in results if r == "blocked")
        failed_count = sum(
            1
            for r in results
            if r not in ("delivered", "blocked", "skipped_delivered", "skipped_underage")
        )
        elapsed = time.monotonic() - started_mono
        end_ist = datetime.now(IST)

        logger.info(
            "=== broadcast_daily COMPLETE | edition_date=%s | cache_date=%s (fallback=%s) | "
            "active_subs=%d | already_delivered=%d | skipped_18plus=%d | delivered=%d | "
            "blocked=%d | failed=%d | elapsed=%.2fs | end_ist=%s ===",
            edition_str,
            cache_source_date,
            used_fallback_cache,
            active_count,
            skipped_delivered,
            skipped_underage,
            delivered_count,
            blocked_count,
            failed_count,
            elapsed,
            end_ist.isoformat(),
        )
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
