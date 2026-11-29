from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from datetime import datetime, timezone

from app.access import ensure_answers_editable, ensure_consent_active, get_accessible_case
from app.auth import get_current_user
from app.crypto import purge_case_audio, save_encrypted_audio
from app.database import get_db
from app.models import Case, InterviewTurn, User, WhoAnswer
from app.schemas import InterviewTurnResponse, WhoAnswerOut
from app.services.dialogue_manager import (
    get_next_pending_question,
    get_prompts_for_lang,
    get_question_by_id,
    initialize_case_who_answers,
    load_who_questions,
)
from app.services.consent_service import (
    CONSENT_VERSION,
    classify_consent,
    consent_declined_message,
    consent_reask,
    consent_script,
    consent_thanks,
)
from app.services.gemini_service import extract_who_answers, rewrite_question_warm_hindi
from app.services.stt_service import transcribe_audio
from app.services.tts_service import synthesize_speech_b64

router = APIRouter(prefix="/api/interview", tags=["interview"])


def _serialize_who_answers(db: Session, case_id: str):
    rows = db.query(WhoAnswer).filter(WhoAnswer.case_id == case_id).all()
    return [
        WhoAnswerOut(
            who_question_id=w.who_question_id,
            question_label=w.question_label,
            raw_value=w.raw_value,
            normalized_value=w.normalized_value,
            confidence=w.confidence,
            followup_count=w.followup_count,
            status=w.status,
        )
        for w in rows
    ]


async def _handle_consent_turn(
    db: Session,
    case: Case,
    transcript: str,
    stt_provider: str,
    enc_path,
    prompts,
) -> InterviewTurnResponse:
    """Read the family's answer to the consent question. Only a clear yes starts the interview."""
    decision = classify_consent(transcript)
    turn_idx = len(case.turns) + 1
    family_turn = InterviewTurn(
        case_id=case.id,
        turn_index=turn_idx,
        speaker="family",
        transcript_text=transcript,
        stt_provider=stt_provider,
        audio_enc_path=enc_path,
        confidence=0.3 if decision == "unclear" else 1.0,
        is_unclear=(decision == "unclear"),
    )
    db.add(family_turn)
    qid = None
    completed = False

    if decision == "given":
        case.consent_status = "given"
        case.consent_given = True
        case.consent_given_at = datetime.now(timezone.utc)
        case.consent_method = "typed" if stt_provider == "manual" else "spoken"
        if not case.consent_text:
            case.consent_text = consent_script(case.language_code)
            case.consent_text_version = CONSENT_VERSION
        next_q = get_next_pending_question(db, case, phase1_only=False)
        if next_q:
            q_text = await rewrite_question_warm_hindi(
                next_q, is_clarification=False, sensitivity_flag=case.sensitivity_flag, language_code=case.language_code
            )
            reassurance = prompts["not_present"] if case.respondent_present_at_death is False else ""
            vajah_text = consent_thanks(case.language_code) + reassurance + q_text
            qid = next_q["who_question_id"]
        else:
            vajah_text = prompts["completed"]
            completed = True
    elif decision == "declined":
        case.consent_status = "declined"
        case.consent_given = False
        case.status = "stopped"
        purge_case_audio(case.id)  # nothing recorded for this case is kept
        for t in case.turns:
            t.audio_enc_path = None
        family_turn.audio_enc_path = None
        vajah_text = consent_declined_message(case.language_code)
    else:
        vajah_text = consent_reask(case.language_code)

    db.add(
        InterviewTurn(
            case_id=case.id,
            turn_index=turn_idx + 1,
            speaker="vajah",
            who_question_id=qid,
            prompt_text_hi=vajah_text,
        )
    )
    db.commit()
    audio_b64 = await synthesize_speech_b64(vajah_text, language_code=case.language_code)
    return InterviewTurnResponse(
        case_id=case.id,
        status=case.status,
        transcript_text=transcript,
        stt_provider=stt_provider,
        next_who_question_id=qid,
        vajah_text_hi=vajah_text,
        vajah_audio_b64=audio_b64,
        who_answers=_serialize_who_answers(db, case.id),
        completed=completed,
        sensitivity_flag=case.sensitivity_flag,
    )


@router.post("/{case_id}/start", response_model=InterviewTurnResponse)
async def start_interview(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)

    ensure_consent_active(case)
    ensure_answers_editable(case)
    initialize_case_who_answers(db, case, phase1_only=False)
    next_q = get_next_pending_question(db, case, phase1_only=False)
    prompts = get_prompts_for_lang(case.language_code)

    if not case.consent_given:
        # Ask for consent in full, and keep the exact wording the family was given.
        vajah_text = consent_script(case.language_code)
        case.consent_text = vajah_text
        case.consent_text_version = CONSENT_VERSION
        qid = None
    elif next_q:
        q_text = await rewrite_question_warm_hindi(
            next_q, is_clarification=False, sensitivity_flag=case.sensitivity_flag, language_code=case.language_code
        )
        reassurance = prompts["not_present"] if case.respondent_present_at_death is False else ""
        vajah_text = prompts["intro_short"] + reassurance + q_text
        qid = next_q["who_question_id"]
    else:
        vajah_text = prompts["completed"]
        qid = None

    turn_idx = len(case.turns) + 1
    db.add(
        InterviewTurn(
            case_id=case.id,
            turn_index=turn_idx,
            speaker="vajah",
            who_question_id=qid,
            prompt_text_hi=vajah_text,
        )
    )
    db.commit()

    audio_b64 = await synthesize_speech_b64(vajah_text, language_code=case.language_code)
    return InterviewTurnResponse(
        case_id=case.id,
        status=case.status,
        transcript_text="",
        stt_provider="none",
        next_who_question_id=qid,
        vajah_text_hi=vajah_text,
        vajah_audio_b64=audio_b64,
        who_answers=_serialize_who_answers(db, case.id),
        completed=(next_q is None and case.consent_given),
        sensitivity_flag=case.sensitivity_flag,
    )


@router.post("/{case_id}/turn", response_model=InterviewTurnResponse)
async def submit_interview_turn(
    case_id: str,
    audio_file: Optional[UploadFile] = File(default=None),
    text_input: Optional[str] = Form(default=None),
    current_question_id: Optional[str] = Form(default=None),
    silence_detected: bool = Form(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)

    ensure_consent_active(case)
    ensure_answers_editable(case)
    prompts = get_prompts_for_lang(case.language_code)

    if silence_detected:
        case.status = "paused"
        db.commit()
        audio_b64 = await synthesize_speech_b64(prompts["pause"], language_code=case.language_code)
        return InterviewTurnResponse(
            case_id=case.id,
            status=case.status,
            transcript_text="",
            stt_provider="none",
            next_who_question_id=current_question_id,
            vajah_text_hi=prompts["pause"],
            vajah_audio_b64=audio_b64,
            who_answers=_serialize_who_answers(db, case.id),
            paused_for_care=True,
            sensitivity_flag=case.sensitivity_flag,
        )

    enc_path = None
    transcript = (text_input or "").strip()
    stt_provider = "manual" if transcript else "none"

    if audio_file is not None:
        raw_bytes = await audio_file.read()
        if raw_bytes:
            ext = (audio_file.filename or "audio.webm").split(".")[-1]
            try:
                enc_path = save_encrypted_audio(case.id, raw_bytes, ext=ext)
            except ValueError as exc:
                raise HTTPException(status_code=413, detail=str(exc)) from exc
            if not transcript:
                transcript, stt_provider = await transcribe_audio(
                    raw_bytes,
                    filename=audio_file.filename or "audio.webm",
                    mime_type=audio_file.content_type or "audio/webm",
                    language_code=case.language_code,
                )

    if not transcript:
        clarify_text = prompts["unclear_audio"]
        audio_b64 = await synthesize_speech_b64(clarify_text, language_code=case.language_code)
        return InterviewTurnResponse(
            case_id=case.id,
            status=case.status,
            transcript_text="",
            stt_provider=stt_provider,
            next_who_question_id=current_question_id,
            vajah_text_hi=clarify_text,
            vajah_audio_b64=audio_b64,
            who_answers=_serialize_who_answers(db, case.id),
            sensitivity_flag=case.sensitivity_flag,
        )

    if case.consent_status == "pending":
        # Whatever is said now is an answer to the consent question, never to a medical question.
        return await _handle_consent_turn(db, case, transcript, stt_provider, enc_path, prompts)

    current_q = get_question_by_id(current_question_id, phase1_only=False) if current_question_id else None
    if not current_q:
        current_q = get_next_pending_question(db, case, phase1_only=False)

    pending_questions = load_who_questions(phase1_only=False)
    nlu = await extract_who_answers(transcript, current_q, pending_questions)

    turn_idx = len(case.turns) + 1
    family_turn = InterviewTurn(
        case_id=case.id,
        turn_index=turn_idx,
        speaker="family",
        who_question_id=current_q["who_question_id"] if current_q else None,
        transcript_text=transcript,
        stt_provider=stt_provider,
        audio_enc_path=enc_path,
        confidence=nlu.overall_confidence,
        is_unclear=(nlu.overall_confidence < 0.7),
    )
    db.add(family_turn)
    db.flush()

    if nlu.sensitivity_detected != "none":
        case.sensitivity_flag = nlu.sensitivity_detected
    if nlu.death_over_one_year:
        case.death_over_one_year = True
    if case.status == "paused" and not nlu.crying_or_distress:
        case.status = "in_progress"

    if nlu.crying_or_distress:
        case.status = "paused"
        db.commit()
        audio_b64 = await synthesize_speech_b64(prompts["pause"], language_code=case.language_code)
        return InterviewTurnResponse(
            case_id=case.id,
            status=case.status,
            transcript_text=transcript,
            stt_provider=stt_provider,
            next_who_question_id=current_q["who_question_id"] if current_q else None,
            vajah_text_hi=prompts["pause"],
            vajah_audio_b64=audio_b64,
            who_answers=_serialize_who_answers(db, case.id),
            paused_for_care=True,
            sensitivity_flag=case.sensitivity_flag,
        )

    needs_clarification = False
    for item in nlu.extracted_answers:
        row = (
            db.query(WhoAnswer)
            .filter(WhoAnswer.case_id == case.id, WhoAnswer.who_question_id == item.who_question_id)
            .first()
        )
        if not row:
            continue
        if item.confidence >= 0.7 or row.followup_count >= 2:
            val = item.normalized_value
            if item.duration_text and val == "Y":
                val = f"Y ({item.duration_text})"
            row.normalized_value = val
            row.raw_value = item.raw_evidence
            row.confidence = item.confidence
            row.evidence_turn_id = family_turn.id
            row.status = "answered"
        else:
            row.followup_count += 1
            row.confidence = item.confidence
            if current_q and item.who_question_id == current_q["who_question_id"]:
                needs_clarification = True

    if current_q and not nlu.extracted_answers:
        row = (
            db.query(WhoAnswer)
            .filter(WhoAnswer.case_id == case.id, WhoAnswer.who_question_id == current_q["who_question_id"])
            .first()
        )
        if row:
            if row.followup_count >= 2:
                row.normalized_value = "DK"
                row.raw_value = transcript
                row.confidence = nlu.overall_confidence
                row.evidence_turn_id = family_turn.id
                row.status = "answered"
            else:
                row.followup_count += 1
                needs_clarification = True

    db.flush()

    if needs_clarification and current_q:
        next_q = current_q
        q_text = await rewrite_question_warm_hindi(
            next_q, is_clarification=True, sensitivity_flag=case.sensitivity_flag, language_code=case.language_code
        )
        if nlu.multiple_speakers_or_noise:
            vajah_text = prompts["multi_speaker"] + q_text
        else:
            vajah_text = q_text
    else:
        next_q = get_next_pending_question(db, case, phase1_only=False)
        if next_q:
            preamble = prompts["sensitive"].get(case.sensitivity_flag, "")
            q_text = await rewrite_question_warm_hindi(
                next_q, is_clarification=False, sensitivity_flag=case.sensitivity_flag, language_code=case.language_code
            )
            vajah_text = f"{preamble}{q_text}".strip()
        else:
            case.status = "ready_for_review"
            vajah_text = prompts["completed"]

    db.add(
        InterviewTurn(
            case_id=case.id,
            turn_index=turn_idx + 1,
            speaker="vajah",
            who_question_id=next_q["who_question_id"] if next_q else None,
            prompt_text_hi=vajah_text,
        )
    )
    db.commit()

    audio_b64 = await synthesize_speech_b64(vajah_text, language_code=case.language_code)
    return InterviewTurnResponse(
        case_id=case.id,
        status=case.status,
        transcript_text=transcript,
        stt_provider=stt_provider,
        next_who_question_id=next_q["who_question_id"] if next_q else None,
        vajah_text_hi=vajah_text,
        vajah_audio_b64=audio_b64,
        who_answers=_serialize_who_answers(db, case.id),
        completed=(next_q is None),
        sensitivity_flag=case.sensitivity_flag,
        death_over_one_year=case.death_over_one_year,
    )
