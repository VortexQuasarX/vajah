from datetime import datetime, timezone
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session, object_session

from app.access import ensure_answers_editable, ensure_consent_active, get_accessible_case, visible_cases_query
from app.auth import get_current_user
from app.crypto import purge_case_audio, save_encrypted_audio
from app.database import get_db
from app.models import BenefitClaim, Case, CaseInvite, CauseAssessment, CauseSignature, User, WhoAnswer
from app.schemas import (
    CallCreateRequest,
    CaseCreateRequest,
    CaseOut,
    CaseShareRequest,
    CaseStatusUpdate,
    CauseAmendRequest,
    CauseCardOut,
    CauseSignatureOut,
    DoctorSignRequest,
    InterviewTurnOut,
    PilotMetricsOut,
    ReadbackResponse,
    WhoAnswerOut,
)
from app.services.dialogue_manager import (
    get_question_by_id,
    get_question_label,
    initialize_case_who_answers,
    load_who_questions,
)
from app.services.gemini_service import (
    extract_who_answers,
    generate_readback_summary_hi,
    rank_causes_with_gemini,
)
from app.services.answers_integrity import snapshot_answers
from app.services.call_service import UNKNOWN_SEX
from app.services.cause_engine import (
    UNDETERMINED,
    assess_evidence,
    compare_sources,
    evidence_lines_from_answers,
    sanitize_ai_result,
)
from app.services.interva_service import run_interva5
from app.services.stt_service import transcribe_audio
from app.services.tts_service import synthesize_speech_b64

router = APIRouter(prefix="/api/cases", tags=["cases"])


def _serialize_case(case: Case) -> CaseOut:
    turns = sorted(case.turns, key=lambda t: t.turn_index)
    shared_with_username = None
    if case.shared_with_user_id:
        sess = object_session(case)
        if sess is not None:
            shared_with_username = (
                sess.query(User.username)
                .filter(User.id == case.shared_with_user_id)
                .scalar()
            )
    return CaseOut(
        id=case.id,
        entry_mode=case.entry_mode,
        language_code=case.language_code,
        deceased_name=case.deceased_name,
        age_years=case.age_years,
        sex=case.sex,
        respondent_relation=case.respondent_relation,
        respondent_present_at_death=case.respondent_present_at_death,
        consent_given=case.consent_given,
        consent_status=case.consent_status,
        consent_method=case.consent_method,
        consent_given_at=case.consent_given_at,
        consent_withdrawn_at=case.consent_withdrawn_at,
        consent_text_version=case.consent_text_version,
        status=case.status,
        sensitivity_flag=case.sensitivity_flag,
        death_over_one_year=case.death_over_one_year,
        readback_summary_hi=case.readback_summary_hi,
        readback_confirmed=case.readback_confirmed,
        shared_with_username=shared_with_username,
        created_at=case.created_at,
        who_answers=[
            WhoAnswerOut(
                who_question_id=w.who_question_id,
                question_label=w.question_label,
                raw_value=w.raw_value,
                normalized_value=w.normalized_value,
                confidence=w.confidence,
                followup_count=w.followup_count,
                status=w.status,
            )
            for w in case.who_answers
        ],
        turns=[
            InterviewTurnOut(
                id=t.id,
                turn_index=t.turn_index,
                speaker=t.speaker,
                who_question_id=t.who_question_id,
                prompt_text_hi=t.prompt_text_hi,
                transcript_text=t.transcript_text,
                stt_provider=t.stt_provider,
                confidence=t.confidence,
                is_unclear=t.is_unclear,
                created_at=t.created_at,
            )
            for t in turns
        ],
    )


@router.get("", response_model=List[CaseOut])
def list_cases(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    cases = visible_cases_query(db, current_user).order_by(Case.created_at.desc()).all()
    return [_serialize_case(c) for c in cases]


@router.get("/metrics/summary", response_model=PilotMetricsOut)
def get_pilot_metrics(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    all_cases = visible_cases_query(db, current_user).all()
    visible_ids = [c.id for c in all_cases]
    all_causes = db.query(CauseAssessment).filter(CauseAssessment.case_id.in_(visible_ids)).all() if visible_ids else []
    all_claims = db.query(BenefitClaim).filter(BenefitClaim.case_id.in_(visible_ids)).all() if visible_ids else []

    completed = sum(1 for c in all_cases if c.status in {"ready_for_review", "signed"})
    signed = sum(1 for c in all_cases if c.status == "signed")
    concordant = sum(1 for ca in all_causes if not ca.disagreement_flag)
    concordance_pct = round((concordant / len(all_causes)) * 100) if all_causes else 100

    eligible_claims = [cl for cl in all_claims if cl.eligibility_status in {"likely_eligible", "needs_verification"}]
    return PilotMetricsOut(
        total_cases=len(all_cases),
        completed_interviews=completed,
        signed_causes=signed,
        concordance_pct=concordance_pct,
        claims_drafted=sum(1 for cl in all_claims if cl.claim_status == "drafted"),
        claims_submitted=sum(1 for cl in all_claims if cl.claim_status == "submitted"),
        claims_paid=sum(1 for cl in all_claims if cl.claim_status == "paid"),
        total_potential_inr=sum(cl.amount_inr for cl in eligible_claims),
    )


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(
    body: CaseCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = Case(
        created_by=current_user.id,
        entry_mode=body.entry_mode,
        language_code=body.language_code,
        deceased_name=body.deceased_name,
        age_years=body.age_years,
        sex=body.sex,
        respondent_relation=body.respondent_relation,
        respondent_present_at_death=body.respondent_present_at_death,
        consent_given=False,  # consent is asked for, and recorded, when the interview starts
        consent_status="pending",
        status="in_progress",
    )
    db.add(case)
    db.flush()
    initialize_case_who_answers(db, case, phase1_only=False)
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.post("/call", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_call_case(
    body: CallCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Open a case for a guided voice call. Nothing about the person who died is known or asked yet."""
    case = Case(
        created_by=current_user.id,
        entry_mode="family",
        language_code=body.language_code,
        age_years=0,  # placeholders until the family says (only after consent)
        sex=UNKNOWN_SEX,
        respondent_relation="family_member",
        respondent_present_at_death=None,
        consent_given=False,
        consent_status="pending",
        status="in_progress",
        call_step="consent",
    )
    db.add(case)
    db.flush()
    initialize_case_who_answers(db, case, phase1_only=False)
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=True, allow_shared=True)
    return _serialize_case(case)


@router.patch("/{case_id}/status", response_model=CaseOut)
def update_case_status(
    case_id: str,
    body: CaseStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    ensure_consent_active(case)
    ensure_answers_editable(case)
    case.status = body.status
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.post("/{case_id}/consent/withdraw", response_model=CaseOut)
def withdraw_consent(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    The family withdraws consent: processing stops and all recorded audio is deleted. An already-signed
    medical record keeps its 'signed' status; an unsigned case is stopped.
    """
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    if case.consent_status != "withdrawn":
        case.consent_status = "withdrawn"
        case.consent_given = False
        case.consent_withdrawn_at = datetime.now(timezone.utc)
        if case.status != "signed":
            case.status = "stopped"
    purge_case_audio(case.id)
    for t in case.turns:
        t.audio_enc_path = None
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.delete("/{case_id}/audio")
def delete_case_audio(case_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    deleted = purge_case_audio(case_id)
    for t in case.turns:
        t.audio_enc_path = None
    db.commit()
    return {"case_id": case_id, "deleted_files": deleted}


@router.delete("/{case_id}")
def erase_case_data(case_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Full data erasure for an unsigned case owned by the requester."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    if case.status == "signed":
        raise HTTPException(
            status_code=409,
            detail="Signed death records are legally locked and cannot be erased.",
        )
    for w in case.who_answers:
        w.evidence_turn_id = None
    db.flush()
    db.query(CaseInvite).filter(CaseInvite.case_id == case.id).delete()
    deleted_files = purge_case_audio(case.id)
    db.delete(case)
    db.commit()
    return {"case_id": case_id, "erased": True, "deleted_files": deleted_files}


async def _build_readback_summary(case: Case) -> str:
    answered_items = []
    for w in case.who_answers:
        if w.status == "answered":
            q_meta = get_question_by_id(w.who_question_id)
            answered_items.append(
                {
                    "id": w.who_question_id,
                    "label_hi": get_question_label(q_meta, case.language_code) if q_meta else w.question_label,
                    "value": w.normalized_value or "DK",
                }
            )
    return await generate_readback_summary_hi(
        case.age_years, case.sex, answered_items, language_code=case.language_code
    )


@router.post("/{case_id}/readback", response_model=ReadbackResponse)
async def generate_readback(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    ensure_consent_active(case)

    if case.status == "signed":
        # A signed record is read-only: show the summary as it was, never regenerate or store a new one.
        summary_hi = case.readback_summary_hi or await _build_readback_summary(case)
    else:
        summary_hi = await _build_readback_summary(case)
        case.readback_summary_hi = summary_hi
        db.commit()
        db.refresh(case)

    audio_b64 = await synthesize_speech_b64(summary_hi, language_code=case.language_code)
    return ReadbackResponse(
        case_id=case.id,
        summary_hi=summary_hi,
        audio_b64=audio_b64,
        readback_confirmed=case.readback_confirmed,
        who_answers=_serialize_case(case).who_answers,
    )


@router.post("/{case_id}/readback/confirm", response_model=ReadbackResponse)
async def confirm_or_correct_readback(
    case_id: str,
    confirmed: bool = Form(default=False),
    correction_text: Optional[str] = Form(default=None),
    correction_audio: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    ensure_consent_active(case)
    ensure_answers_editable(case)

    transcript = (correction_text or "").strip()
    if correction_audio is not None:
        raw_bytes = await correction_audio.read()
        if raw_bytes:
            ext = (correction_audio.filename or "audio.webm").split(".")[-1]
            try:
                save_encrypted_audio(case.id, raw_bytes, ext=ext)
            except ValueError as exc:
                raise HTTPException(status_code=413, detail=str(exc)) from exc
            if not transcript:
                transcript, _ = await transcribe_audio(
                    raw_bytes,
                    filename=correction_audio.filename or "audio.webm",
                    mime_type=correction_audio.content_type or "audio/webm",
                    language_code=case.language_code,
                )

    if transcript:
        all_questions = load_who_questions(phase1_only=False)
        nlu = await extract_who_answers(transcript, None, all_questions)
        for item in nlu.extracted_answers:
            row = (
                db.query(WhoAnswer)
                .filter(WhoAnswer.case_id == case.id, WhoAnswer.who_question_id == item.who_question_id)
                .first()
            )
            if row:
                val = item.normalized_value
                if item.duration_text and val == "Y":
                    val = f"Y ({item.duration_text})"
                row.normalized_value = val
                row.raw_value = item.raw_evidence
                row.confidence = item.confidence
                row.status = "answered"
        db.flush()
        case.readback_confirmed = False
        case.readback_summary_hi = await _build_readback_summary(case)
    elif confirmed:
        case.readback_confirmed = True
        if case.status == "in_progress":
            case.status = "ready_for_review"

    db.commit()
    db.refresh(case)
    audio_b64 = await synthesize_speech_b64(case.readback_summary_hi or "", language_code=case.language_code)
    return ReadbackResponse(
        case_id=case.id,
        summary_hi=case.readback_summary_hi or "",
        audio_b64=audio_b64,
        readback_confirmed=case.readback_confirmed,
        who_answers=_serialize_case(case).who_answers,
    )


def _current_version(ca: CauseAssessment) -> int:
    """0 = unsigned; otherwise the number of signatures on record (a legacy signed case counts as 1)."""
    db = object_session(ca)
    count = db.query(CauseSignature).filter(CauseSignature.case_id == ca.case_id).count() if db else 0
    if count == 0 and ca.signed_at is not None:
        return 1
    return count


def _backfill_original_signature(db: Session, ca: CauseAssessment) -> None:
    """Cases signed before history existed: record the original signature as version 1."""
    has_rows = db.query(CauseSignature).filter(CauseSignature.case_id == ca.case_id).count() > 0
    if has_rows or ca.signed_at is None or not ca.final_cause or not ca.signed_by:
        return
    db.add(
        CauseSignature(
            case_id=ca.case_id,
            version=1,
            action="sign",
            final_cause=ca.final_cause,
            final_icd10=ca.final_icd10 or "",
            doctor_override_note=ca.doctor_override_note,
            signed_by=ca.signed_by,
            signed_at=ca.signed_at,
        )
    )
    db.flush()


def _answers_intact(ca: CauseAssessment) -> Optional[bool]:
    """True/False: do the recorded answers still match what the doctor signed? None if there is nothing to compare."""
    db = object_session(ca)
    if db is None or ca.signed_at is None or ca.case is None:
        return None
    latest = (
        db.query(CauseSignature)
        .filter(CauseSignature.case_id == ca.case_id)
        .order_by(CauseSignature.version.desc())
        .first()
    )
    if latest is None or not latest.answers_digest:
        return None  # signed before fingerprints existed
    return snapshot_answers(ca.case.who_answers)[0] == latest.answers_digest


def _serialize_cause_card(ca: CauseAssessment) -> CauseCardOut:
    return CauseCardOut(
        case_id=ca.case_id,
        interva_top3=json.loads(ca.interva_top3_json or "[]"),
        gemini_top3=json.loads(ca.gemini_top3_json or "[]"),
        evidence_lines=json.loads(ca.evidence_lines_json or "[]"),
        disagreement_flag=ca.disagreement_flag,
        engine_mode=ca.engine_mode,
        final_cause=ca.final_cause,
        final_icd10=ca.final_icd10,
        doctor_override_note=ca.doctor_override_note,
        signed_by=ca.signed_by,
        signed_at=ca.signed_at,
        version=_current_version(ca),
        answers_intact=_answers_intact(ca),
        agreement=compare_sources(
            json.loads(ca.interva_top3_json or "[]"), json.loads(ca.gemini_top3_json or "[]")
        ),
        evidence=assess_evidence(ca.case.who_answers).as_dict() if ca.case is not None else None,
        ai_status=ca.gemini_status or "ok",
    )


@router.get("/{case_id}/cause", response_model=CauseCardOut)
def get_cause_card(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_accessible_case(db, case_id, current_user, allow_doctor=True, allow_shared=True)
    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case_id).first()
    if not ca:
        raise HTTPException(status_code=404, detail="Cause assessment not computed yet")
    return _serialize_cause_card(ca)


@router.post("/{case_id}/cause/compute", response_model=CauseCardOut)
async def compute_cause_card(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=True)
    ensure_consent_active(case)
    ensure_answers_editable(case)  # a signed card is not recomputed under the doctor's signature

    who_map = {w.who_question_id: (w.normalized_value or "DK") for w in case.who_answers}
    who_summary = [
        {"id": w.who_question_id, "label": w.question_label, "value": w.normalized_value or "DK"}
        for w in case.who_answers
        if w.status == "answered"
    ]
    family_turns = [
        {"id": t.id, "text": t.transcript_text or ""}
        for t in sorted(case.turns, key=lambda x: x.turn_index)
        if t.speaker == "family" and t.transcript_text
    ]

    labels = {q["who_question_id"]: q["label"] for q in load_who_questions()}
    evidence = assess_evidence(case.who_answers)

    if evidence.level == "insufficient":
        # Nothing was reported: say so rather than ask either engine to guess.
        interva_top3, engine_mode = [dict(UNDETERMINED)], "insufficient"
        gemini_top3, ai_status, evidence_lines = [], "skipped", []
    else:
        interva_top3, engine_mode = run_interva5(
            who_map, case.age_years, case.sex, sensitivity_flag=case.sensitivity_flag, labels=labels
        )
        raw_ai = await rank_causes_with_gemini(case.age_years, case.sex, who_summary, family_turns)
        if raw_ai is None:
            gemini_top3, ai_lines, ai_status = [], [], "unavailable"
        else:
            clean = sanitize_ai_result(raw_ai, family_turns)
            gemini_top3, ai_lines = clean["top3"], clean["evidence_lines"]
            ai_status = "ok" if gemini_top3 else "no_suggestion"
        evidence_lines, seen = [], set()
        for line in evidence_lines_from_answers(case.who_answers) + ai_lines:
            key = (line["turn_id"], line["quote"])
            if key not in seen:
                seen.add(key)
                evidence_lines.append(line)

    disagreement = compare_sources(interva_top3, gemini_top3) == "none"

    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    if not ca:
        ca = CauseAssessment(case_id=case.id)
        db.add(ca)

    ca.interva_top3_json = json.dumps(interva_top3, ensure_ascii=False)
    ca.gemini_top3_json = json.dumps(gemini_top3, ensure_ascii=False)
    ca.evidence_lines_json = json.dumps(evidence_lines, ensure_ascii=False)
    ca.disagreement_flag = disagreement
    ca.engine_mode = engine_mode
    ca.gemini_status = ai_status
    db.commit()
    db.refresh(ca)
    return _serialize_cause_card(ca)


@router.post("/{case_id}/cause/sign", response_model=CauseCardOut)
def sign_cause_card(
    case_id: str,
    body: DoctorSignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only a qualified doctor can sign the cause of death")

    case = get_accessible_case(db, case_id, current_user, allow_doctor=True)
    ensure_consent_active(case)

    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    if not ca:
        raise HTTPException(status_code=404, detail="Compute cause card before signing")

    if case.status == "signed":
        raise HTTPException(status_code=409, detail="This case has already been signed")
    if case.status != "ready_for_review":
        raise HTTPException(
            status_code=409,
            detail=f"Case is not ready for signing (status: {case.status}). "
            "The interview must be finished and the read-back confirmed first.",
        )
    if not case.readback_confirmed:
        raise HTTPException(
            status_code=409,
            detail="Case is not ready for signing: the family has not confirmed the read-back summary yet.",
        )

    ca.final_cause = body.final_cause
    ca.final_icd10 = body.final_icd10
    ca.doctor_override_note = body.doctor_override_note
    ca.signed_by = current_user.id
    ca.signed_at = datetime.now(timezone.utc)
    case.status = "signed"
    digest, snapshot = snapshot_answers(case.who_answers)
    db.add(
        CauseSignature(
            case_id=case.id,
            version=1,
            action="sign",
            final_cause=body.final_cause,
            final_icd10=body.final_icd10,
            doctor_override_note=body.doctor_override_note,
            answers_digest=digest,
            answers_snapshot=snapshot,
            signed_by=current_user.id,
            signed_at=ca.signed_at,
        )
    )
    db.commit()
    db.refresh(ca)
    return _serialize_cause_card(ca)


@router.post("/{case_id}/cause/amend", response_model=CauseCardOut)
def amend_cause_card(
    case_id: str,
    body: CauseAmendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Change an already-signed cause of death. The original signature stays on record; a reason is required."""
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only a qualified doctor can amend the cause of death")

    case = get_accessible_case(db, case_id, current_user, allow_doctor=True)
    ensure_consent_active(case)
    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    if case.status != "signed" or ca is None or ca.signed_at is None:
        raise HTTPException(status_code=409, detail="Only a signed case can be amended; sign it first")

    cause, icd = body.final_cause.strip(), body.final_icd10.strip()
    if cause == (ca.final_cause or "") and icd == (ca.final_icd10 or ""):
        raise HTTPException(status_code=400, detail="The amendment does not change the cause or ICD-10 code")

    _backfill_original_signature(db, ca)
    latest = (
        db.query(CauseSignature)
        .filter(CauseSignature.case_id == case.id)
        .order_by(CauseSignature.version.desc())
        .first()
    )
    now = datetime.now(timezone.utc)
    if latest is not None and latest.answers_digest:
        digest, snapshot = latest.answers_digest, latest.answers_snapshot
    else:  # signed before fingerprints existed: the best available is the answers as they are now
        digest, snapshot = snapshot_answers(case.who_answers)
    db.add(
        CauseSignature(
            case_id=case.id,
            version=(latest.version if latest else 1) + 1,
            action="amend",
            final_cause=cause,
            final_icd10=icd,
            doctor_override_note=body.doctor_override_note,
            amendment_reason=body.amendment_reason.strip(),
            answers_digest=digest,
            answers_snapshot=snapshot,
            signed_by=current_user.id,
            signed_at=now,
        )
    )
    ca.final_cause = cause
    ca.final_icd10 = icd
    ca.doctor_override_note = body.doctor_override_note
    ca.signed_by = current_user.id
    ca.signed_at = now
    db.commit()
    db.refresh(ca)
    return _serialize_cause_card(ca)


@router.get("/{case_id}/cause/history", response_model=List[CauseSignatureOut])
def get_cause_history(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Every signature and amendment, oldest first."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=True, allow_shared=True)
    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    rows = (
        db.query(CauseSignature)
        .filter(CauseSignature.case_id == case.id)
        .order_by(CauseSignature.version)
        .all()
    )
    out = [
        CauseSignatureOut(
            version=r.version,
            action=r.action,
            final_cause=r.final_cause,
            final_icd10=r.final_icd10,
            doctor_override_note=r.doctor_override_note,
            amendment_reason=r.amendment_reason,
            signed_by_name=r.signer.full_name,
            signed_at=r.signed_at,
        )
        for r in rows
    ]
    if not out and ca is not None and ca.signed_at is not None and ca.final_cause:
        signer = db.query(User).filter(User.id == ca.signed_by).first()  # legacy signed case
        out.append(
            CauseSignatureOut(
                version=1,
                action="sign",
                final_cause=ca.final_cause,
                final_icd10=ca.final_icd10 or "",
                doctor_override_note=ca.doctor_override_note,
                signed_by_name=signer.full_name if signer else "Unknown",
                signed_at=ca.signed_at,
            )
        )
    return out


@router.post("/{case_id}/share", response_model=CaseOut)
def share_case_with_helper(
    case_id: str,
    req: CaseShareRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Owner hands off a case to a family helper or ASHA health worker (non-doctor)."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False, allow_shared=False)
    ensure_consent_active(case)

    username = req.username.strip()
    target = db.query(User).filter(User.username == username).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target user not found")
    if target.id == case.created_by:
        raise HTTPException(status_code=400, detail="Case is already owned by this user")
    if target.role == "doctor":
        raise HTTPException(status_code=400, detail="Use doctor invite to assign a doctor")
    if not getattr(target, "active", True):
        raise HTTPException(status_code=400, detail="Target user account is inactive")

    case.shared_with_user_id = target.id
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.delete("/{case_id}/share", response_model=CaseOut)
def revoke_case_share(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Owner revokes health-worker / family helper handoff access."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False, allow_shared=False)
    case.shared_with_user_id = None
    db.commit()
    db.refresh(case)
    return _serialize_case(case)
