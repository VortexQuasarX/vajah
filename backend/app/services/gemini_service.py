import json
import logging
import re
from typing import Any, Dict, List, Optional
from google import genai
from google.genai import types

from app.config import settings
from app.schemas import BenefitsVoiceExtraction, ExtractedWhoItem, NluExtractionResult
from app.services.dialogue_manager import get_question_prompt

logger = logging.getLogger(__name__)


def _get_client() -> Optional[genai.Client]:
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("your_"):
        return None
    return genai.Client(api_key=settings.gemini_api_key)


def _extract_spoken_duration(text: str) -> Optional[str]:
    patterns = [
        r"\b(\d+\s*(?:days?|naal|weeks?|vaaram|months?|maasam|hours?|mani))\b",
        r"\b((?:oru|rendu|moonu|naalu|anju|two|three|four|five)\s*(?:naal|days?|vaaram|weeks?|maasam|months?))\b",
        r"\b(after\s+pongal|pongal\s+apram|last\s+week|ponna\s+vaaram|yesterday|nethu)\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return None


def _fallback_extract(
    transcript: str,
    current_question: Optional[Dict[str, Any]],
) -> NluExtractionResult:
    """Deterministic multi-symptom Tamil/Tanglish/English NLU fallback when GEMINI_API_KEY is unset."""
    text = transcript.lower().strip()
    if not text:
        return NluExtractionResult(overall_confidence=0.2)

    crying = any(w in text for w in ["crying", "stop", "pause", "later", "azhugai", "azhudha", "niruthu", "apram", "podhum"])
    sensitivity = "none"
    if any(w in text for w in ["suicide", "self-harm", "hanging", "poison", "tharkolai", "visham"]):
        sensitivity = "suicide"
    elif any(w in text for w in ["accident", "crash", "injury", "fall", "snake", "vibathu", "adipadhu", "paambu"]):
        sensitivity = "accident"
    elif any(w in text for w in ["delivery", "pregnant", "pregnancy", "prasavam", "garbham"]):
        sensitivity = "maternal"

    over_one_year = any(
        w in text for w in ["over a year", "more than a year", "oru varushathukku mela", "2 years", "rendu varusham"]
    )
    duration = _extract_spoken_duration(text)

    if any(w in text for w in ["don't know", "dont know", "not sure", "no idea", "theriyala", "theriyadhu", "nyabagam illa", "தெரியாது", "தெரியல"]):
        if current_question:
            return NluExtractionResult(
                extracted_answers=[
                    ExtractedWhoItem(
                        who_question_id=current_question["who_question_id"],
                        normalized_value="DK",
                        raw_evidence=transcript,
                        confidence=0.95,
                    )
                ],
                overall_confidence=0.95,
                sensitivity_detected=sensitivity,
                crying_or_distress=crying,
                death_over_one_year=over_one_year,
                spoken_time_normalized=duration,
            )

    symptom_keywords = {
        "Id10077": ["accident", "injury", "crash", "fall", "snake", "vibathu", "adipadhu", "paambu", "காயம்", "விபத்து"],
        "Id10147": ["fever", "kaichal", "soodu", "காய்ச்சல்"],
        "Id10154": ["cough", "irumal", "இருமல்"],
        "Id10159": ["breath", "breathing", "moochu", "thinaral", "மூச்சு"],
        "Id10174": ["chest pain", "nenju vali", "nenjula vali", "நெஞ்சு வலி"],
        "Id10181": ["diarrhea", "loose motion", "வயிற்றுப்போக்கு"],
        "Id10188": ["vomit", "vomiting", "vandhi", "வாந்தி"],
        "Id10209": ["jaundice", "yellow eyes", "manjal kaamaalai", "மஞ்சள் காமாலை"],
        "Id10214": ["paralysis", "marathu", "one side", "பக்கவாதம்"],
        "Id10221": ["fits", "convulsion", "valippu", "வலிப்பு"],
        "Id10225": ["unconscious", "mayakkam", "மயக்கம்"],
    }

    yes_words = ["yes", "yeah", "had", "was", "aam", "aama", "irundhuchu", "vanthuchu", "ஆம்", "ஆமா", "இருந்தது", "வந்தது"]
    no_words = ["no", "nope", "never", "none", "illa", "illai", "kedaiyadhu", "இல்லை", "இல்ல"]

    extracted: List[ExtractedWhoItem] = []
    seen_ids = set()
    has_negation = any(
        (re.search(rf"\b{re.escape(w)}\b", text) if w.isascii() else w in text)
        for w in no_words
    )

    if not has_negation:
        for qid, kws in symptom_keywords.items():
            if any(kw in text for kw in kws):
                extracted.append(
                    ExtractedWhoItem(
                        who_question_id=qid,
                        normalized_value="Y",
                        duration_text=duration,
                        raw_evidence=transcript,
                        confidence=0.88,
                    )
                )
                seen_ids.add(qid)

    if current_question and current_question["who_question_id"] not in seen_ids:
        qid = current_question["who_question_id"]
        is_no = any(
            (re.search(rf"\b{re.escape(w)}\b", text) if w.isascii() else w in text)
            for w in no_words
        )
        is_yes = any(
            (re.search(rf"\b{re.escape(w)}\b", text) if w.isascii() else w in text)
            for w in yes_words
        )
        if is_no:
            extracted.append(
                ExtractedWhoItem(who_question_id=qid, normalized_value="N", raw_evidence=transcript, confidence=0.88)
            )
        elif is_yes:
            extracted.append(
                ExtractedWhoItem(
                    who_question_id=qid,
                    normalized_value="Y",
                    duration_text=duration,
                    raw_evidence=transcript,
                    confidence=0.86,
                )
            )

    return NluExtractionResult(
        extracted_answers=extracted,
        overall_confidence=0.86 if extracted else 0.45,
        sensitivity_detected=sensitivity,
        crying_or_distress=crying,
        death_over_one_year=over_one_year,
        spoken_time_normalized=duration,
    )


async def extract_who_answers(
    transcript: str,
    current_question: Optional[Dict[str, Any]],
    pending_questions: List[Dict[str, Any]],
) -> NluExtractionResult:
    """
    Use Gemini with strict JSON output to map a Tamil, Tanglish, or English utterance
    to one or more WHO 2022 verbal autopsy question IDs with confidence scores.
    """
    client = _get_client()
    if not client:
        return _fallback_extract(transcript, current_question)

    q_catalog = [
        {"id": q["who_question_id"], "label": q["label"], "label_ta": q.get("label_ta", q["label"])}
        for q in pending_questions
    ]
    current_id = current_question["who_question_id"] if current_question else "CONSENT"

    prompt = f"""
You are Vajah's medical-interview NLU for families in India (Tamil, English, and Tanglish only).
Current question ID being asked: {current_id}
Available WHO 2022 question IDs: {json.dumps(q_catalog, ensure_ascii=False)}

Family said: "{transcript}"

Rules:
1. Extract answers for the current question AND any other listed WHO questions clearly mentioned in the same utterance.
2. If the user explicitly denies an accident/injury (e.g. "no accident", "not an accident", "விபத்து இல்லை"), set normalized_value="N" and set sensitivity_detected="none".
3. ONLY set sensitivity_detected to "accident", "suicide", or "maternal" IF the user affirms that such an incident actually occurred or was the cause. If negated, leave sensitivity_detected as "none".
4. "theriyala", "theriyadhu", "I don't know", "not sure" -> normalized_value="DK", confidence=0.95.
5. Understand spoken time expressions like "moonu naalu naal", "last week", "Pongal apram" and put normalized duration in duration_text / spoken_time_normalized.
6. If the speech is ambiguous, noisy, or incomplete, set confidence < 0.7.
"""

    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=NluExtractionResult,
                temperature=0.1,
            ),
        )
        return NluExtractionResult.model_validate_json(response.text)
    except Exception as exc:
        logger.warning("Gemini NLU failed, using fallback: %s", exc)
        return _fallback_extract(transcript, current_question)


async def rewrite_question_warm_hindi(
    question: Dict[str, Any],
    is_clarification: bool = False,
    sensitivity_flag: str = "none",
    language_code: str = "ta-IN",
) -> str:
    """Rewrite the next WHO question in warm, simple spoken Tamil, Tanglish, or English with zero jargon."""
    base_prompt = get_question_prompt(question, language_code, is_clarification=is_clarification)
    client = _get_client()
    if not client:
        return base_prompt

    tone_note = ""
    if sensitivity_flag != "none":
        tone_note = "Be extra gentle and brief; never investigate or sound judgmental."

    if language_code == "en-IN":
        target_lang = "plain, warm Indian English"
    elif language_code == "tanglish":
        target_lang = "warm, everyday spoken Tanglish (natural Tamil words in Roman script mixed with simple English)"
    else:
        target_lang = "warm, everyday spoken Tamil (in Tamil script, gentle and respectful)"

    prompt = (
        f"Rewrite this verbal autopsy question into 1-2 short, warm, natural {target_lang} sentences "
        f"for a grieving family. Use everyday words, zero medical jargon, and end gently. "
        f"{tone_note}\n"
        f"{'This is a gentle clarification because the last answer was unclear.' if is_clarification else ''}\n"
        f"Question meaning: {question['label']} — {base_prompt}\n"
        f"Return ONLY the text to speak aloud."
    )
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.3),
        )
        text = (response.text or "").strip()
        return text if text else base_prompt
    except Exception as exc:
        logger.warning("Gemini question rewriter failed, using default prompt: %s", exc)
        return base_prompt


async def generate_readback_summary_hi(
    age_years: int,
    sex: str,
    answered_items: List[Dict[str, str]],
    language_code: str = "ta-IN",
) -> str:
    """Generate a short, warm Tamil, Tanglish, or English summary of recorded WHO answers for read-back."""
    yes_labels = [item["label_hi"] for item in answered_items if str(item["value"]).startswith("Y")]
    no_labels = [item["label_hi"] for item in answered_items if item["value"] == "N"]

    if language_code == "en-IN":
        fallback_text = (
            f"Here is what you shared for the {age_years}-year-old ({sex}): "
            f"Reported present: {', '.join(yes_labels) if yes_labels else 'None'}. "
            f"Reported absent: {len(no_labels)} items. "
            f"Is this accurate, or would you like to correct anything?"
        )
        target_lang = "warm, plain English"
    elif language_code == "tanglish":
        fallback_text = (
            f"{age_years} vayasu ({sex}) pathi neenga sonna details: "
            f"Irundhadhu: {', '.join(yes_labels) if yes_labels else 'Edhuvum illa'}. "
            f"Illa sonnadhu: {len(no_labels)}. "
            f"Idhu ellam correct-a irukka, illa edhaavadhu mathanuma?"
        )
        target_lang = "warm, everyday Tanglish (Tamil in Roman script + simple English)"
    else:
        fallback_text = (
            f"{age_years} வயது நபரைப் பற்றி நீங்கள் சொன்ன விவரங்கள்: "
            f"இருந்த அறிகுறிகள்: {', '.join(yes_labels) if yes_labels else 'ஏதுமில்லை'}. "
            f"இல்லை என்று சொன்னவை: {len(no_labels)}. "
            f"இது சரியாக உள்ளதா, அல்லது ஏதேனும் மாற்ற வேண்டுமா?"
        )
        target_lang = "simple spoken Tamil"

    client = _get_client()
    if not client:
        return fallback_text

    prompt = (
        f"Write a short, warm, respectful 3-4 sentence summary in {target_lang} for a grieving family, "
        f"reading back what was recorded for a {age_years}-year-old ({sex}). "
        f"Recorded items: {json.dumps(answered_items, ensure_ascii=False)}. "
        f"End by gently asking if everything is correct or if they want to change anything. "
        f"Use zero medical jargon. Return ONLY the text."
    )
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.25),
        )
        text = (response.text or "").strip()
        return text if text else fallback_text
    except Exception as exc:
        logger.warning("Gemini read-back failed, using fallback: %s", exc)
        return fallback_text


async def rank_causes_with_gemini(
    age_years: int,
    sex: str,
    who_summary: List[Dict[str, str]],
    family_turns: List[Dict[str, str]],
) -> Dict[str, Any]:
    """
    Ask Gemini to produce top 3 probable causes with ICD-10 codes and exact transcript evidence lines.
    Returns {"top3": [...], "evidence_lines": [...]}.
    """
    def _fallback() -> Dict[str, Any]:
        yes_ids = {item["id"] for item in who_summary if str(item["value"]).startswith("Y")}
        quotes = [
            {"turn_id": t["id"], "quote": t["text"], "supports": "Clinical symptom timeline"}
            for t in family_turns[:3]
            if t.get("text")
        ]
        if "Id10077" in yes_ids:
            top3 = [
                {"cause": "Accidental injury / External cause", "icd10": "V89", "probability": 0.72, "rationale": "Reported injury/accident prior to death."},
                {"cause": "Hypovolemic / Traumatic shock", "icd10": "T79.4", "probability": 0.18, "rationale": "Secondary to trauma."},
                {"cause": "Unspecified external cause", "icd10": "X59", "probability": 0.10, "rationale": "Needs clinical review."},
            ]
        elif "Id10174" in yes_ids:
            top3 = [
                {"cause": "Acute myocardial infarction (Heart attack)", "icd10": "I21", "probability": 0.68, "rationale": "Chest pain with breathing difficulty."},
                {"cause": "Acute coronary syndrome / Heart failure", "icd10": "I50", "probability": 0.20, "rationale": "Cardiopulmonary distress."},
                {"cause": "Lower respiratory infection", "icd10": "J18", "probability": 0.12, "rationale": "Differential for dyspnea."},
            ]
        elif "Id10214" in yes_ids:
            top3 = [
                {"cause": "Cerebrovascular accident (Stroke)", "icd10": "I64", "probability": 0.70, "rationale": "One-sided weakness/paralysis."},
                {"cause": "Hypertensive encephalopathy", "icd10": "I67.4", "probability": 0.18, "rationale": "Neurological decline."},
                {"cause": "Sepsis / Meningitis", "icd10": "G03", "probability": 0.12, "rationale": "Differential."},
            ]
        else:
            top3 = [
                {"cause": "Acute respiratory infection / Pneumonia", "icd10": "J18", "probability": 0.52, "rationale": "Fever/cough/breathing symptoms."},
                {"cause": "Pulmonary tuberculosis", "icd10": "A15", "probability": 0.28, "rationale": "Chronic respiratory signs."},
                {"cause": "Unspecified febrile illness", "icd10": "R50.9", "probability": 0.20, "rationale": "Differential."},
            ]
        return {"top3": top3, "evidence_lines": quotes}

    client = _get_client()
    if not client:
        return _fallback()

    prompt = (
        f"You are a clinical verbal-autopsy decision-support assistant for an Indian physician.\n"
        f"Patient: {age_years}y {sex}.\n"
        f"WHO 2022 Answers: {json.dumps(who_summary, ensure_ascii=False)}\n"
        f"Family Transcript Turns: {json.dumps(family_turns, ensure_ascii=False)}\n\n"
        f"Return strict JSON with keys:\n"
        f"- top3: list of 3 objects {{cause, icd10, probability, rationale}}\n"
        f"- evidence_lines: list of up to 4 objects {{turn_id, quote, supports}} citing exact quotes from Family Transcript Turns."
    )
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        data = json.loads(response.text)
        if isinstance(data, dict) and data.get("top3"):
            return data
    except Exception as exc:
        logger.warning("Gemini cause ranker failed, using fallback: %s", exc)
    return _fallback()


async def extract_benefits_from_voice(transcript: str) -> BenefitsVoiceExtraction:
    """Extract household & insurance eligibility fields and document availability from spoken Tamil, Tanglish, or English."""
    text = transcript.lower()
    fallback = BenefitsVoiceExtraction(
        is_main_earner=not any(w in text for w in ["not earner", "didn't earn", "earner illa", "sambadhikkala"]),
        has_bpl_card=any(w in text for w in ["bpl", "ration", "yellow card", "antyodaya", "aay", "card irukku"]),
        has_pmjjby=any(w in text for w in ["pmjjby", "jeevan jyoti", "436", "life insurance"]),
        has_pmsby=any(w in text for w in ["pmsby", "suraksha", "20", "accident insurance"]),
        has_widow=any(w in text for w in ["widow", "wife", "manaivi", "vidhavai", "spouse"]),
        has_death_cert=any(w in text for w in ["death certificate", "certificate irukku", "death cert"]),
        has_bpl_doc=any(w in text for w in ["ration card", "bpl card", "income cert"]),
        has_passbook=any(w in text for w in ["bank", "passbook", "account"]),
        has_fir_pmr=any(w in text for w in ["fir", "postmortem", "police", "post mortem"]),
        has_nominee_aadhaar=any(w in text for w in ["aadhaar", "aadhar", "id card"]),
    )
    client = _get_client()
    if not client:
        return fallback

    prompt = f"""
You are Vajah's Welfare Benefits Voice Assistant for families in India (Tamil, Tanglish, and English).
Family said: "{transcript}"

Extract both eligibility answers and document availability:
- is_main_earner: true if deceased earned for the family
- has_bpl_card: true if family mentions BPL, PHH, Antyodaya, ration card, or low income
- has_pmjjby: true if enrolled in bank life insurance or 436 annual debit
- has_pmsby: true if enrolled in accidental insurance or 20 debit
- has_widow: true if there is a surviving wife / widow
- bank_name: mentioned bank name (e.g. "State Bank of India", "Indian Bank") or null
- has_death_cert: true if they have death certificate or say yes to it
- has_bpl_doc: true if they have BPL ration card document available
- has_passbook: true if they have bank passbook available
- has_fir_pmr: true if they have police FIR / post-mortem report available
- has_nominee_aadhaar: true if they have Aadhaar card available
"""
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=BenefitsVoiceExtraction,
                temperature=0.1,
            ),
        )
        return BenefitsVoiceExtraction.model_validate_json(response.text)
    except Exception as exc:
        logger.warning("Gemini benefits extraction failed, using fallback: %s", exc)
        return fallback
