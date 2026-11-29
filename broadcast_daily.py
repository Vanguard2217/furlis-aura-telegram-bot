# broadcast_daily.py — AURA Daily Broadcaster with Full Regional Localization, Bold Action Buttons & Gold/Weather Toggles
import os
import re
import json
import asyncio
import logging
from datetime import datetime, timezone, timedelta
import aiohttp
import asyncpg

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("broadcast_daily")

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
UPI_CHECKOUT_BASE_URL = os.environ.get("UPI_GATEWAY_CHECKOUT_URL", "https://example.com/upi").strip()
IST = timezone(timedelta(hours=5, minutes=30))
TELEGRAM_API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
BATCH_CONCURRENCY = 25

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

_BOLD_UPPER_START = 0x1D5D4
_BOLD_LOWER_START = 0x1D5EE
_BOLD_DIGIT_START = 0x1D7EC


def bold_btn(label: str) -> str:
    clean = re.sub(r"</?b>", "", label, flags=re.IGNORECASE)
    out = []
    for ch in clean:
        o = ord(ch)
        if 65 <= o <= 90:
            out.append(chr(_BOLD_UPPER_START + (o - 65)))
        elif 97 <= o <= 122:
            out.append(chr(_BOLD_LOWER_START + (o - 97)))
        elif 48 <= o <= 57:
            out.append(chr(_BOLD_DIGIT_START + (o - 48)))
        else:
            out.append(ch)
    return "".join(out)


def lbl(lang: str) -> dict:
    return CARD_LABELS.get(lang) or CARD_LABELS["en"]


def get_aura_header(lang: str) -> str:
    return AURA_HEADERS.get(lang) or AURA_HEADERS["en"]


def normalize_city_key(raw_loc: str) -> str:
    city_part = raw_loc.split(",")[-1].strip().lower() if raw_loc else "chennai"
    cleaned = re.sub(r"[^a-z0-9]+", "_", city_part).strip("_")
    return cleaned or "chennai"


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
        rows.append([{"text": bold_btn(L["btn_translate"]), "callback_data": f"translate:en:{edition_date}"}])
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
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS preferred_language VARCHAR(16) DEFAULT 'en';")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS locality TEXT;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS city TEXT;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS rasi VARCHAR(32) DEFAULT 'mesham';")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS show_gold_silver BOOLEAN DEFAULT TRUE;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS show_weather BOOLEAN DEFAULT TRUE;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;")
        await conn.execute("ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();")


async def send_to_subscriber(
    session: aiohttp.ClientSession,
    pool: asyncpg.Pool,
    sub: asyncpg.Record,
    cache_map: dict,
    edition_date: str,
    display_date: str,
) -> bool:
    uid = sub["telegram_id"]
    lang = (sub["preferred_language"] or "en").lower()
    if lang not in CARD_LABELS:
        lang = "en"
    raw_loc = (sub["locality"] or sub["city"] or "Chennai").strip()
    city_key = normalize_city_key(raw_loc)
    rasi_key = (sub["rasi"] or "mesham").strip().lower()
    show_gold_silver = _parse_bool_flag(sub.get("show_gold_silver"), True)
    show_weather = _parse_bool_flag(sub.get("show_weather"), True)

    deity_payload = cache_map.get(("DEITY_DAY", "TODAY"), {})
    rasi_payload = cache_map.get(("RASI", rasi_key), {})
    ausp_payload = cache_map.get(("AUSPICIOUS", city_key)) or cache_map.get(("AUSPICIOUS", "chennai"), {})
    gold_payload = cache_map.get(("GOLD_INR", "INDIA"), {})
    weather_payload = cache_map.get(("WEATHER", city_key)) or cache_map.get(("WEATHER", "chennai"), {})
    quote_payload = cache_map.get(("QUOTE", "TODAY"), {})

    text = render_message(
        deity_payload=deity_payload,
        rasi_payload=rasi_payload,
        ausp_payload=ausp_payload,
        gold_payload=gold_payload,
        weather_payload=weather_payload,
        quote_payload=quote_payload,
        lang=lang,
        edition_date=edition_date,
        display_date=display_date,
        show_gold_silver=show_gold_silver,
        show_weather=show_weather,
    )
    reply_markup = build_inline_keyboard_dict(edition_date, uid, lang)

    for attempt in range(2):
        try:
            async with session.post(
                f"{TELEGRAM_API_BASE}/sendMessage",
                json={
                    "chat_id": uid,
                    "text": text,
                    "parse_mode": "HTML",
                    "reply_markup": reply_markup,
                },
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status == 200:
                    return True
                if resp.status == 403:
                    async with pool.acquire() as conn:
                        await conn.execute(
                            "UPDATE subscribers SET is_active = FALSE, updated_at = NOW() WHERE telegram_id = $1;",
                            uid,
                        )
                    return False
                if resp.status == 429 and attempt == 0:
                    body = await resp.json()
                    retry_after = int(body.get("parameters", {}).get("retry_after", 3))
                    await asyncio.sleep(min(retry_after, 30))
                    continue
                err_txt = await resp.text()
                logger.warning("Telegram sendMessage failed for uid=%s (status=%s): %s", uid, resp.status, err_txt)
                return False
        except Exception as exc:
            logger.warning("Broadcast error for uid=%s (attempt=%d): %s", uid, attempt + 1, exc)
            if attempt == 0:
                await asyncio.sleep(1.5)
    return False


async def run_broadcast() -> None:
    now_ist = datetime.now(IST)
    today_ist = now_ist.date()
    edition_date = today_ist.strftime("%Y-%m-%d")
    display_date = today_ist.strftime("%d %b %Y")

    pool = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=1,
        max_size=5,
        statement_cache_size=0,
    )
    try:
        await ensure_subscribers_schema(pool)

        async with pool.acquire() as conn:
            table_exists = await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'daily_shared_cache'
                );
                """
            )
            cache_map = {}
            if table_exists:
                rows = await conn.fetch(
                    "SELECT bucket_type, bucket_key, payload FROM daily_shared_cache WHERE edition_date = $1;",
                    today_ist,
                )
                cache_map = {
                    (r["bucket_type"], r["bucket_key"]): parse_payload(r["payload"])
                    for r in rows
                }
            else:
                logger.warning("daily_shared_cache table not found; broadcasting with localized fallbacks.")

            subs = await conn.fetch(
                """
                SELECT telegram_id, preferred_language, locality, city, rasi, show_gold_silver, show_weather
                FROM subscribers
                WHERE COALESCE(is_active, TRUE) = TRUE;
                """
            )

        sent = 0
        async with aiohttp.ClientSession() as session:
            for i in range(0, len(subs), BATCH_CONCURRENCY):
                batch = subs[i : i + BATCH_CONCURRENCY]
                results = await asyncio.gather(
                    *(send_to_subscriber(session, pool, s, cache_map, edition_date, display_date) for s in batch)
                )
                sent += sum(1 for ok in results if ok)
                await asyncio.sleep(1.05)

        logger.info("[%s] AURA Broadcast complete: %d/%d delivered.", edition_date, sent, len(subs))
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(run_broadcast())
