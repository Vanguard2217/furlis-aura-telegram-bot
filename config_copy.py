import os
import re
import random
from pathlib import Path
from datetime import datetime, date, timezone, timedelta
from typing import Optional

# ---------------------------------------------------------------------------
# Environment & Configuration Constants
# ---------------------------------------------------------------------------
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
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

# Curated Indian metro, suburban, and street/locality mappings
CURATED_LOCALITY_TRANSLATIONS: dict[str, dict[str, str]] = {
    "chennai": {"en": "Chennai", "ta": "சென்னை", "hi": "चेन्नई", "te": "చెన్నై", "kn": "ಚೆನ್ನೈ", "ml": "ചെന്നൈ"},
    "madras": {"en": "Chennai", "ta": "சென்னை", "hi": "चेन्नई", "te": "చెన్నై", "kn": "ಚೆನ್ನೈ", "ml": "ചെന്നൈ"},
    "adyar": {"en": "Adyar", "ta": "அடையாறு", "hi": "अड्यार", "te": "అడయార్", "kn": "ಅಡ್ಯಾರ್", "ml": "അഡയാർ"},
    "avadi": {"en": "Avadi", "ta": "ஆவடி", "hi": "अवादी", "te": "ఆవడి", "kn": "ಆವಡಿ", "ml": "ആവടി"},
    "jones rd": {"en": "Jones Rd", "ta": "ஜோன்ஸ் சாலை", "hi": "जोन्स रोड", "te": "జోన్స్ రోడ్", "kn": "ಜೋನ್ಸ್ ರಸ್ತೆ", "ml": "ജോൺസ് റോഡ്"},
    "jones road": {"en": "Jones Rd", "ta": "ஜோன்ஸ் சாலை", "hi": "जोन्स रोड", "te": "జోన్స్ రోడ్", "kn": "ಜೋನ್ಸ್ ರಸ್ತೆ", "ml": "ജോൺസ് റോഡ്"},
    "tambaram": {"en": "Tambaram", "ta": "தாம்பரம்", "hi": "तांबरम", "te": "తాంబరం", "kn": "ತಾಂಬರಂ", "ml": "താംബരം"},
    "velachery": {"en": "Velachery", "ta": "வேளச்சேரி", "hi": "वेलाचेरी", "te": "వేలచ్చేరి", "kn": "ವೇಲಚ್ಚೇರಿ", "ml": "വേളച്ചേരി"},
    "anna nagar": {"en": "Anna Nagar", "ta": "அண்ணா நகர்", "hi": "अन्ना नगर", "te": "అన్నా నగర్", "kn": "ಅಣ್ಣಾ ನಗರ", "ml": "അണ്ണാ നഗർ"},
    "t nagar": {"en": "T. Nagar", "ta": "தி. நகர்", "hi": "टी. नगर", "te": "టి. నగర్", "kn": "ಟಿ. ನಗರ", "ml": "ടി. നഗർ"},
    "thyagaraya nagar": {"en": "T. Nagar", "ta": "தி. நகர்", "hi": "टी. नगर", "te": "టి. నగర్", "kn": "ಟಿ. ನಗರ", "ml": "ടി. നഗർ"},
    "guindy": {"en": "Guindy", "ta": "கிண்டி", "hi": "गिंडी", "te": "గిండి", "kn": "ಗಿಂಡಿ", "ml": "ഗിണ്ടി"},
    "mylapore": {"en": "Mylapore", "ta": "மயிலாப்பூர்", "hi": "मायलापुर", "te": "మైలాపూర్", "kn": "ಮೈಲಾಪುರ", "ml": "മൈലാപ്പൂർ"},
    "porur": {"en": "Porur", "ta": "போரூர்", "hi": "पोरूर", "te": "పోరూరు", "kn": "ಪೋರೂರು", "ml": "പോരൂർ"},
    "chromepet": {"en": "Chromepet", "ta": "குரோம்பேட்டை", "hi": "क्रोमपेट", "te": "క్రోంపేట", "kn": "ಕ್ರೋಂಪೇಟೆ", "ml": "ക്രോംപേട്ട്"},
    "mumbai": {"en": "Mumbai", "ta": "மும்பை", "hi": "मुंबई", "te": "ముంబై", "kn": "ಮುಂಬೈ", "ml": "മുംബൈ"},
    "bombay": {"en": "Mumbai", "ta": "மும்பை", "hi": "मुंबई", "te": "ముంబై", "kn": "ಮುಂಬೈ", "ml": "മുംബൈ"},
    "bandra": {"en": "Bandra", "ta": "பாந்த்ரா", "hi": "बांद्रा", "te": "బాంద్రా", "kn": "ಬಾಂದ್ರಾ", "ml": "ബാന്ദ്ര"},
    "andheri": {"en": "Andheri", "ta": "அந்தேரி", "hi": "अंधेरी", "te": "అంధేరి", "kn": "ಅಂಧೇರಿ", "ml": "അന്ധേരി"},
    "powai": {"en": "Powai", "ta": "பொவாய்", "hi": "पवई", "te": "పొవై", "kn": "ಪೊವಾಯಿ", "ml": "പൊവായ്"},
    "delhi": {"en": "Delhi", "ta": "டெல்லி", "hi": "दिल्ली", "te": "ఢిల్లీ", "kn": "ದೆಹಲಿ", "ml": "ഡൽഹി"},
    "new delhi": {"en": "New Delhi", "ta": "புது தில்லி", "hi": "नई दिल्ली", "te": "న్యూ ఢిల్లీ", "kn": "ನವದೆಹಲಿ", "ml": "ന്യൂഡൽഹി"},
    "connaught place": {"en": "Connaught Place", "ta": "கன்னாட் பிளேஸ்", "hi": "कनॉट प्लेस", "te": "కన్నాట్ ప్లేస్", "kn": "ಕನ್ನಾಟ್ ಪ್ಲೇಸ್", "ml": "കൊണാട്ട് പ്ലേസ്"},
    "dwarka": {"en": "Dwarka", "ta": "துவாரகா", "hi": "द्वारका", "te": "ద్వారకా", "kn": "ದ್ವಾರಕಾ", "ml": "ദ്വാരക"},
    "saket": {"en": "Saket", "ta": "சாகேத்", "hi": "साकेत", "te": "సాకేత్", "kn": "ಸಾಕೇತ್", "ml": "സാകേത്"},
    "bengaluru": {"en": "Bengaluru", "ta": "பெங்களூரு", "hi": "बेंगलुरु", "te": "బెంగళూరు", "kn": "ಬೆಂಗಳೂರು", "ml": "ബെംഗളൂരു"},
    "bangalore": {"en": "Bengaluru", "ta": "பெங்களூரு", "hi": "बेंगलुरु", "te": "బెంగళూరు", "kn": "ಬೆಂಗಳೂರು", "ml": "ബെംഗളൂരു"},
    "indiranagar": {"en": "Indiranagar", "ta": "இந்திரா நகர்", "hi": "इंदिरानगर", "te": "ఇందిరానగర్", "kn": "ಇಂದಿರಾನಗರ", "ml": "ഇന്ദിരാനഗർ"},
    "whitefield": {"en": "Whitefield", "ta": "ஒயிட்ஃபீல்ட்", "hi": "व्हाइटफील्ड", "te": "వైట్‌ఫీల్డ్", "kn": "ವೈಟ್‌ಫೀಲ್ಡ್", "ml": "വൈറ്റ്ഫീൽഡ്"},
    "koramangala": {"en": "Koramangala", "ta": "கோரமங்களா", "hi": "कोरमंगला", "te": "కోరమంగళ", "kn": "ಕೋರಮಂಗಲ", "ml": "കോരമംഗല"},
    "jayanagar": {"en": "Jayanagar", "ta": "ஜெயநகர்", "hi": "जयनगर", "te": "జయనగర్", "kn": "ಜಯನಗರ", "ml": "ജയനഗർ"},
    "hyderabad": {"en": "Hyderabad", "ta": "ஹைதராபாத்", "hi": "हैदराबाद", "te": "హైదరాబాద్", "kn": "ಹೈದರಾಬಾದ್", "ml": "ഹൈദരാബാദ്"},
    "hitech city": {"en": "Hitech City", "ta": "ஹைடெக் சிட்டி", "hi": "हाइटेक सिटी", "te": "హైటెక్ సిటీ", "kn": "ಹೈಟೆಕ್ ಸಿಟಿ", "ml": "ഹൈടെക് സിറ്റി"},
    "gachibowli": {"en": "Gachibowli", "ta": "கச்சிபௌலி", "hi": "गचीबोवली", "te": "గచ్చిబౌలి", "kn": "ಗಚ್ಚಿಬೌಲಿ", "ml": "ഗച്ചിബൗളി"},
    "secunderabad": {"en": "Secunderabad", "ta": "செகந்திராபாத்", "hi": "सिकंदराबाद", "te": "సికింద్రాబాద్", "kn": "ಸಿಕಂದರಾಬಾದ್", "ml": "സെക്കന്തരാബാദ്"},
    "kolkata": {"en": "Kolkata", "ta": "கொல்கத்தா", "hi": "कोलकाता", "te": "కోల్‌కతా", "kn": "ಕೋಲ್ಕತ್ತಾ", "ml": "കൊൽക്കത്ത"},
    "salt lake": {"en": "Salt Lake", "ta": "சால்ட் லேக்", "hi": "सॉल्ट लेक", "te": "సాల్ట్ లేక్", "kn": "ಸಾಲ್ಟ್ ಲೇಕ್", "ml": "സാൽട്ട് ലേക്ക്"},
    "pune": {"en": "Pune", "ta": "புனே", "hi": "पुणे", "te": "పూణే", "kn": "ಪುಣೆ", "ml": "പൂനെ"},
    "ahmedabad": {"en": "Ahmedabad", "ta": "அகமதாபாத்", "hi": "अहमदाबाद", "te": "అహ్మదాబాద్", "kn": "ಅಹಮದಾಬಾದ್", "ml": "അഹമ്മദാബാദ്"},
    "kochi": {"en": "Kochi", "ta": "கொச்சி", "hi": "कोच्चि", "te": "కొచ్చి", "kn": "ಕೊಚ್ಚಿ", "ml": "കൊച്ചി"},
    "cochin": {"en": "Kochi", "ta": "கொச்சி", "hi": "कोच्चि", "te": "కొచ్చి", "kn": "ಕೊಚ್ಚಿ", "ml": "കൊച്ചി"},
    "edappally": {"en": "Edappally", "ta": "இடப்பள்ளி", "hi": "एडापल्ली", "te": "ఎడపల్లి", "kn": "ಎಡಪಲ್ಲಿ", "ml": "ഇടപ്പള്ളി"},
    "coimbatore": {"en": "Coimbatore", "ta": "கோயம்புத்தூர்", "hi": "कोयंबटूर", "te": "కోయంబత్తూర్", "kn": "ಕೊಯಮತ್ತೂರು", "ml": "കോയമ്പത്തൂർ"},
    "madurai": {"en": "Madurai", "ta": "மதுரை", "hi": "मदुरै", "te": "మదురై", "kn": "ಮಧುರೈ", "ml": "മധുരൈ"},
    "trichy": {"en": "Trichy", "ta": "திருச்சி", "hi": "त्रिची", "te": "తిరుచ్చి", "kn": "ತಿರುಚ್ಚಿ", "ml": "തിരുച്ചി"},
    "tiruchirappalli": {"en": "Tiruchirappalli", "ta": "திருச்சிராப்பள்ளி", "hi": "तिरुचिरापल्ली", "te": "తిరుచిరాపల్లి", "kn": "ತಿರುಚಿರಾಪಳ್ಳಿ", "ml": "തിരുച്ചിറപ്പള്ളി"},
    "salem": {"en": "Salem", "ta": "சேலம்", "hi": "सलेम", "te": "సేలం", "kn": "ಸೇಲಂ", "ml": "സേലം"},
    "tirunelveli": {"en": "Tirunelveli", "ta": "திருநெல்வேலி", "hi": "तिरुनेलवेली", "te": "తిరునెల్వేలి", "kn": "ತಿರುನಲ್ವೇಲಿ", "ml": "തിരുനെൽവേലി"},
}

# City/state bullion benchmark mapping for GOLD_INR
CITY_TO_BULLION_KEY: dict[str, str] = {
    "chennai": "CHENNAI_TN",
    "madras": "CHENNAI_TN",
    "coimbatore": "CHENNAI_TN",
    "madurai": "CHENNAI_TN",
    "trichy": "CHENNAI_TN",
    "tiruchirappalli": "CHENNAI_TN",
    "salem": "CHENNAI_TN",
    "tirunelveli": "CHENNAI_TN",
    "avadi": "CHENNAI_TN",
    "adyar": "CHENNAI_TN",
    "tambaram": "CHENNAI_TN",
    "velachery": "CHENNAI_TN",
    "anna_nagar": "CHENNAI_TN",
    "t_nagar": "CHENNAI_TN",
    "guindy": "CHENNAI_TN",
    "mylapore": "CHENNAI_TN",
    "mumbai": "MUMBAI_MH",
    "bombay": "MUMBAI_MH",
    "pune": "MUMBAI_MH",
    "bandra": "MUMBAI_MH",
    "andheri": "MUMBAI_MH",
    "powai": "MUMBAI_MH",
    "delhi": "DELHI_DL",
    "new_delhi": "DELHI_DL",
    "connaught_place": "DELHI_DL",
    "dwarka": "DELHI_DL",
    "saket": "DELHI_DL",
    "bengaluru": "BENGALURU_KA",
    "bangalore": "BENGALURU_KA",
    "indiranagar": "BENGALURU_KA",
    "whitefield": "BENGALURU_KA",
    "koramangala": "BENGALURU_KA",
    "jayanagar": "BENGALURU_KA",
    "hyderabad": "HYDERABAD_TS",
    "secunderabad": "HYDERABAD_TS",
    "hitech_city": "HYDERABAD_TS",
    "gachibowli": "HYDERABAD_TS",
    "kolkata": "KOLKATA_WB",
    "salt_lake": "KOLKATA_WB",
    "ahmedabad": "AHMEDABAD_GJ",
    "kochi": "KOCHI_KL",
    "cochin": "KOCHI_KL",
    "edappally": "KOCHI_KL",
}

# 7-Day Deity Blessings (Sunday = 6 ... Saturday = 5) across all 6 languages
SEVEN_DAY_DEITY_BLESSINGS: dict[str, dict[str, str]] = {
    "sun": {
        "en": "Sunday: ☀️ 🙏 Lord Surya Narayana Blessing 🙏 ☀️\n🙏 Om Suryaya Namaha 🙏\nMay radiant clarity, vitality, and steady grace illuminate your path today.",
        "ta": "ஞாயிறு: ☀️ 🙏 சூரிய நாராயண சுவாமி அருள் 🙏 ☀️\n🙏 ஓம் சூர்யாய நமஹ 🙏\nஇன்று தெளிவான ஒளியும், ஆரோக்கியமும், நிலையான அருளும் உங்கள் வாழ்வை ஒளிரச் செய்யட்டும்.",
        "hi": "रविवार: ☀️ 🙏 भगवान सूर्य नारायण आशीर्वाद 🙏 ☀️\n🙏 ॐ सूर्याय नमः 🙏\nआज तेजस्वी स्पष्टता, स्वास्थ्य और स्थिर कृपा आपके मार्ग को आलोकित करे।",
        "te": "ఆదివారం: ☀️ 🙏 సూర్య నారాయణ స్వామి అనుగ్రహం 🙏 ☀️\n🙏 ఓం సూర్యాయ నమః 🙏\nనేడు ప్రకాశవంతమైన స్పష్టత, ఆరోగ్యం మరియు స్థిరమైన కృప మీ మార్గాన్ని ప్రకాశింపజేయాలి.",
        "kn": "ಭಾನುವಾರ: ☀️ 🙏 ಸೂರ್ಯ ನಾರಾಯಣ ಸ್ವಾಮಿ ಆಶೀರ್ವಾದ 🙏 ☀️\n🙏 ಓಂ ಸೂರ್ಯಾಯ ನಮಃ 🙏\nಇಂದು ತೇಜಸ್ವಿ ಸ್ಪಷ್ಟತೆ, ಆರೋಗ್ಯ ಮತ್ತು ಸ್ಥಿರವಾದ ಕೃಪೆಯು ನಿಮ್ಮ ದಾರಿಯನ್ನು ಬೆಳಗಿಸಲಿ.",
        "ml": "ഞായർ: ☀️ 🙏 സൂര്യ നാരായണ അനുഗ്രഹം 🙏 ☀️\n🙏 ഓം സൂര്യായ നമഃ 🙏\nഇന്ന് തെളിഞ്ഞ കാഴ്ചപ്പാടും ആരോഗ്യവും സ്ഥിരമായ അനുഗ്രഹവും നിങ്ങളുടെ വഴി പ്രകാശിപ്പിക്കട്ടെ.",
    },
    "mon": {
        "en": "Monday: 🔱 Lord Shiva Blessing 🔱\n🙏 Om Namah Shivaya 🙏\nMay inner stillness, strength, and auspicious grace guide every step today.",
        "ta": "திங்கள்: 🔱 சிவபெருமான் அருள் 🔱\n🙏 ஓம் நம சிவாய 🙏\nஇன்று அக அமைதியும், மனவலிமையும், மங்களகரமான அருளும் ஒவ்வொரு அடியையும் வழிநடத்தட்டும்.",
        "hi": "सोमवार: 🔱 भगवान शिव आशीर्वाद 🔱\n🙏 ॐ नमः शिवाय 🙏\nआज आंतरिक शांति, शक्ति और शुभ कृपा आपके हर कदम का मार्गदर्शन करे।",
        "te": "సోమవారం: 🔱 శివ భగవానుని అనుగ్రహం 🔱\n🙏 ఓం నమః శివాయ 🙏\nనేడు అంతర్గత ప్రశాంతత, బలం మరియు శుభ కృప ప్రతి అడుగునూ నడిపించాలి.",
        "kn": "ಸೋಮವಾರ: 🔱 ಶಿವ ದೇವರ ಆಶೀರ್ವಾದ 🔱\n🙏 ಓಂ ನಮಃ ಶಿವಾಯ 🙏\nಇಂದು ಆಂತರಿಕ ಶಾಂತಿ, ಶಕ್ತಿ ಮತ್ತು ಶುಭ ಕೃಪೆಯು ಪ್ರತಿ ಹೆಜ್ಜೆಯನ್ನೂ ಮಾರ್ಗದರ್ಶಿಸಲಿ.",
        "ml": "തിങ്കൾ: 🔱 ശിവഭഗവാന്റെ അനുഗ്രഹം 🔱\n🙏 ഓം നമഃ ശിവായ 🙏\nഇന്ന് ആന്തരിക ശാന്തിയും കരുത്തും മംഗളകരമായ അനുഗ്രഹവും ഓരോ ചുവടും നയിക്കട്ടെ.",
    },
    "tue": {
        "en": "Tuesday: 🦚 Lord Murugan Blessing 🦚 🐒 Hanuman Blessing 🐒\n🙏 Om Saravanabhava 🙏 || 🙏 Om Hanumate Namaha 🙏\nMay courage, wisdom, and fearless determination bring victory in right action today.",
        "ta": "செவ்வாய்: 🦚 முருகப்பெருமான் அருள் 🦚 🐒 ஆஞ்சநேயர் அருள் 🐒\n🙏 ஓம் சரவணபவ 🙏 || 🙏 ஓம் ஹனுமதே நமஹ 🙏\nஇன்று தைரியமும், ஞானமும், அஞ்சா நெஞ்சமும் நற்செயல்களில் வெற்றியைத் தரட்டும்.",
        "hi": "मंगलवार: 🦚 भगवान मुरुगन आशीर्वाद 🦚 🐒 हनुमान जी आशीर्वाद 🐒\n🙏 ॐ सरवणभव 🙏 || 🙏 ॐ हनुमते नमः 🙏\nआज साहस, विवेक और निर्भीक संकल्प सत्कर्मों में सफलता प्रदान करे।",
        "te": "మంగళవారం: 🦚 సుబ్రహ్మణ్య స్వామి అనుగ్రహం 🦚 🐒 హనుమాన్ అనుగ్రహం 🐒\n🙏 ఓం శరవణభవ 🙏 || 🙏 ఓం హనుమతే నమః 🙏\nనేడు ధైర్యం, జ్ఞానం మరియు నిర్భయ సంకల్పం సత్కార్యాలలో విజయాన్ని అందించాలి.",
        "kn": "ಮಂಗಳವಾರ: 🦚 ಸುಬ್ರಹ್ಮಣ್ಯ ಸ್ವಾಮಿ ಆಶೀರ್ವಾದ 🦚 🐒 ಹನುಮಾನ್ ಆಶೀರ್ವಾದ 🐒\n🙏 ಓಂ ಶರವಣಭವ 🙏 || 🙏 ಓಂ ಹನುಮತೇ ನಮಃ 🙏\nಇಂದು ಧೈರ್ಯ, ವಿವೇಕ ಮತ್ತು ನಿರ್ಭೀತ ಸಂಕಲ್ಪವು ಸತ್ಕಾರ್ಯಗಳಲ್ಲಿ ಜಯವನ್ನು ತರಲಿ.",
        "ml": "ചൊവ്വ: 🦚 മുരുകഭഗവാന്റെ അനുഗ്രഹം 🦚 🐒 ഹനുമാൻ അനുഗ്രഹം 🐒\n🙏 ഓം ശരവണഭവ 🙏 || 🙏 ഓം ഹനുമതേ നമഃ 🙏\nഇന്ന് ധൈര്യവും വിവേകവും നിർഭയത്വവും സത്കർമ്മങ്ങളിൽ വിജയം നൽകട്ടെ.",
    },
    "wed": {
        "en": "Wednesday: 🥟 Lord Vinayagar Blessing 🥟 🪈 Krishna Blessing 🪈\n🙏 Om Gam Ganapataye Namaha 🙏 || 🙏 Om Namo Bhagavate Vasudevaya 🙏\nMay obstacles dissolve smoothly and joyful clarity bless your work today.",
        "ta": "புதன்: 🥟 விநாயகப் பெருமான் அருள் 🥟 🪈 கண்ணன் அருள் 🪈\n🙏 ஓம் கம் கணபதயே நமஹ 🙏 || 🙏 ஓம் நமோ பகவதே வாசுதேவாய 🙏\nஇன்று தடைகள் நீங்கி, மகிழ்ச்சியும் தெளிவும் உங்கள் செயல்களில் நிறைந்திருக்கட்டும்.",
        "hi": "बुधवार: 🥟 भगवान गणेश आशीर्वाद 🥟 🪈 श्रीकृष्ण आशीर्वाद 🪈\n🙏 ॐ गं गणपतये नमः 🙏 || 🙏 ॐ नमो भगवते वासुदेवाय 🙏\nआज विघ्न शांत हों और आनंदपूर्ण स्पष्टता आपके कार्यों को आशीर्वाद दे।",
        "te": "బుధవారం: 🥟 వినాయక స్వామి అనుగ్రహం 🥟 🪈 శ్రీకృష్ణ అనుగ్రహం 🪈\n🙏 ఓం గం గణపతయే నమః 🙏 || 🙏 ఓం నమో భగవతే వాసుదేవాయ 🙏\nనేడు ఆటంకాలు తొలగి ఆనందకరమైన స్పష్టత మీ పనులను ఆశీర్వదించాలి.",
        "kn": "ಬುಧವಾರ: 🥟 ಗಣಪತಿ ಸ್ವಾಮಿ ಆಶೀರ್ವಾದ 🥟 🪈 ಶ್ರೀಕೃಷ್ಣ ಆಶೀರ್ವಾದ 🪈\n🙏 ಓಂ ಗಂ ಗಣಪತಯೇ ನಮಃ 🙏 || 🙏 ಓಂ ನಮೋ ಭಗವತೇ ವಾಸುದೇವಾಯ 🙏\nಇಂದು ವಿಘ್ನಗಳು ನಿವಾರಣೆಯಾಗಿ ಆನಂದದಾಯಕ ಸ್ಪಷ್ಟತೆಯು ನಿಮ್ಮ ಕಾರ್ಯಗಳನ್ನು ಆಶೀರ್ವದಿಸಲಿ.",
        "ml": "ബുധൻ: 🥟 ഗണപതി ഭഗവാന്റെ അനുഗ്രഹം 🥟 🪈 ശ്രീകൃഷ്ണ അനുഗ്രഹം 🪈\n🙏 ഓം ഗം ഗണപതയേ നമഃ 🙏 || 🙏 ഓം നമോ ഭഗവതേ വാസുദേവായ 🙏\nഇന്ന് തടസ്സങ്ങൾ നീങ്ങി സന്തോഷവും വ്യക്തതയും നിങ്ങളുടെ കർമ്മങ്ങളെ അനുഗ്രഹിക്കട്ടെ.",
    },
    "thu": {
        "en": "Thursday: 🪷 Lord Vishnu Blessing 🪷 🕉️ Sri Dakshinamurthy Blessing 🕉️\n🙏 Om Namo Narayanaya 🙏 || 🙏 Om Dakshinamurtaye Namaha 🙏\nMay higher wisdom, dharma, and serene guidance uplift your day today.",
        "ta": "வியாழன்: 🪷 மகாவிஷ்ணு அருள் 🪷 🕉️ ஸ்ரீ தட்சிணாமூர்த்தி அருள் 🕉️\n🙏 ஓம் நமோ நாராயணாய 🙏 || 🙏 ஓம் தட்சிணாமூர்த்தயே நமஹ 🙏\nஇன்று மேலான ஞானமும், தர்மமும், அமைதியான வழிகாட்டுதலும் உங்கள் நாளை உயர்த்தட்டும்.",
        "hi": "गुरुवार: 🪷 भगवान विष्णु आशीर्वाद 🪷 🕉️ श्री दक्षिणामूर्ति आशीर्वाद 🕉️\n🙏 ॐ नमो नारायणाय 🙏 || 🙏 ॐ दक्षिणमूर्तये नमः 🙏\nआज उच्च विवेक, धर्म और शांत मार्गदर्शन आपके दिन को उन्नत करे।",
        "te": "గురువారం: 🪷 మహావిష్ణువు అనుగ్రహం 🪷 🕉️ శ్రీ దక్షిణామూర్తి అనుగ్రహం 🕉️\n🙏 ఓం నమో నారాయణాయ 🙏 || 🙏 ఓం దక్షిణామూర్తయే నమః 🙏\nనేడు ఉన్నత జ్ఞానం, ధర్మం మరియు ప్రశాంత మార్గదర్శనం మీ రోజును ఉన్నతీకరించాలి.",
        "kn": "ಗುರುವಾರ: 🪷 ಮಹಾವಿಷ್ಣು ಆಶೀರ್ವಾದ 🪷 🕉️ ಶ್ರೀ ದಕ್ಷಿಣಾಮೂರ್ತಿ ಆಶೀರ್ವಾದ 🕉️\n🙏 ಓಂ ನಮೋ ನಾರಾಯಣಾಯ 🙏 || 🙏 ಓಂ ದಕ್ಷಿಣಾಮೂರ್ತಯೇ ನಮಃ 🙏\nಇಂದು ಉನ್ನತ ಜ್ఞಾನ, ಧರ್ಮ ಮತ್ತು ಶಾಂತ ಮಾರ್ಗದರ್ಶನವು ನಿಮ್ಮ ದಿನವನ್ನು ಉನ್ನತಗೊಳಿಸಲಿ.",
        "ml": "വ്യാഴം: 🪷 മഹാവിഷ്ണു അനുഗ്രഹം 🪷 🕉️ ശ്രീ ദക്ഷിണാമൂർത്തി അനുഗ്രഹം 🕉️\n🙏 ഓം നമോ നാരായണായ 🙏 || 🙏 ഓം ദക്ഷിണാമൂർത്തയേ നമഃ 🙏\nഇന്ന് ഉന്നത ജ്ഞാനവും ധർമ്മവും ശാന്തമായ മാർഗ്ഗനിർദ്ദേശവും നിങ്ങളുടെ ദിവസം ഉയർത്തട്ടെ.",
    },
    "fri": {
        "en": "Friday: 🪷 Goddess Mahalakshmi Blessing 🪷 🔱 Parashakti Blessing 🔱\n🙏 Om Dum Durgayei Namaha 🙏 || 🙏 Om Shreem Mahalakshmyai Namaha 🙏\nMay harmony, abundance, and protective grace flourish in your home today.",
        "ta": "வெள்ளி: 🪷 மகாலட்சுமி தாயார் அருள் 🪷 🔱 பராசக்தி அருள் 🔱\n🙏 ஓம் தும் துர்காயை நமஹ 🙏 || 🙏 ஓம் ஸ்ரீம் மகாலட்சுமியை நமஹ 🙏\nஇன்று இணக்கமும், வளமும், காக்கும் அருளும் உங்கள் இல்லத்தில் செழிக்கட்டும்.",
        "hi": "शुक्रवार: 🪷 माँ महालक्ष्मी आशीर्वाद 🪷 🔱 पराशक्ति आशीर्वाद 🔱\n🙏 ॐ दुं दुर्गायै नमः 🙏 || 🙏 ॐ श्रीं महालक्ष्म्यै नमः 🙏\nआज सामंजस्य, समृद्धि और रक्षक कृपा आपके जीवन में फलित हो।",
        "te": "శుక్రవారం: 🪷 మహాలక్ష్మి దేవి అనుగ్రహం 🪷 🔱 పరాశక్తి అనుగ్రహం 🔱\n🙏 ఓం దుం దుర్గాయై నమః 🙏 || 🙏 ఓం శ్రీం మహాలక్ష్మ్యై నమః 🙏\nనేడు సామరస్యం, శ్రేయస్సు మరియు రక్షణ కృప మీ ఇంట వెల్లివిరియాలి.",
        "kn": "ಶುಕ್ರವಾರ: 🪷 ಮಹಾಲಕ್ಷ್ಮಿ ದೇವಿ ಆಶೀರ್ವಾದ 🪷 🔱 ಪರಾಶಕ್ತಿ ಆಶೀರ್ವಾದ 🔱\n🙏 ಓಂ ದುಂ ದುರ್ಗಾಯೈ ನಮಃ 🙏 || 🙏 ಓಂ ಶ್ರೀಂ ಮಹಾಲಕ್ಷ್ಮ್ಯೈ ನಮಃ 🙏\nಇಂದು ಸಾಮರಸ್ಯ, ಸಮೃದ್ಧಿ ಮತ್ತು ರಕ್ಷಣಾ ಕೃಪೆಯು ನಿಮ್ಮ ಮನೆಯಲ್ಲಿ ಬೆಳಗಲಿ.",
        "ml": "വെള്ളി: 🪷 മഹാലക്ഷ്മി ദേവിയുടെ അനുഗ്രഹം 🪷 🔱 പരാശക്തി അനുഗ്രഹം 🔱\n🙏 ഓം ദുഃ ദുർഗ്ഗായൈ നമഃ 🙏 || 🙏 ഓം ശ്രീം മഹാലക്ഷ്മ്യൈ നമഃ 🙏\nഇന്ന് ഐശ്വര്യവും സമൃദ്ധിയും സംരക്ഷണവും നിങ്ങളുടെ ഭവനത്തിൽ നിറയട്ടെ.",
    },
    "sat": {
        "en": "Saturday: 🪷 Lord Venkateswara Blessing 🪷\n🙏 Om Namo Venkatesaya 🙏\nMay enduring peace, discipline, and compassionate grace steady your heart today.",
        "ta": "சனி: 🪷 வெங்கடாஜலபதி பெருமாள் அருள் 🪷\n🙏 ஓம் நமோ வெங்கடேசாய 🙏\nஇன்று நிலையான அமைதியும், ஒழுக்கமும், கருணை அருளும் உங்கள் மனதை உறுதிப்படுத்தட்டும்.",
        "hi": "शनिवार: 🪷 भगवान वेंकटेश्वर आशीर्वाद 🪷\n🙏 ॐ नमो वेंकटेशाय 🙏\nआज स्थायी शांति, अनुशासन और करुणामय कृपा आपके मन को स्थिर करे।",
        "te": "శనివారం: 🪷 శ్రీ వేంకటేశ్వర స్వామి అనుగ్రహం 🪷\n🙏 ఓం నమో వేంకటేశాయ 🙏\nనేడు శాశ్వత ప్రశాంతత, క్రమశిక్షణ మరియు కరుణామయ కృప మీ మనసును స్థిరపరచాలి.",
        "kn": "ಶನಿವಾರ: 🪷 ಶ್ರೀ ವೆಂಕಟೇಶ್ವರ ಸ್ವಾಮಿ ಆಶೀರ್ವಾದ 🪷\n🙏 ಓಂ ನಮೋ ವೆಂಕಟೇಶಾಯ 🙏\nಇಂದು ಶಾಶ್ವತ ಶಾಂತಿ, ಶಿಸ್ತು ಮತ್ತು ಕರುಣಾಮಯ ಕೃಪೆಯು ನಿಮ್ಮ ಮನಸ್ಸನ್ನು ಸ್ಥಿರಗೊಳಿಸಲಿ.",
        "ml": "ശനി: 🪷 വെങ്കിടേശ്വര ഭഗവാന്റെ അനുഗ്രഹം 🪷\n🙏 ഓം നമോ വെങ്കടേശായ 🙏\nഇന്ന് ശാന്തതയും അച്ചടക്കവും കരുണയും നിങ്ങളുടെ മനസ്സിനെ ഉറപ്പിക്കട്ടെ.",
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
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["en"],
        "wow": "✨ <b>WoW [Words of Wisdom]:</b> Stay steady and focused today.",
        "ausp": "⏰ <b>Auspicious Timing [Plan Your Decisions]:</b> Morning 06:00–07:30 AM",
        "gold": "🟡 <b>Gold Rate ⚪️ Silver Rate [As of {date}]:</b> Updating shortly",
        "weather": "🌦 <b>Weather [Plan Your Day]:</b> Pleasant morning breeze",
        "quote": '🌟 <b>Quote:</b>\n"You have a right to perform your prescribed duty, but never to its fruits." — <i>Bhagavad Gita (2.47)</i>',
    },
    "ta": {
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["ta"],
        "wow": "✨ <b>WoW [ஞான மொழிகள்]:</b> இன்று அமைதியுடனும் தெளிவான கவனத்துடனும் செயல்படுங்கள்.",
        "ausp": "⏰ <b>நல்ல நேரம் [உங்கள் முடிவுகளைத் திட்டமிடுங்கள்]:</b> காலை 06:00–07:30 AM",
        "gold": "🟡 <b>தங்கம் விலை ⚪️ வெள்ளி விலை [{date} நிலவரப்படி]:</b> விரைவில் புதுப்பிக்கப்படும்",
        "weather": "🌦 <b>வானிலை [உங்கள் நாளைத் திட்டமிடுங்கள்]:</b> இனிமையான காலை தென்றல்",
        "quote": '🌟 <b>பொன்மொழி:</b>\n"கடமையைச் செய்வதற்கே உனக்கு அதிகாரம் உண்டு; அதன் பலன்களில் ஒருபோதும் இல்லை." — <i>பகவத் கீதை (2.47)</i>',
    },
    "hi": {
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["hi"],
        "wow": "✨ <b>WoW [ज्ञान की बातें]:</b> आज शांत मन और एकाग्रता के साथ आगे बढ़ें।",
        "ausp": "⏰ <b>शुभ समय [अपने निर्णयों की योजना बनाएं]:</b> प्रातः 06:00–07:30 AM",
        "gold": "🟡 <b>सोना भाव ⚪️ चांदी भाव [{date} तक]:</b> शीघ्र अपडेट हो रहा है",
        "weather": "🌦 <b>मौसम [दिन की योजना]:</b> सुहावनी सुबह की हवा",
        "quote": '🌟 <b>अनमोल वचन:</b>\n"कर्म करने में ही तुम्हारा अधिकार है, उसके फलों में कभी नहीं।" — <i>भगवद्गीता (2.47)</i>',
    },
    "te": {
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["te"],
        "wow": "✨ <b>WoW [జ్ఞాన వాక్కులు]:</b> నేడు ప్రశాంతంగా మరియు స్పష్టమైన దృష్టితో ముందుకు సాగండి.",
        "ausp": "⏰ <b>శుభ సమయం [మీ నిర్ణయాలను ప్రణాళిక చేయండి]:</b> ఉదయం 06:00–07:30 AM",
        "gold": "🟡 <b>బంగారం ధర ⚪️ వెండి ధర [{date} నాటికి]:</b> త్వరలో నవీకరించబడుతుంది",
        "weather": "🌦 <b>వాతావరణం [రోజు ప్రణాళిక]:</b> ఆహ్లాదకరమైన ఉదయపు గాలి",
        "quote": '🌟 <b>సూక్తి:</b>\n"నీ విధిని నిర్వర్తించే హక్కు మాత్రమే నీకు ఉంది, ఫలితాలపై ఎన్నడూ లేదు." — <i>భగవద్గీత (2.47)</i>',
    },
    "kn": {
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["kn"],
        "wow": "✨ <b>WoW [ಜ್ಞಾನದ ಮಾತುಗಳು]:</b> ಇಂದು ಶಾಂತವಾಗಿ ಮತ್ತು ಸ್ಪಷ್ಟ ಗಮನದಿಂದ ಮುನ್ನಡೆಯಿರಿ.",
        "ausp": "⏰ <b>ಶುಭ ಸಮಯ [ನಿಮ್ಮ ನಿರ್ಧಾರಗಳನ್ನು ಯೋಜಿಸಿ]:</b> ಬೆಳಿಗ್ಗೆ 06:00–07:30 AM",
        "gold": "🟡 <b>ಚಿನ್ನ ದರ ⚪️ ಬೆಳ್ಳಿ ದರ [{date} ರಂತೆ]:</b> ಶೀಘ್ರದಲ್ಲೇ ನವೀಕರಿಸಲಾಗುವುದು",
        "weather": "🌦 <b>ಹವಾಮಾನ [ದಿನದ ಯೋಜನೆ]:</b> ಆಹ್ಲಾದಕರ ಮುಂಜಾನೆಯ ಗಾಳಿ",
        "quote": '🌟 <b>ನುಡಿಮುತ್ತು:</b>\n"ನಿನ್ನ ಕರ್ತವ್ಯವನ್ನು ಮಾಡಲು ಮಾತ್ರ ನಿನಗೆ ಹಕ್ಕಿದೆ, ಅದರ ಫಲಗಳ ಮೇಲೆ ಎಂದಿಗೂ ಇಲ್ಲ." — <i>ಭಗವದ್ಗೀತೆ (2.47)</i>',
    },
    "ml": {
        "deity": SEVEN_DAY_DEITY_BLESSINGS["mon"]["ml"],
        "wow": "✨ <b>WoW [ജ്ഞാനവാക്കുകൾ]:</b> ഇന്ന് ശാന്തമായും വ്യക്തമായ ശ്രദ്ധയോടെയും മുന്നോട്ട് പോകുക.",
        "ausp": "⏰ <b>ശുഭ സമയം [തീരുമാനങ്ങൾ ആസൂത്രണം ചെയ്യുക]:</b> രാവിലെ 06:00–07:30 AM",
        "gold": "🟡 <b>സ്വർണ്ണ നിരക്ക് ⚪️ വെള്ളി നിരക്ക് [{date} പ്രകാരം]:</b> ഉടൻ അപ്‌ഡേറ്റ് ചെയ്യുന്നതാണ്",
        "weather": "🌦 <b>കാലാവസ്ഥ [ദിവസ ആസൂത്രണം]:</b> പ്രസന്നമായ പ്രഭാത കാറ്റ്",
        "quote": '🌟 <b>സന്ദേശം:</b>\n"കർമ്മം ചെയ്യാൻ മാത്രമേ നിനക്ക് അധികാരമുള്ളൂ, അതിന്റെ ഫലങ്ങളിലൊരിക്കലുമില്ല." — <i>ഭഗവദ്ഗീത (2.47)</i>',
    },
}

# All 12 Rasis x 6 Languages with clean localized names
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
        "help_received": "🙏 <b>Thank you!</b> Your message has been received and logged.\n\nTicket ID: <code>{ticket_id}</code>",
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
        "help_received": "🙏 <b>நன்றி!</b> உங்கள் செய்தி பெறப்பட்டு பதிவு செய்யப்பட்டுள்ளது.\n\nTicket ID: <code>{ticket_id}</code>",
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
        "help_received": "🙏 <b>धन्यवाद!</b> आपका संदेश प्राप्त हो गया है और दर्ज कर लिया गया है।\n\nTicket ID: <code>{ticket_id}</code>",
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
        "help_received": "🙏 <b>ధన్యవాదాలు!</b> మీ సందేశం అందింది మరియు నమోదు చేయబడింది.\n\nTicket ID: <code>{ticket_id}</code>",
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
        "help_received": "🙏 <b>ಧನ್ಯವಾದಗಳು!</b> ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಸ್ವೀಕರಿಸಲಾಗಿದೆ ಮತ್ತು ದಾಖಲಿಸಲಾಗಿದೆ.\n\nTicket ID: <code>{ticket_id}</code>",
        "dpdpa_title": "🔒 <b>ಗೌಪ್ಯತೆ ಮತ್ತು ಡೇಟಾ (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>ಅರ್ಹತೆ:</b> <b>18 ವರ್ಷ ಮತ್ತು ಅದಕ್ಕಿಂತ ಹೆಚ್ಚಿನ ವಯಸ್ಸಿನವರಿಗೆ (18+)</b> ಮಾತ್ರ.\n"
            "• <b>ಉಳಿಸಲಾದ ಮಾಹಿತಿ:</b> ಹೆಸರು, ಭಾಷೆ, ಜನ್ಮ ದಿನಾಂಕ (18+ ದೃಢೀಕೃತ), ಪ್ರದೇಶ/ನಗರ, ರಾಶಿ, ಚಿನ್ನ/ಹವಾಮಾನ ಆದ್ಯತೆಗಳು ಮತ್ತು ನಿಮ್ಮ ಬೆಂಬಲ ಸಂದೇಶಗಳು.\n"
            "• <b>ಉದ್ದೇಶ:</b> ಬೆಳಿಗ್ಗೆ 04:30 AM IST AURA ಕಾರ್ಡ್ ವೈಯಕ್ತೀಕರಣ ಮತ್ತು ಬೆಂಬಲಕ್ಕಾಗಿ.\n"
            "• <b>ನಿಮ್ಮ ಹಕ್ಕುಗಳು:</b> ಪ್ರೊಫೈಲ್‌ನಲ್ಲಿ ಬದಲಿಸಿ ಅಥವಾ <b>ನನ್ನ ಡೇಟಾ ಅಳಿಸಿ</b> / /delete_data ಮೂಲಕ ಶಾಶ್ವತವಾಗಿ ಅಳಿಸಿ."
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
        "btn_edit_lang": "🌐 ഭാಷ മാറ്റുക",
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
        "help_received": "🙏 <b>നന്ദി!</b> നിങ്ങളുടെ സന്ദേശം ലഭിക്കുകയും രേഖപ്പെടുത്തുകയും ചെയ്തിട്ടുണ്ട്.\n\nTicket ID: <code>{ticket_id}</code>",
        "dpdpa_title": "🔒 <b>സ്വകാര്യത &amp; ഡാറ്റ (DPDPA 2023)</b>",
        "dpdpa_body": (
            "• <b>യോഗ്യത:</b> <b>18 വയസ്സും അതിൽ കൂടുതലുമുള്ളവർക്ക് (18+)</b> മാത്രം.\n"
            "• <b>സൂക്ഷിക്കുന്ന വിവരങ്ങൾ:</b> പേര്, ഭാഷ, ജനനത്തീയതി (18+ സ്ഥിരീകരിച്ചത്), പ്രദേശം/നഗരം, രാശി, സ്വർണ്ണം/കാലാവസ്ഥ മുൻഗണനകൾ, നിങ്ങളുടെ സഹായ സന്ദേശങ്ങൾ.\n"
            "• <b>ഉദ്ദേശ്യം:</b> രാവിലെ 04:30 AM IST AURA കാർഡ് വ്യക്തിഗതമാക്കുന്നതിനും സഹായത്തിനും.\n"
            "• <b>നിങ്ങളുടെ അവകാശങ്ങൾ:</b> പ്രൊഫൈലിൽ മാറ്റാം അല്ലെങ്കിൽ <b>എന്റെ ഡാറ്റ നീക്കം ചെയ്യുക</b> / /delete_data വഴി പൂർണ്ണമായി നീക്കം ചെയ്യാം."
        ),
        "confirm_delete_body": "⚠️ <b>ഡാറ്റ നീക്കം സ്ഥിരീകരണം (DPDPA 2023):</b>\nനിങ്ങളുടെ പ്രൊഫೈൽ, മുൻഗണനകൾ, രേഖകൾ എന്നിവ ശാശ്വതമായി നീക്കം ചെയ്യപ്പെടും.",
        "erased_msg": "🗑️ DPDPA 2023 പ്രകാരം നിങ്ങളുടെ ഡാറ്റ പൂർണ്ണമായി നീക്കം ചെയ്തു. വീണ്ടും തുടങ്ങാൻ /start അമർത്തുക.",
        "saved_msg": "✅ അപ്ഡേറ്റ് ചെയ്തു: <b>{val}</b>",
    },
}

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
    return f"{symbols} {name_label}:".strip() if symbols else f"{name_label}:"


def normalize_city_key(raw_city: Optional[str]) -> str:
    city_part = raw_city.split(",")[-1].strip().lower() if raw_city else "chennai"
    cleaned = re.sub(r"[^a-z0-9]+", "_", city_part).strip("_")
    return cleaned or "chennai"


def resolve_bullion_key(raw_locality: Optional[str]) -> str:
    if raw_locality:
        for part in reversed([p.strip().lower() for p in raw_locality.split(",") if p.strip()]):
            norm = re.sub(r"[^a-z0-9]+", "_", part).strip("_")
            if norm in CITY_TO_BULLION_KEY:
                return CITY_TO_BULLION_KEY[norm]
        full_norm = re.sub(r"[^a-z0-9]+", "_", raw_locality.strip().lower()).strip("_")
        if full_norm in CITY_TO_BULLION_KEY:
            return CITY_TO_BULLION_KEY[full_norm]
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


def parse_payload_dict(raw_payload) -> dict:
    if isinstance(raw_payload, dict):
        return raw_payload
    if isinstance(raw_payload, str):
        try:
            import json
            parsed = json.loads(raw_payload)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}
