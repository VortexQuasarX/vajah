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
    get_question_prompt,
    initialize_case_who_answers,
    load_who_questions,
)
from app.routers.cases import _build_readback_summary
from app.services import assignment_service
from app.services import call_service as call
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


async def _question_text(case: Case, question, is_clarification: bool = False) -> str:
    """In a voice call use the prepared wording (instant, and its audio is cached); elsewhere let AI reword it."""
    if case.call_step is not None:
        return get_question_prompt(question, case.language_code, is_clarification=is_clarification)
    return await rewrite_question_warm_hindi(
        question, is_clarification=is_clarification, sensitivity_flag=case.sensitivity_flag, language_code=case.language_code
    )


async def _reply(
    db: Session,
    case: Case,
    text: str,
    transcript: str,
    stt_provider: str,
    qid: Optional[str] = None,
    turn_index: Optional[int] = None,
) -> InterviewTurnResponse:
    """Record what Vajah says in a voice call, speak it, and tell the call screen where we are."""
    db.add(
        InterviewTurn(
            case_id=case.id,
            turn_index=turn_index or len(case.turns) + 1,
            speaker="vajah",
            who_question_id=qid,
            prompt_text_hi=text,
        )
    )
    db.commit()
    db.refresh(case)
    stage = call.stage_for(case)
    return InterviewTurnResponse(
        case_id=case.id,
        status=case.status,
        transcript_text=transcript,
        stt_provider=stt_provider,
        next_who_question_id=qid,
        vajah_text_hi=text,
        vajah_audio_b64=await synthesize_speech_b64(text, language_code=case.language_code),
        who_answers=_serialize_who_answers(db, case.id),
        completed=stage in {"done", "ended"},
        sensitivity_flag=case.sensitivity_flag,
        stage=stage,
    )


async def _first_health_question(db: Session, case: Case, lead_in: str):
    next_q = get_next_pending_question(db, case, phase1_only=False)
    if not next_q:
        return lead_in, None
    return lead_in + await _question_text(case, next_q), next_q["who_question_id"]


async def _read_back(db: Session, case: Case) -> str:
    db.refresh(case)
    case.readback_summary_hi = await _build_readback_summary(case)
    case.readback_confirmed = False
    return case.readback_summary_hi + call.say(case.language_code, "summary_ask")


async def _handle_call_step(db: Session, case: Case, transcript: str, stt_provider: str, enc_path) -> InterviewTurnResponse:
    """The parts of a voice call that are not health questions: the details, the summary and the doctor."""
    step, lang = case.call_step, case.language_code
    turn_idx = len(case.turns) + 1
    family_turn = InterviewTurn(
        case_id=case.id,
        turn_index=turn_idx,
        speaker="family",
        who_question_id=None,
        transcript_text=transcript,
        stt_provider=stt_provider,
        audio_enc_path=enc_path,
    )
    db.add(family_turn)
    db.flush()
    qid = None

    if step in call.INTAKE_STEPS:
        outcome, text = await call.handle_detail_answer(case, transcript)
        if outcome == "stop":
            case.status = "stopped"
            case.call_step = "done"
        elif outcome == "ready":
            db.flush()
            text, qid = await _first_health_question(db, case, text)

    elif step == "summary":
        said_yes = call.parse_yes_no(transcript) is True and len(transcript.split()) <= 6
        corrections = [] if said_yes else (await extract_who_answers(transcript, None, load_who_questions(phase1_only=False))).extracted_answers
        if said_yes:
            case.readback_confirmed = True
            case.status = "ready_for_review"
            case.call_step = "doctor"
            text = call.say(lang, "doctor")
        elif corrections:
            for item in corrections:
                row = (
                    db.query(WhoAnswer)
                    .filter(WhoAnswer.case_id == case.id, WhoAnswer.who_question_id == item.who_question_id)
                    .first()
                )
                if row:
                    duration = f"Y ({item.duration_text})" if item.duration_text and item.normalized_value == "Y" else None
                    row.normalized_value = duration or item.normalized_value
                    row.raw_value = item.raw_evidence
                    row.confidence = item.confidence
                    row.evidence_turn_id = family_turn.id
                    row.status = "answered"
            db.flush()
            text = await _read_back(db, case)
        else:
            text = call.say(lang, "summary_again")

    elif step == "doctor":
        answer = call.parse_yes_no(transcript)
        notify_args = None
        if answer is None:
            text = call.say(lang, "doctor_again")
        else:
            case.call_step = "done"
            text = call.say(lang, "doctor_later")
            if answer:
                existing = assignment_service.active_invite_for_case(db, case.id)
                invite = existing or assignment_service.auto_assign(db, case)
                if invite is None:
                    text = call.say(lang, "doctor_none")
                else:
                    db.flush()
                    doctor = db.query(User).filter(User.id == invite.doctor_id).first()
                    text = call.say(lang, "doctor_sent").format(name=doctor.full_name)
                    if existing is None:
                        notify_args = (doctor, case, invite)
        res = await _reply(db, case, text, transcript, stt_provider, qid=qid, turn_index=turn_idx + 1)
        if notify_args is not None:
            from app.services.notifications import notify_doctor_invite

            notify_doctor_invite(*notify_args)
        return res

    else:  # done
        text = call.say(lang, "done")

    return await _reply(db, case, text, transcript, stt_provider, qid=qid, turn_index=turn_idx + 1)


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
        next_q = None
        if case.call_step is not None:
            case.call_step = "relation"
            vajah_text = consent_thanks(case.language_code) + call.say(case.language_code, "relation")
        else:
            next_q = get_next_pending_question(db, case, phase1_only=False)
            if next_q:
                q_text = await _question_text(case, next_q)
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
        completed=completed if case.call_step is None else decision == "declined",
        sensitivity_flag=case.sensitivity_flag,
        stage=call.stage_for(case),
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
    prompts = get_prompts_for_lang(case.language_code)

    if case.call_step is not None and case.consent_given:
        if case.call_step in call.INTAKE_STEPS:
            return await _reply(db, case, call.prompt_for(case), "", "none")
        if case.call_step == "summary":
            return await _reply(db, case, await _read_back(db, case), "", "none")
        if case.call_step in {"doctor", "done"}:
            return await _reply(db, case, call.say(case.language_code, case.call_step), "", "none")

    # While a call is still collecting details, skip rules must not run: age and sex are not known yet.
    in_intake = case.call_step is not None and not case.consent_given
    next_q = None if in_intake else get_next_pending_question(db, case, phase1_only=False)

    if not case.consent_given:
        # Ask for consent in full, and keep the exact wording the family was given.
        vajah_text = consent_script(case.language_code)
        case.consent_text = vajah_text
        case.consent_text_version = CONSENT_VERSION
        qid = None
    elif next_q:
        q_text = await _question_text(case, next_q)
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
        stage=call.stage_for(case),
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
            stage=call.stage_for(case),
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
            stage=call.stage_for(case),
        )

    if case.consent_status == "pending":
        # Whatever is said now is an answer to the consent question, never to a medical question.
        return await _handle_consent_turn(db, case, transcript, stt_provider, enc_path, prompts)

    if case.call_step is not None and case.call_step != "questions":
        return await _handle_call_step(db, case, transcript, stt_provider, enc_path)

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
            stage=call.stage_for(case),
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
        q_text = await _question_text(case, next_q, is_clarification=True)
        if nlu.multiple_speakers_or_noise:
            vajah_text = prompts["multi_speaker"] + q_text
        else:
            vajah_text = q_text
    else:
        next_q = get_next_pending_question(db, case, phase1_only=False)
        if next_q:
            preamble = prompts["sensitive"].get(case.sensitivity_flag, "")
            # in a call the gentle preamble is said once, not before every following question
            if case.call_step is not None and next_q["who_question_id"] != "Id10147":
                preamble = ""
            vajah_text = f"{preamble}{await _question_text(case, next_q)}".strip()
        else:
            case.status = "ready_for_review"
            if case.call_step is not None:
                case.call_step = "summary"
                db.flush()
                vajah_text = await _read_back(db, case)
            else:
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
        completed=(next_q is None and case.call_step is None),
        sensitivity_flag=case.sensitivity_flag,
        death_over_one_year=case.death_over_one_year,
        stage=call.stage_for(case),
    )
