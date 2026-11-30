"""Spoken/typed consent: what the family is told, how their answer is read, and what gets recorded."""
import re
from typing import Literal

from app.config import settings
from app.services import elevenlabs_service

CONSENT_VERSION = "2026-11-v2"

Decision = Literal["given", "declined", "unclear"]

# Kept short on purpose: it is read aloud to a grieving family.
_SCRIPTS = {
    "en-IN": (
        "I am very sorry for your family's loss. I am Vajah. With your permission I will ask a few gentle "
        "questions about your loved one's illness, so a doctor can record the cause and you can find "
        "government support. Your voice and words are processed by {procs}. "
        "You can stop any time and ask us to delete the audio. Do you agree? Please say yes or no."
    ),
    "tanglish": (
        "Ungal kudumbathin izhappukku naan romba varundhugiren. Naan Vajah. Ungal anumathiyoda, doctor-kku "
        "karanatha pathivu seiya, arasu uthavi kidaikka, konjam kelvigal ketkiren. Ungal kural-um vaarthaigalum "
        "{procs} moolam process aagum. Eppo venumnaalum nirutha-lam, audio-vai azhikka-sollalam. "
        "Ungalukku sammadhama? Dayavu seidhu 'aam' illa 'illa' nu sollunga."
    ),
    "ta-IN": (
        "உங்கள் குடும்பத்தின் இழப்புக்கு ஆழ்ந்த இரங்கல். நான் வஜா. உங்கள் அனுமதியுடன், மருத்துவர் காரணத்தைப் "
        "பதிவு செய்யவும் அரசு உதவி கிடைக்கவும் சில கேள்விகள் கேட்கிறேன். உங்கள் குரலும் வார்த்தைகளும் "
        "{procs} மூலம் செயலாக்கப்படும். எப்போது வேண்டுமானாலும் நிறுத்தலாம், ஒலிப்பதிவை "
        "அழிக்கச் சொல்லலாம். சம்மதமா? தயவுசெய்து 'ஆம்' அல்லது 'இல்லை' என்று சொல்லுங்கள்."
    ),
}


_REASK = {
    "en-IN": "I want to be sure you are comfortable. Please say yes if you agree to continue, or no if you do not.",
    "tanglish": "Neenga comfortable-a irukkeengalaa nu theriyanum. Thodara sammadham na 'aam', illa na 'illa' nu sollunga.",
    "ta-IN": "நீங்கள் வசதியாக இருக்கிறீர்களா என்று உறுதிசெய்ய விரும்புகிறேன். தொடர சம்மதம் என்றால் 'ஆம்', இல்லை என்றால் 'இல்லை' என்று சொல்லுங்கள்.",
}

_THANKS = {
    "en-IN": "Thank you. We can pause or stop at any time. ",
    "tanglish": "Romba nandri. Eppo venumnaalum pause illa stop pannalam. ",
    "ta-IN": "மிக்க நன்றி. எப்போது வேண்டுமானாலும் நிறுத்தலாம். ",
}

_DECLINED = {
    "en-IN": "Understood, thank you. We will not record anything further. I am sorry for your loss.",
    "tanglish": "Purinjudhu, nandri. Naanga vera edhuvum pathivu seiya maattom. Ungal izhappukku varundhugiren.",
    "ta-IN": "புரிந்தது, நன்றி. நாங்கள் மேலும் எதையும் பதிவு செய்ய மாட்டோம். உங்கள் இழப்புக்கு வருந்துகிறோம்.",
}

# Uncertainty is neither a yes nor a no: ask again instead of treating it as a refusal.
_UNCERTAIN = [
    r"\bdon'?t know\b", r"\bdo not know\b", r"\bnot sure\b", r"\bno idea\b", r"\bmaybe\b",
    r"\btheriyala\b", r"\btheriyadhu\b", r"\btheriyaadhu\b", r"தெரியாது", r"தெரியல",
]

_NEGATIVE = [
    r"\bstop\b",
    r"\bno\b", r"\bnope\b", r"\bnot\b", r"\bdon'?t\b", r"\bdo not\b", r"\bnever\b", r"\bdecline\b",
    r"\billa\b", r"\billai\b", r"\bvendam\b", r"\bvenam\b", r"\bvendaam\b", r"\bsammadham illa\b",
    r"இல்லை", r"இல்ல", r"வேண்டாம்", r"வேணாம்",
]
_POSITIVE = [
    r"\byes\b", r"\byeah\b", r"\byep\b", r"\bokay\b", r"\bok\b", r"\bsure\b", r"\bagree\b", r"\bi agree\b",
    r"\baam\b", r"\baama\b", r"\bsari\b", r"\bseri\b", r"\bsammadham\b", r"\bsammatham\b",
    r"ஆம்", r"ஆமா", r"சரி", r"சம்மதம்",
]


def _lang(lang: str) -> str:
    return lang if lang in _SCRIPTS else "ta-IN"


def consent_script(lang: str) -> str:
    """The exact wording shown/spoken when asking for consent (ElevenLabs and OpenAI are named only when configured)."""
    lang = _lang(lang)
    names = ["Sarvam AI", "Google"]
    if elevenlabs_service.is_configured():
        names.insert(0, "ElevenLabs")
    if settings.openai_api_key:
        names.append("OpenAI")
    if lang == "en-IN":
        procs = ", ".join(names[:-1]) + " and " + names[-1]
    else:
        procs = ", ".join(names)
    return _SCRIPTS[lang].format(procs=procs)


def consent_reask(lang: str) -> str:
    return _REASK[_lang(lang)]


def consent_thanks(lang: str) -> str:
    return _THANKS[_lang(lang)]


def consent_declined_message(lang: str) -> str:
    return _DECLINED[_lang(lang)]


def classify_consent(reply: str) -> Decision:
    """
    Read a reply to the consent question. Deliberately conservative: any refusal wins, and anything
    that is not clearly a yes (including "I don't know", crying or noise) is 'unclear', never consent.
    """
    text = (reply or "").strip().lower()
    if not text:
        return "unclear"
    if any(re.search(p, text) for p in _UNCERTAIN):
        return "unclear"
    if any(re.search(p, text) for p in _NEGATIVE):
        return "declined"
    if any(re.search(p, text) for p in _POSITIVE):
        return "given"
    return "unclear"
