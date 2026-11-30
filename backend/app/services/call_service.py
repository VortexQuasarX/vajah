"""
The guided voice call: after consent, learn who the family lost, one question at a time, before any health question.

The server owns the conversation order (case.call_step), so the browser only has to play, listen and send:

    consent -> relation -> name -> age -> sex (only if still unknown) -> present -> confirm
            -> questions -> summary -> doctor -> done

Nothing about the person who died is asked or stored until the family has said yes to consent.
Details are never guessed: an unclear answer is asked again.
"""
import asyncio
import json
import logging
import re
from typing import Optional, Tuple

from app.config import settings
from app.models import Case
from app.services.consent_service import classify_consent
from app.services.gemini_client import make_client

logger = logging.getLogger(__name__)

INTAKE_STEPS = ("relation", "name", "age", "sex", "present", "confirm")
UNKNOWN_SEX = "unknown"
MIN_AGE, MAX_AGE = 12, 120

TEXT = {
    "en-IN": {
        "relation": "Who have you lost? For example, you can say: my father, or my wife.",
        "relation_again": "I'm sorry, I didn't catch that. How were they related to you? Your father, mother, husband, wife, or someone else?",
        "name": "What was their name? You can say skip if you prefer.",
        "age": "How old were they?",
        "age_again": "I want to get this right. Please tell me their age in years, as a number.",
        "sex": "Were they a man or a woman?",
        "sex_again": "Sorry, was it a man, or a woman? You can also say other.",
        "present": "Were you with them around the time they passed away?",
        "present_again": "Please say yes if you were with them, or no if you were not.",
        "confirm_again": "Please say yes if those details are right, or no to go through them again.",
        "restart": "No problem, let us go through it again. ",
        "too_young": "I am very sorry. These questions are only meant for someone aged twelve or older, so I will stop here. Please speak to a health worker. Thank you.",
        "start_questions": "Thank you. Now I will ask about their health. If you do not know something, just say, I don't know. ",
        "summary_ask": " Is this right? Say yes, or tell me what to change.",
        "summary_again": "Please say yes if it is right, or tell me what I should change.",
        "doctor": "Thank you, I have saved it. A doctor needs to look at this. Shall I send it to a suitable doctor now? Say yes or no.",
        "doctor_again": "Shall I send this to a doctor now? Please say yes or no.",
        "doctor_sent": "I have sent it to {name}. They will review it. Thank you for your time. I am very sorry for your loss.",
        "doctor_none": "No doctor is available right now. You can choose one later from the summary screen. I am very sorry for your loss.",
        "doctor_later": "That is fine. You can choose a doctor later from the summary screen. I am very sorry for your loss.",
        "done": "Our call is complete. Thank you.",
    },
    "tanglish": {
        "relation": "Neenga yaarai izhandheenga? Udharanama, en appa, illa en manaivi nu sollalam.",
        "relation_again": "Mannikkavum, puriyala. Avanga ungalukku enna uravu? Appa, amma, kanavar, manaivi, illa vera yaaravadha?",
        "name": "Avanga peyar enna? Venam na, skip nu sollalam.",
        "age": "Avangalukku enna vayasu?",
        "age_again": "Sariya theriyanum. Avanga vayasai oru number-a sollunga.",
        "sex": "Avanga aan-a, pen-a?",
        "sex_again": "Mannikkavum, aan-a, pen-a? Illa na other nu sollunga.",
        "present": "Avanga iranadha samayathula neenga kooda irundheengala?",
        "present_again": "Kooda irundheenga na aam, illa na illa nu sollunga.",
        "confirm_again": "Indha vivaram sari na aam nu sollunga, thirumba solla illa nu sollunga.",
        "restart": "Parava illa, innoru thadava paakkalam. ",
        "too_young": "Romba varundhugiren. Indha kelvigal panniranda vayasukku mela irukkiravangalukku mattum. Naan inga niruthukiren. Oru health worker-kitta pesunga.",
        "start_questions": "Nandri. Ippo avanga udambu pathi ketkiren. Theriyadha vishayathukku theriyala nu sollunga. ",
        "summary_ask": " Idhu sariya? Aam nu sollunga, illa enna mathanum nu sollunga.",
        "summary_again": "Sari na aam nu sollunga, illa enna mathanum nu sollunga.",
        "doctor": "Nandri, save panniten. Oru doctor idha paakkanum. Ippave oru doctor-ku anuppattuma? Aam illa illa nu sollunga.",
        "doctor_again": "Ippo doctor-ku anuppattuma? Aam illa illa nu sollunga.",
        "doctor_sent": "{name}-kku anuppiten. Avanga paapanga. Ungal nerathukku nandri. Ungal izhappukku varundhugiren.",
        "doctor_none": "Ippo endha doctor-um illa. Summary screen-la irundhu appuram select pannalam. Ungal izhappukku varundhugiren.",
        "doctor_later": "Sari. Summary screen-la irundhu appuram doctor-a select pannalam. Ungal izhappukku varundhugiren.",
        "done": "Namma call mudinjadhu. Nandri.",
    },
    "ta-IN": {
        "relation": "நீங்கள் யாரை இழந்தீர்கள்? உதாரணமாக, என் அப்பா, அல்லது என் மனைவி என்று சொல்லலாம்.",
        "relation_again": "மன்னிக்கவும், புரியவில்லை. அவர் உங்களுக்கு என்ன உறவு? அப்பா, அம்மா, கணவர், மனைவி, அல்லது வேறு யாராவதா?",
        "name": "அவருடைய பெயர் என்ன? சொல்ல விரும்பவில்லை என்றால், வேண்டாம் என்று சொல்லலாம்.",
        "age": "அவருடைய வயது என்ன?",
        "age_again": "சரியாகத் தெரிந்துகொள்ள விரும்புகிறேன். அவருடைய வயதை எண்ணாகச் சொல்லுங்கள்.",
        "sex": "அவர் ஆணா, பெண்ணா?",
        "sex_again": "மன்னிக்கவும், ஆணா, பெண்ணா? அல்லது மற்றவை என்று சொல்லலாம்.",
        "present": "அவர் இறந்த நேரத்தில் நீங்கள் அவருடன் இருந்தீர்களா?",
        "present_again": "அவருடன் இருந்தீர்கள் என்றால் ஆம், இல்லை என்றால் இல்லை என்று சொல்லுங்கள்.",
        "confirm_again": "இந்த விவரங்கள் சரி என்றால் ஆம், மீண்டும் சொல்ல இல்லை என்று சொல்லுங்கள்.",
        "restart": "பரவாயில்லை, மீண்டும் ஒருமுறை பார்க்கலாம். ",
        "too_young": "மிகவும் வருந்துகிறேன். இந்தக் கேள்விகள் பன்னிரண்டு வயதுக்கு மேற்பட்டவர்களுக்கு மட்டுமே, அதனால் இங்கே நிறுத்துகிறேன். தயவுசெய்து ஒரு சுகாதாரப் பணியாளரிடம் பேசுங்கள்.",
        "start_questions": "நன்றி. இப்போது அவருடைய உடல்நிலை பற்றிக் கேட்கிறேன். தெரியாத விஷயத்துக்கு, தெரியாது என்று சொல்லுங்கள். ",
        "summary_ask": " இது சரியா? ஆம் என்று சொல்லுங்கள், அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
        "summary_again": "சரி என்றால் ஆம் என்று சொல்லுங்கள், அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
        "doctor": "நன்றி, பதிவு செய்துவிட்டேன். ஒரு மருத்துவர் இதைப் பார்க்க வேண்டும். இப்போதே ஒரு மருத்துவருக்கு அனுப்பட்டுமா? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
        "doctor_again": "இப்போது மருத்துவருக்கு அனுப்பட்டுமா? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
        "doctor_sent": "{name} அவர்களுக்கு அனுப்பிவிட்டேன். அவர்கள் பார்ப்பார்கள். உங்கள் நேரத்துக்கு நன்றி. உங்கள் இழப்புக்கு வருந்துகிறேன்.",
        "doctor_none": "இப்போது எந்த மருத்துவரும் இல்லை. பிறகு சுருக்கத் திரையில் தேர்வு செய்யலாம். உங்கள் இழப்புக்கு வருந்துகிறேன்.",
        "doctor_later": "சரி. பிறகு சுருக்கத் திரையில் மருத்துவரைத் தேர்வு செய்யலாம். உங்கள் இழப்புக்கு வருந்துகிறேன்.",
        "done": "நமது அழைப்பு முடிந்தது. நன்றி.",
    },
}


def say(lang: str, key: str) -> str:
    return TEXT.get(lang, TEXT["ta-IN"])[key]


def stage_for(case: Case) -> Optional[str]:
    """What the call screen shows in its progress bar."""
    step = case.call_step
    if step is None:
        return None
    if case.consent_status in {"declined", "withdrawn"} or case.status == "stopped":
        return "ended"
    if case.consent_status == "pending":
        return "consent"
    return "about" if step in INTAKE_STEPS else ("consent" if step == "consent" else step)


# --------------------------------------------------------------------------------------------- parsing answers
def _has(text: str, *words: str) -> bool:
    """Whole-word match for Latin script, substring match for Tamil."""
    return any((re.search(rf"\b{re.escape(w)}\b", text) if w.isascii() else w in text) for w in words)


# (relation of the *speaker* to the person who died, sex of the person who died, words naming that person)
_RELATIONS = [
    ("other", "male", ("grandfather", "grandpa", "thatha", "thaatha", "தாத்தா")),
    ("other", "female", ("grandmother", "grandma", "paati", "patti", "பாட்டி")),
    ("child", "male", ("father", "dad", "daddy", "appa", "அப்பா", "தந்தை")),
    ("child", "female", ("mother", "mom", "mum", "amma", "அம்மா", "தாயார்")),
    ("spouse", "male", ("husband", "kanavar", "purushan", "veetukaarar", "கணவர்", "கணவன்", "புருஷன்")),
    ("spouse", "female", ("wife", "manaivi", "pondatti", "மனைவி", "பொண்டாட்டி")),
    ("sibling", "male", ("brother", "anna", "annan", "thambi", "அண்ணன்", "அண்ணா", "தம்பி")),
    ("sibling", "female", ("sister", "akka", "thangai", "thangachi", "அக்கா", "தங்கை", "தங்கச்சி")),
    ("parent", "male", ("son", "magan", "paiyan", "மகன்", "பையன்")),
    ("parent", "female", ("daughter", "magal", "மகள்")),
    ("other", "male", ("uncle", "mama", "chithappa", "periyappa", "மாமா", "சித்தப்பா", "பெரியப்பா")),
    ("other", "female", ("aunt", "aunty", "athai", "chithi", "periyamma", "அத்தை", "சித்தி", "பெரியம்மா")),
    ("other", None, ("friend", "neighbour", "neighbor", "relative", "cousin", "someone", "other",
                     "parent", "spouse", "child", "uravinar", "nanbar", "உறவினர்", "நண்பர்", "வேறு")),
]


def parse_relation(text: str) -> Optional[Tuple[str, Optional[str]]]:
    """The longest matching word wins, so 'periyamma' (aunt, which contains 'amma') is not read as mother."""
    low = text.lower()
    matches = [(len(w), relation, sex) for relation, sex, words in _RELATIONS for w in words if _has(low, w)]
    if not matches:
        return None
    _, relation, sex = max(matches, key=lambda m: m[0])
    return relation, sex


_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def _english_number(text: str) -> Optional[int]:
    total, seen = 0, False
    for word in re.findall(r"[a-z]+", text.lower().replace("-", " ")):
        if word in _TENS or word in _ONES:
            total += _TENS.get(word, 0) + _ONES.get(word, 0)
            seen = True
        elif word == "hundred":
            total, seen = max(total, 1) * 100, True
        elif seen and word != "and":
            break
    return total if seen else None


def parse_age(text: str) -> Optional[int]:
    """The age in years, or None when it is missing or ambiguous (two different numbers)."""
    if _has(text.lower(), "month", "months", "maasam", "மாதம்", "மாத", "days old"):
        return 0  # an infant: outside what this questionnaire covers
    digits = {int(n) for n in re.findall(r"\d{1,3}", text)}
    if len(digits) == 1:
        return digits.pop()
    if digits:
        return None
    return _english_number(text)


def parse_sex(text: str) -> Optional[str]:
    low = text.lower()
    if _has(low, "woman", "female", "lady", "girl", "pen", "pombala", "பெண்", "பொம்பள"):
        return "female"
    if _has(low, "man", "male", "gents", "boy", "aan", "ambala", "ஆண்", "ஆம்பள"):
        return "male"
    if _has(low, "other", "transgender", "மற்றவை", "திருநங்கை"):
        return "other"
    return None


def parse_yes_no(text: str) -> Optional[bool]:
    low = text.lower()
    if _has(low, "wasn't", "was not", "wasnt", "not there", "not with", "இல்லை", "இல்ல", "illa", "illai"):
        return False
    if _has(low, "i was", "was there", "was with", "irundhen", "irunden", "இருந்தேன்", "இருந்தோம்", "correct", "right"):
        return True
    return {"given": True, "declined": False}.get(classify_consent(text))


_SKIP_NAME = ("skip", "don't know", "dont know", "no name", "not sure", "venam", "vendam", "theriyala",
              "theriyadhu", "வேண்டாம்", "வேணாம்", "தெரியாது", "தெரியல")
_NAME_PREFIX = re.compile(
    r"^(?:(?:his|her|their|the) name (?:is|was)|my \w+(?:'s)? name (?:is|was)|name (?:is|was)|"
    r"(?:he|she) (?:is|was)(?: called)?|it(?:'s| is| was)|avar peyar|avanga peyar|peyar|"
    r"அவருடைய பெயர்|அவர் பெயர்|அவங்க பேரு|பெயர்|பேரு)\s+",
    re.IGNORECASE,
)


def parse_name(text: str) -> Optional[str]:
    """The spoken name, '' if the family chose to skip, None if it does not look like a name."""
    if _has(text.lower(), *_SKIP_NAME):
        return ""
    name = _NAME_PREFIX.sub("", text.strip()).strip(" .,!?।\"'")
    if not name or len(name.split()) > 5 or len(name) > 60 or any(ch.isdigit() for ch in name):
        return None
    return name


def _ai_extract_blocking(instruction: str, text: str) -> Optional[dict]:
    from google.genai import types

    client = make_client(timeout_ms=12000)
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=f"{instruction}\nReply with strict JSON only. Use null if it is not clearly stated; never guess.\n"
        f"The person said: {json.dumps(text, ensure_ascii=False)}",
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
    )
    data = json.loads(response.text)
    return data if isinstance(data, dict) else None


async def _ai_extract(instruction: str, text: str) -> Optional[dict]:
    """Used only when the simple parsers cannot read an answer (e.g. Tamil number words)."""
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("your_"):
        return None
    try:
        return await asyncio.to_thread(_ai_extract_blocking, instruction, text)
    except Exception as exc:
        logger.warning("Gemini detail extraction failed: %s", str(exc)[:200])
        return None


# --------------------------------------------------------------------------------------------- the details
def relation_phrase(case: Case) -> str:
    """How to refer to the person who died when reading the details back, e.g. 'your father'."""
    words = {
        "child": {"male": ("father", "appa", "அப்பா"), "female": ("mother", "amma", "அம்மா")},
        "spouse": {"male": ("husband", "kanavar", "கணவர்"), "female": ("wife", "manaivi", "மனைவி")},
        "sibling": {"male": ("brother", "sagodharan", "சகோதரர்"), "female": ("sister", "sagodhari", "சகோதரி")},
        "parent": {"male": ("son", "magan", "மகன்"), "female": ("daughter", "magal", "மகள்")},
    }
    en, tg, ta = words.get(case.respondent_relation, {}).get(case.sex, ("relative", "uravinar", "உறவினர்"))
    if case.language_code == "en-IN":
        return f"your {en}"
    return f"unga {tg}" if case.language_code == "tanglish" else f"உங்கள் {ta}"


def confirm_text(case: Case) -> str:
    lang = case.language_code
    who, name, age = relation_phrase(case), case.deceased_name, case.age_years
    sex = {"male": ("a man", "aan", "ஆண்"), "female": ("a woman", "pen", "பெண்")}.get(case.sex, ("other", "matravai", "மற்றவை"))
    with_them = case.respondent_present_at_death
    if lang == "en-IN":
        named = f", {name}" if name else ""
        there = "You were with them." if with_them else "You were not with them."
        return f"Let me check. It was {who}{named}, {age} years old, {sex[0]}. {there} Is that right?"
    if lang == "tanglish":
        named = f", {name}" if name else ""
        there = "Neenga kooda irundheenga." if with_them else "Neenga kooda illa."
        return f"Sari paakkalam. {who}{named}, {age} vayasu, {sex[1]}. {there} Idhu sariya?"
    named = f", {name}" if name else ""
    there = "நீங்கள் அவருடன் இருந்தீர்கள்." if with_them else "நீங்கள் அவருடன் இல்லை."
    return f"சரிபார்க்கிறேன். {who}{named}, வயது {age}, {sex[2]}. {there} இது சரியா?"


def prompt_for(case: Case) -> str:
    """The question for the current intake step (used when asking, and when a call is resumed)."""
    return confirm_text(case) if case.call_step == "confirm" else say(case.language_code, case.call_step)


def _advance(case: Case, step: str) -> str:
    case.call_step = step
    return prompt_for(case)


def reset_details(case: Case) -> None:
    case.deceased_name = None
    case.age_years = 0
    case.sex = UNKNOWN_SEX
    case.respondent_relation = "family_member"
    case.respondent_present_at_death = None


async def handle_detail_answer(case: Case, text: str) -> Tuple[str, str]:
    """
    Apply one answer about the person who died.
    Returns (outcome, what Vajah says next). outcome: 'ask' | 'ready' (start health questions) | 'stop'.
    """
    lang, step = case.language_code, case.call_step

    if step == "relation":
        found = parse_relation(text)
        if not found:
            return "ask", say(lang, "relation_again")
        case.respondent_relation, sex = found
        case.sex = sex or UNKNOWN_SEX
        return "ask", _advance(case, "name")

    if step == "name":
        name = parse_name(text)
        if name is None:
            data = await _ai_extract('Extract the name of the person who died as JSON {"name": string|null}. '
                                     "Keep it in the script it was spoken in.", text)
            name = str((data or {}).get("name") or "").strip()[:60]
        case.deceased_name = name or None  # a name is optional: never hold the family up over it
        return "ask", _advance(case, "age")

    if step == "age":
        age = parse_age(text)
        if age is None:
            data = await _ai_extract('Extract the age in whole years of the person who died as JSON {"age": integer|null}.', text)
            value = (data or {}).get("age")
            age = value if isinstance(value, int) and not isinstance(value, bool) else None
        if age is None or age > MAX_AGE:
            return "ask", say(lang, "age_again")
        if age < MIN_AGE:
            return "stop", say(lang, "too_young")
        case.age_years = age
        return "ask", _advance(case, "sex" if case.sex == UNKNOWN_SEX else "present")

    if step == "sex":
        sex = parse_sex(text)
        if not sex:
            return "ask", say(lang, "sex_again")
        case.sex = sex
        return "ask", _advance(case, "present")

    if step == "present":
        present = parse_yes_no(text)
        if present is None:
            return "ask", say(lang, "present_again")
        case.respondent_present_at_death = present
        return "ask", _advance(case, "confirm")

    # confirm
    answer = parse_yes_no(text)
    if answer is True:
        case.call_step = "questions"
        return "ready", say(lang, "start_questions")
    if answer is False:
        reset_details(case)
        return "ask", say(lang, "restart") + _advance(case, "relation")
    return "ask", say(lang, "confirm_again")
