import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models import Case, WhoAnswer

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "who_va_2022_adult.json"


def load_who_questions(phase1_only: bool = False) -> List[Dict[str, Any]]:
    questions = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if phase1_only:
        return [q for q in questions if q.get("phase1_core")]
    return questions


def get_question_prompt(question: Dict[str, Any], lang: str, is_clarification: bool = False) -> str:
    if lang == "en-IN":
        return question.get("simpler_en" if is_clarification else "prompt_en") or question["label"]
    if lang == "tanglish":
        return question.get("simpler_tanglish" if is_clarification else "prompt_tanglish") or question["label"]
    return question.get("simpler_ta" if is_clarification else "prompt_ta") or question["label"]


def get_question_label(question: Dict[str, Any], lang: str) -> str:
    if lang == "en-IN":
        return question.get("label") or question["who_question_id"]
    if lang == "tanglish":
        return question.get("label_tanglish") or question["label"]
    return question.get("label_ta") or question["label"]


def _should_skip(q: Dict[str, Any], case: Case, answers_by_id: Dict[str, WhoAnswer]) -> bool:
    rule = q.get("skip_if")
    if not rule:
        return False

    if "sex_not" in rule and case.sex != rule["sex_not"]:
        return True
    if "age_gt" in rule and case.age_years > rule["age_gt"]:
        return True

    dep_qid = rule.get("who_question_id")
    if dep_qid:
        dep_ans = answers_by_id.get(dep_qid)
        if dep_ans and dep_ans.status == "answered":
            val_prefix = (dep_ans.normalized_value or "").split(" ")[0]
            if val_prefix in rule.get("in", []):
                return True
    return False


def initialize_case_who_answers(db: Session, case: Case, phase1_only: bool = False) -> List[WhoAnswer]:
    """Ensure WhoAnswer rows exist for all active questions in this case."""
    questions = load_who_questions(phase1_only=phase1_only)
    existing = {w.who_question_id: w for w in db.query(WhoAnswer).filter(WhoAnswer.case_id == case.id).all()}
    created_or_existing: List[WhoAnswer] = []
    for q in questions:
        qid = q["who_question_id"]
        if qid not in existing:
            row = WhoAnswer(
                case_id=case.id,
                who_question_id=qid,
                question_label=q["label"],
                status="pending",
                confidence=0.0,
                followup_count=0,
            )
            db.add(row)
            created_or_existing.append(row)
        else:
            created_or_existing.append(existing[qid])
    db.flush()
    return created_or_existing


def apply_skip_logic(db: Session, case: Case, phase1_only: bool = False) -> None:
    """Mark any pending WHO questions as skipped when skip_if rules are satisfied."""
    questions = load_who_questions(phase1_only=phase1_only)
    answers_by_id = {
        w.who_question_id: w
        for w in db.query(WhoAnswer).filter(WhoAnswer.case_id == case.id).all()
    }
    for q in questions:
        ans = answers_by_id.get(q["who_question_id"])
        if ans and ans.status == "pending" and _should_skip(q, case, answers_by_id):
            ans.status = "skipped"
            ans.normalized_value = "SKIPPED"
    db.flush()


def get_next_pending_question(
    db: Session,
    case: Case,
    phase1_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """Pick the next unanswered WHO question respecting skip logic."""
    apply_skip_logic(db, case, phase1_only=phase1_only)
    questions = load_who_questions(phase1_only=phase1_only)
    answers_by_id = {
        w.who_question_id: w
        for w in db.query(WhoAnswer).filter(WhoAnswer.case_id == case.id).all()
    }
    for q in questions:
        ans = answers_by_id.get(q["who_question_id"])
        if not ans or ans.status == "pending":
            return q
    return None


def get_question_by_id(qid: str, phase1_only: bool = False) -> Optional[Dict[str, Any]]:
    for q in load_who_questions(phase1_only=phase1_only):
        if q["who_question_id"] == qid:
            return q
    return None


def get_prompts_for_lang(lang: str) -> Dict[str, Any]:
    if lang == "en-IN":
        return {
            "condolence": (
                "Hello, I am Vajah. I am very sorry for your family's loss. "
                "You can pause or stop at any time, or say 'I don't know' for any question. "
                "Shall we begin gently with a few simple questions?"
            ),
            "pause": (
                "It is completely okay, there is no rush at all. Please take your time. "
                "We can pause right here and continue whenever you feel ready."
            ),
            "multi_speaker": (
                "Several people are speaking at once, so it is hard to hear clearly. "
                "Could one person please speak near the phone? "
            ),
            "not_present": "If you were not there at the time and don't know something, feel free to say 'I don't know'. ",
            "sensitive": {
                "suicide": "I understand this is very hard to talk about. We are not investigating—only noting details for a doctor. ",
                "accident": "I am very sorry to hear about this accident. ",
                "maternal": "This is a sensitive topic; please share only what you feel comfortable remembering. ",
            },
            "intro_short": "I am very sorry for your family's loss. You can pause or stop at any time. ",
            "unclear_audio": "I'm sorry, I couldn't hear that clearly. Could you please say it once more?",
            "completed": "Thank you very much. I have noted everything safely. Let us review the summary together so we can fix any mistakes.",
        }
    if lang == "tanglish":
        return {
            "condolence": (
                "Vanakkam, naan Vajah. Ungal kudumbathil nadandha indha izhappukku engal aazhndha irangalgal. "
                "Neenga eppo venumnaalum stop pannalam, illa theriyadha kelvikku 'theriyala' nu sollalam. "
                "Medhuva sila simple questions-oda aarambikkalama?"
            ),
            "pause": (
                "Parava illa, avasarame illa. Neenga konjam relax pannunga. "
                "Namma ippo pause pannidalam, neenga ready aagumbodhu thirumba pesalam."
            ),
            "multi_speaker": (
                "Ore nerathula neraya per pesuradhala theliva kekkala. "
                "Dayavu seidhu oruthar mattum phone pakkathula vandhu pesunga. "
            ),
            "not_present": "Neenga andha nerathula pakkathula illa na, theriyadha vishayathukku 'theriyala' nu sollalam. ",
            "sensitive": {
                "suicide": "Idha pesuradhu evlo kashtam nu puriyudhu. Naanga endha investigation-um pannala, doctor-kaga mattum note panrom. ",
                "accident": "Indha accident pathi kettu romba varuthama irukku. ",
                "maternal": "Idhu romba sensitive-ana vishayam, ungalukku nyabagam irukkuradha mattum medhuva sollunga. ",
            },
            "intro_short": "Ungal kudumbathukku nadandha izhappukku engal irangalgal. Eppo venumnaalum stop pannalam. ",
            "unclear_audio": "Mannikkavum, voice theliva kekkala. Thirumba oru thadava solla mudiyuma?",
            "completed": "Romba nandri. Neenga sonna ellathaiyum note pannitten. Ippo oru thadava read-back panni correct-a irukka nu check pannalam.",
        }
    return {
        "condolence": (
            "வணக்கம், நான் வஜா. உங்கள் குடும்பத்தில் ஏற்பட்ட இந்த துயரமான இழப்புக்கு எங்கள் ஆழ்ந்த இரங்கல்கள். "
            "நீங்கள் எப்போது வேண்டுமானாலும் நிறுத்தலாம், அல்லது தெரியாத கேள்விக்கு 'தெரியாது' என்று சொல்லலாம். "
            "மெதுவாக சில எளிய கேள்விகளுடன் தொடங்கலாமா?"
        ),
        "pause": (
            "பரவாயில்லை, அவசரமே இல்லை. நீங்கள் கொஞ்சம் ஆசுவாசப்படுத்திக் கொள்ளுங்கள். "
            "நாம் இப்போது நிறுத்திவிட்டு, நீங்கள் தயாராக இருக்கும்போது தொடரலாம்."
        ),
        "multi_speaker": (
            "ஒரே நேரத்தில் பலர் பேசுவதால் தெளிவாகக் கேட்கவில்லை. "
            "தயவுசெய்து குடும்பத்தில் ஒருவர் மட்டும் போன் அருகில் வந்து பேசுங்கள். "
        ),
        "not_present": "நீங்கள் அந்த நேரத்தில் அருகில் இல்லை என்றால், தெரியாத விஷயங்களுக்கு தயங்காமல் 'தெரியாது' என்று சொல்லலாம். ",
        "sensitive": {
            "suicide": "இதைப் பேசுவது எவ்வளவு கடினம் என்று புரிகிறது. நாங்கள் எந்த விசாரணையும் செய்யவில்லை, மருத்துவருக்காக மட்டுமே குறிப்பெடுக்கிறோம். ",
            "accident": "இந்த விபத்தைப் பற்றி கேள்விப்பட்டு மிகவும் வருந்துகிறோம். ",
            "maternal": "இது மிகவும் உணர்வுபூர்வமான விஷயம், உங்களுக்கு நினைவிருப்பதை மட்டும் நிதானமாகச் சொல்லுங்கள். ",
        },
        "intro_short": "உங்கள் குடும்பத்தின் இந்த இழப்புக்கு ஆழ்ந்த இரங்கல்கள். எப்போது வேண்டுமானாலும் நிறுத்தலாம். ",
        "unclear_audio": "மன்னிக்கவும், குரல் தெளிவாகக் கேட்கவில்லை. தயவுசெய்து மீண்டும் ஒருமுறை சொல்ல முடியுமா?",
        "completed": "மிக்க நன்றி. நீங்கள் சொன்ன தகவல்களைப் பாதுகாப்பாகக் குறித்துக் கொண்டேன். இனி தவறுகள் இல்லாமல் சரிபார்க்கலாம்.",
    }
