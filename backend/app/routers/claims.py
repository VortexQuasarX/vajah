import json
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.access import ensure_consent_active, get_accessible_case
from app.auth import get_current_user
from app.config import settings
from app.crypto import save_encrypted_audio
from app.database import get_db
from app.models import BenefitClaim, Case, User
from app.schemas import BenefitClaimOut, BenefitsAssessRequest, ClaimUpdateRequest
from app.services.benefits_service import evaluate_benefits
from app.services.gemini_service import extract_benefits_from_voice
from app.services.stt_service import transcribe_audio
from app.services.tts_service import synthesize_speech_b64

router = APIRouter(prefix="/api/claims", tags=["claims"])


def _serialize_claim(row: BenefitClaim) -> BenefitClaimOut:
    return BenefitClaimOut(
        id=row.id,
        case_id=row.case_id,
        scheme_code=row.scheme_code,
        scheme_name=row.scheme_name,
        amount_inr=row.amount_inr,
        eligibility_status=row.eligibility_status,
        eligibility_reason=row.eligibility_reason,
        prefilled_form=json.loads(row.prefilled_form_json or "{}"),
        required_docs=json.loads(row.required_docs_json or "[]"),
        claim_status=row.claim_status,
    )


@router.get("/{case_id}", response_model=List[BenefitClaimOut])
def list_claims(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_accessible_case(db, case_id, current_user, allow_doctor=True, allow_shared=True)
    rows = db.query(BenefitClaim).filter(BenefitClaim.case_id == case_id).all()
    return [_serialize_claim(r) for r in rows]


def _upsert_claims(db: Session, case: Case, body: BenefitsAssessRequest) -> List[BenefitClaimOut]:
    evaluated = evaluate_benefits(
        case=case,
        who_answers=case.who_answers,
        is_main_earner=body.is_main_earner,
        has_bpl_card=body.has_bpl_card,
        has_pmjjby=body.has_pmjjby,
        has_pmsby=body.has_pmsby,
        has_widow=body.has_widow,
        bank_name=body.bank_name or "",
    )

    existing = {
        c.scheme_code: c
        for c in db.query(BenefitClaim).filter(BenefitClaim.case_id == case.id).all()
    }
    saved: List[BenefitClaim] = []
    for item in evaluated:
        row = existing.get(item["scheme_code"])
        if not row:
            row = BenefitClaim(
                case_id=case.id,
                scheme_code=item["scheme_code"],
                claim_status="drafted",
            )
            db.add(row)
        row.scheme_name = item["scheme_name"]
        row.amount_inr = item["amount_inr"]
        row.eligibility_status = item["eligibility_status"]
        row.eligibility_reason = item["eligibility_reason"]
        row.prefilled_form_json = json.dumps(item["prefilled_form"], ensure_ascii=False)
        if not row.required_docs_json or row.required_docs_json == "[]":
            row.required_docs_json = json.dumps(item["required_docs"], ensure_ascii=False)
        saved.append(row)

    db.commit()
    for r in saved:
        db.refresh(r)
    return [_serialize_claim(r) for r in saved]


@router.post("/{case_id}/assess", response_model=List[BenefitClaimOut])
def assess_claims(
    case_id: str,
    body: BenefitsAssessRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False, allow_shared=True)
    ensure_consent_active(case)
    return _upsert_claims(db, case, body)


@router.post("/{case_id}/assess-voice", response_model=List[BenefitClaimOut])
async def assess_claims_by_voice(
    case_id: str,
    audio_file: Optional[UploadFile] = File(default=None),
    text_input: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False, allow_shared=True)
    ensure_consent_active(case)

    transcript = (text_input or "").strip()
    if audio_file is not None:
        raw_bytes = await audio_file.read()
        if raw_bytes:
            ext = (audio_file.filename or "audio.webm").split(".")[-1]
            try:
                save_encrypted_audio(case.id, raw_bytes, ext=ext)
            except ValueError as exc:
                raise HTTPException(status_code=413, detail=str(exc)) from exc
            if not transcript:
                transcript, _ = await transcribe_audio(
                    raw_bytes,
                    filename=audio_file.filename or "audio.webm",
                    mime_type=audio_file.content_type or "audio/webm",
                    language_code=case.language_code,
                )

    if not transcript:
        raise HTTPException(status_code=400, detail="Could not hear response; please try again or use checkboxes.")

    extracted = await extract_benefits_from_voice(transcript)
    return _upsert_claims(
        db,
        case,
        BenefitsAssessRequest(
            is_main_earner=extracted.is_main_earner,
            has_bpl_card=extracted.has_bpl_card,
            has_pmjjby=extracted.has_pmjjby,
            has_pmsby=extracted.has_pmsby,
            has_widow=extracted.has_widow,
            bank_name=extracted.bank_name,
        ),
    )


@router.post("/transcribe", response_model=dict)
async def transcribe_claims_audio(
    audio_file: UploadFile = File(...),
    language_code: str = Form(default="ta-IN"),
    current_user: User = Depends(get_current_user),
):
    raw_bytes = await audio_file.read()
    if not raw_bytes:
        return {"transcript": "", "provider": "none"}
    if len(raw_bytes) > settings.max_audio_bytes:
        raise HTTPException(status_code=413, detail="Audio upload exceeds maximum allowed size (10 MB)")
    transcript, provider = await transcribe_audio(
        raw_bytes,
        filename=audio_file.filename or "audio.webm",
        mime_type=audio_file.content_type or "audio/webm",
        language_code=language_code,
    )
    return {"transcript": transcript, "provider": provider}


@router.post("/speak", response_model=dict)
async def speak_claims_prompt(
    text: str = Form(...),
    language_code: str = Form(default="ta-IN"),
    current_user: User = Depends(get_current_user),
):
    audio_b64 = await synthesize_speech_b64(text[:480], language_code=language_code)
    return {"audio_b64": audio_b64, "mime_type": "audio/wav"}


@router.patch("/{claim_id}", response_model=BenefitClaimOut)
def update_claim(
    claim_id: str,
    body: ClaimUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(BenefitClaim).filter(BenefitClaim.id == claim_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Claim not found")
    get_accessible_case(db, row.case_id, current_user, allow_doctor=False, allow_shared=True)

    if body.claim_status is not None:
        row.claim_status = body.claim_status
    if body.required_docs is not None:
        row.required_docs_json = json.dumps([d.model_dump() for d in body.required_docs], ensure_ascii=False)
    if body.prefilled_form is not None:
        row.prefilled_form_json = json.dumps(body.prefilled_form, ensure_ascii=False)

    db.commit()
    db.refresh(row)
    return _serialize_claim(row)
