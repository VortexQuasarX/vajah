from datetime import datetime, timezone
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.crypto import purge_case_audio, save_encrypted_audio
from app.database import get_db
from app.models import BenefitClaim, Case, CauseAssessment, User, WhoAnswer
from app.schemas import (
    CaseCreateRequest,
    CaseOut,
    CaseStatusUpdate,
    CauseCardOut,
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
from app.services.interva_service import run_interva5
from app.services.stt_service import transcribe_audio
from app.services.tts_service import synthesize_speech_b64

router = APIRouter(prefix="/api/cases", tags=["cases"])


def _serialize_case(case: Case) -> CaseOut:
    turns = sorted(case.turns, key=lambda t: t.turn_index)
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
        status=case.status,
        sensitivity_flag=case.sensitivity_flag,
        death_over_one_year=case.death_over_one_year,
        readback_summary_hi=case.readback_summary_hi,
        readback_confirmed=case.readback_confirmed,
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
    cases = db.query(Case).order_by(Case.created_at.desc()).all()
    return [_serialize_case(c) for c in cases]


@router.get("/metrics/summary", response_model=PilotMetricsOut)
def get_pilot_metrics(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    all_cases = db.query(Case).all()
    all_causes = db.query(CauseAssessment).all()
    all_claims = db.query(BenefitClaim).all()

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
        consent_given=body.consent_given,
        status="in_progress",
    )
    db.add(case)
    db.flush()
    initialize_case_who_answers(db, case, phase1_only=False)
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return _serialize_case(case)


@router.patch("/{case_id}/status", response_model=CaseOut)
def update_case_status(
    case_id: str,
    body: CaseStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    case.status = body.status
    db.commit()
    db.refresh(case)
    return _serialize_case(case)


@router.delete("/{case_id}/audio")
def delete_case_audio(case_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    deleted = purge_case_audio(case_id)
    for t in case.turns:
        t.audio_enc_path = None
    db.commit()
    return {"case_id": case_id, "deleted_files": deleted}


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
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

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
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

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
    )


@router.get("/{case_id}/cause", response_model=CauseCardOut)
def get_cause_card(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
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
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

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

    interva_top3, engine_mode = run_interva5(
        who_map, case.age_years, case.sex, sensitivity_flag=case.sensitivity_flag
    )
    gemini_res = await rank_causes_with_gemini(case.age_years, case.sex, who_summary, family_turns)
    gemini_top3 = gemini_res.get("top3", [])
    evidence_lines = gemini_res.get("evidence_lines", [])

    top_interva_icd = (interva_top3[0]["icd10"] if interva_top3 else "").split(".")[0]
    top_gemini_icd = (gemini_top3[0]["icd10"] if gemini_top3 else "").split(".")[0]
    disagreement = bool(top_interva_icd and top_gemini_icd and top_interva_icd != top_gemini_icd)

    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    if not ca:
        ca = CauseAssessment(case_id=case.id)
        db.add(ca)

    ca.interva_top3_json = json.dumps(interva_top3, ensure_ascii=False)
    ca.gemini_top3_json = json.dumps(gemini_top3, ensure_ascii=False)
    ca.evidence_lines_json = json.dumps(evidence_lines, ensure_ascii=False)
    ca.disagreement_flag = disagreement
    ca.engine_mode = engine_mode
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

    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    ca = db.query(CauseAssessment).filter(CauseAssessment.case_id == case.id).first()
    if not ca:
        raise HTTPException(status_code=404, detail="Compute cause card before signing")

    ca.final_cause = body.final_cause
    ca.final_icd10 = body.final_icd10
    ca.doctor_override_note = body.doctor_override_note
    ca.signed_by = current_user.id
    ca.signed_at = datetime.now(timezone.utc)
    case.status = "signed"
    db.commit()
    db.refresh(ca)
    return _serialize_cause_card(ca)
