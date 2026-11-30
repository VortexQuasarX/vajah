from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: str
    username: str
    role: str
    full_name: str
    district: str
    email: Optional[str] = None
    professional_id: Optional[str] = None


class SignupRequest(BaseModel):
    username: str
    password: str
    role: Literal["user", "asha", "doctor"] = "user"
    full_name: str
    district: str = "Chengalpattu / Pilot"
    email: Optional[str] = None
    professional_id: Optional[str] = None
    invite_code: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CaseCreateRequest(BaseModel):
    entry_mode: Literal["asha", "family"] = "asha"
    language_code: Literal["ta-IN", "tanglish", "en-IN"] = "ta-IN"
    deceased_name: Optional[str] = None
    age_years: int = Field(..., ge=12, le=120)
    sex: Literal["female", "male", "other"]
    respondent_relation: str = "family_member"
    respondent_present_at_death: Optional[bool] = True
    consent_given: bool = False  # ignored: consent is always asked for, and recorded, by the interview


class CallCreateRequest(BaseModel):
    """A voice call starts with only the language; everything else is asked in the conversation, after consent."""

    language_code: Literal["ta-IN", "tanglish", "en-IN"] = "ta-IN"


class CaseStatusUpdate(BaseModel):
    status: Literal["in_progress", "paused", "stopped", "ready_for_review"]


class WhoAnswerOut(BaseModel):
    who_question_id: str
    question_label: str
    raw_value: Optional[str] = None
    normalized_value: Optional[str] = None
    confidence: float = 0.0
    followup_count: int = 0
    status: str


class InterviewTurnOut(BaseModel):
    id: str
    turn_index: int
    speaker: str
    who_question_id: Optional[str] = None
    prompt_text_hi: Optional[str] = None
    transcript_text: Optional[str] = None
    stt_provider: Optional[str] = None
    confidence: Optional[float] = None
    is_unclear: bool = False
    created_at: datetime


class CaseOut(BaseModel):
    id: str
    entry_mode: str
    language_code: str = "ta-IN"
    deceased_name: Optional[str]
    age_years: int
    sex: str
    respondent_relation: str
    respondent_present_at_death: Optional[bool]
    consent_given: bool
    consent_status: str = "pending"
    consent_method: Optional[str] = None
    consent_given_at: Optional[datetime] = None
    consent_withdrawn_at: Optional[datetime] = None
    consent_text_version: Optional[str] = None
    status: str
    sensitivity_flag: str
    death_over_one_year: bool
    readback_summary_hi: Optional[str]
    readback_confirmed: bool
    shared_with_username: Optional[str] = None
    created_at: datetime
    who_answers: List[WhoAnswerOut] = []
    turns: List[InterviewTurnOut] = []


class ExtractedWhoItem(BaseModel):
    who_question_id: str
    normalized_value: Literal["Y", "N", "DK"]
    duration_text: Optional[str] = None
    raw_evidence: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class NluExtractionResult(BaseModel):
    extracted_answers: List[ExtractedWhoItem] = []
    overall_confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    sensitivity_detected: Literal["none", "suicide", "accident", "maternal"] = "none"
    crying_or_distress: bool = False
    multiple_speakers_or_noise: bool = False
    death_over_one_year: bool = False
    consent_confirmed: Optional[bool] = None
    spoken_time_normalized: Optional[str] = None


class InterviewTurnResponse(BaseModel):
    case_id: str
    status: str
    transcript_text: str
    stt_provider: str
    next_who_question_id: Optional[str] = None
    vajah_text_hi: str
    vajah_audio_b64: Optional[str] = None
    vajah_audio_mime: str = "audio/wav"
    who_answers: List[WhoAnswerOut]
    completed: bool = False
    paused_for_care: bool = False
    sensitivity_flag: str = "none"
    death_over_one_year: bool = False
    stage: Optional[str] = None  # voice call only: consent | about | questions | summary | doctor | done | ended


class ReadbackResponse(BaseModel):
    case_id: str
    summary_hi: str
    audio_b64: Optional[str] = None
    audio_mime: str = "audio/wav"
    readback_confirmed: bool
    who_answers: List[WhoAnswerOut]


class CauseCandidate(BaseModel):
    cause: str
    icd10: str
    probability: Optional[float] = None  # only a real model (InterVA5) or legacy demo data has one
    support: Optional[str] = None  # strong | moderate | weak | none
    matched_findings: List[str] = []
    rationale: Optional[str] = None


class EvidenceSummary(BaseModel):
    level: str  # insufficient | limited | adequate
    asked: int
    answered: int
    reported: int
    denied: int
    unknown: int
    note: str = ""
    coverage: str = ""


class EvidenceLine(BaseModel):
    turn_id: str
    quote: str
    supports: str


class CauseCardOut(BaseModel):
    case_id: str
    interva_top3: List[CauseCandidate]
    gemini_top3: List[CauseCandidate]
    evidence_lines: List[EvidenceLine]
    disagreement_flag: bool
    engine_mode: str
    final_cause: Optional[str] = None
    final_icd10: Optional[str] = None
    doctor_override_note: Optional[str] = None
    signed_by: Optional[str] = None
    signed_at: Optional[datetime] = None
    version: int = 0  # 0 = unsigned, 1 = original signature, 2+ = amended
    agreement: Optional[str] = None  # full | partial | none | single | undetermined
    evidence: Optional[EvidenceSummary] = None
    ai_status: str = "ok"  # ok | no_suggestion | unavailable | skipped
    answers_intact: Optional[bool] = None  # None = not signed / no fingerprint; False = answers differ from what was signed


class DoctorSignRequest(BaseModel):
    final_cause: str = Field(..., min_length=2, max_length=200)
    final_icd10: str = Field(..., min_length=2, max_length=16)
    doctor_override_note: Optional[str] = Field(default=None, max_length=500)


class BenefitsAssessRequest(BaseModel):
    is_main_earner: bool = True
    has_bpl_card: bool = False
    has_pmjjby: bool = False
    has_pmsby: bool = False
    has_widow: bool = False
    bank_name: Optional[str] = None


class ChecklistDoc(BaseModel):
    doc: str
    checked: bool = False


class BenefitClaimOut(BaseModel):
    id: str
    case_id: str
    scheme_code: str
    scheme_name: str
    amount_inr: int
    eligibility_status: str
    eligibility_reason: Optional[str] = None
    prefilled_form: dict
    required_docs: List[ChecklistDoc]
    claim_status: str


class ClaimUpdateRequest(BaseModel):
    claim_status: Optional[Literal["drafted", "submitted", "paid"]] = None
    required_docs: Optional[List[ChecklistDoc]] = None
    prefilled_form: Optional[dict] = None


class BenefitsVoiceExtraction(BaseModel):
    is_main_earner: bool = True
    has_bpl_card: bool = False
    has_pmjjby: bool = False
    has_pmsby: bool = False
    has_widow: bool = False
    bank_name: Optional[str] = None
    has_death_cert: bool = True
    has_bpl_doc: bool = False
    has_passbook: bool = True
    has_fir_pmr: bool = False
    has_nominee_aadhaar: bool = True


class PilotMetricsOut(BaseModel):
    total_cases: int
    completed_interviews: int
    signed_causes: int
    concordance_pct: int
    claims_drafted: int
    claims_submitted: int
    claims_paid: int
    total_potential_inr: int


class InviteCreateRequest(BaseModel):
    doctor_username: str


class CaseInviteOut(BaseModel):
    id: str
    case_id: str
    doctor_username: str
    doctor_name: str
    status: str
    source: str = "manual"
    created_at: datetime
    expires_at: Optional[datetime] = None
    responded_at: Optional[datetime] = None


class DoctorInviteOut(BaseModel):
    """What a doctor sees about an invite before accepting: deliberately minimal."""

    id: str
    case_id: str
    invited_by_name: str
    age_years: int
    sex: str
    status: str
    created_at: datetime
    expires_at: Optional[datetime] = None


class DoctorOptionOut(BaseModel):
    """A doctor the case owner can pick, with just enough to choose sensibly."""

    username: str
    full_name: str
    district: str
    same_district: bool
    active: bool
    open_cases: int
    invite_status: Optional[str] = None


class CauseAmendRequest(BaseModel):
    final_cause: str = Field(..., min_length=2, max_length=200)
    final_icd10: str = Field(..., min_length=2, max_length=16)
    amendment_reason: str = Field(..., min_length=5, max_length=500)
    doctor_override_note: Optional[str] = Field(default=None, max_length=500)


class CauseSignatureOut(BaseModel):
    version: int
    action: str
    final_cause: str
    final_icd10: str
    doctor_override_note: Optional[str] = None
    amendment_reason: Optional[str] = None
    signed_by_name: str
    signed_at: datetime


class CaseShareRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
