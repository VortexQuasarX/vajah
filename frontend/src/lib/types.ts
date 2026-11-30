export interface User {
  id: string;
  username: string;
  role: "asha" | "doctor" | "user";
  full_name: string;
  district: string;
  email?: string | null;
  professional_id?: string | null;
}

export interface WhoAnswer {
  who_question_id: string;
  question_label: string;
  raw_value?: string | null;
  normalized_value?: string | null;
  confidence: number;
  followup_count: number;
  status: "pending" | "answered" | "skipped";
}

export interface InterviewTurn {
  id: string;
  turn_index: number;
  speaker: "vajah" | "family";
  who_question_id?: string | null;
  prompt_text_hi?: string | null;
  transcript_text?: string | null;
  stt_provider?: string | null;
  confidence?: number | null;
  is_unclear: boolean;
  created_at: string;
}

export interface CaseItem {
  id: string;
  entry_mode: "asha" | "family";
  language_code: "ta-IN" | "tanglish" | "en-IN";
  deceased_name?: string | null;
  age_years: number;
  sex: "female" | "male" | "other";
  respondent_relation: string;
  respondent_present_at_death?: boolean | null;
  consent_given: boolean;
  consent_status: "pending" | "given" | "declined" | "withdrawn";
  consent_method?: string | null;
  consent_given_at?: string | null;
  consent_withdrawn_at?: string | null;
  status: string;
  sensitivity_flag: string;
  death_over_one_year: boolean;
  readback_summary_hi?: string | null;
  readback_confirmed: boolean;
  shared_with_username?: string | null;
  created_at: string;
  who_answers: WhoAnswer[];
  turns: InterviewTurn[];
}

export interface InterviewTurnResponse {
  case_id: string;
  status: string;
  transcript_text: string;
  stt_provider: string;
  next_who_question_id?: string | null;
  vajah_text_hi: string;
  vajah_audio_b64?: string | null;
  vajah_audio_mime: string;
  who_answers: WhoAnswer[];
  completed: boolean;
  paused_for_care: boolean;
  sensitivity_flag: string;
  death_over_one_year?: boolean;
  /** Voice call only. */
  stage?: "consent" | "about" | "questions" | "summary" | "doctor" | "done" | "ended" | null;
}

export interface ReadbackResponse {
  case_id: string;
  summary_hi: string;
  audio_b64?: string | null;
  audio_mime: string;
  readback_confirmed: boolean;
  who_answers: WhoAnswer[];
}

export interface CauseCandidate {
  cause: string;
  icd10: string;
  probability?: number | null; // only a real model (InterVA5) or older demo data has one
  support?: "strong" | "moderate" | "weak" | "none" | null;
  matched_findings?: string[];
  rationale?: string | null;
}

export interface EvidenceSummary {
  level: "insufficient" | "limited" | "adequate";
  asked: number;
  answered: number;
  reported: number;
  denied: number;
  unknown: number;
  note: string;
  coverage: string;
}

export interface EvidenceLine {
  turn_id: string;
  quote: string;
  supports: string;
}

export interface CauseCard {
  case_id: string;
  interva_top3: CauseCandidate[];
  gemini_top3: CauseCandidate[];
  evidence_lines: EvidenceLine[];
  disagreement_flag: boolean;
  engine_mode: string;
  agreement?: "full" | "partial" | "none" | "single" | "undetermined" | null;
  evidence?: EvidenceSummary | null;
  ai_status?: "ok" | "no_suggestion" | "unavailable" | "skipped";
  final_cause?: string | null;
  final_icd10?: string | null;
  doctor_override_note?: string | null;
  signed_by?: string | null;
  signed_at?: string | null;
  version?: number;
  answers_intact?: boolean | null;
}

export interface CauseSignature {
  version: number;
  action: "sign" | "amend";
  final_cause: string;
  final_icd10: string;
  doctor_override_note?: string | null;
  amendment_reason?: string | null;
  signed_by_name: string;
  signed_at: string;
}

export interface ChecklistDoc {
  doc: string;
  checked: boolean;
}

export interface BenefitClaim {
  id: string;
  case_id: string;
  scheme_code: string;
  scheme_name: string;
  amount_inr: number;
  eligibility_status: "likely_eligible" | "needs_verification" | "not_eligible";
  eligibility_reason?: string | null;
  prefilled_form: Record<string, unknown>;
  required_docs: ChecklistDoc[];
  claim_status: "drafted" | "submitted" | "paid";
}

export interface PilotMetrics {
  total_cases: number;
  completed_interviews: number;
  signed_causes: number;
  concordance_pct: number;
  claims_drafted: number;
  claims_submitted: number;
  claims_paid: number;
  total_potential_inr: number;
}

export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  database: string;
  capabilities: {
    elevenlabs_voice: boolean;
    sarvam_voice: boolean;
    gemini_nlu: boolean;
    whisper_fallback: boolean;
    openva_r: boolean;
  };
}

export interface CaseInvite {
  id: string;
  case_id: string;
  doctor_username: string;
  doctor_name: string;
  status: "pending" | "accepted" | "declined" | "revoked" | "expired";
  source: "manual" | "auto" | "escalation";
  created_at: string;
  expires_at?: string | null;
  responded_at?: string | null;
}

export interface DoctorOption {
  username: string;
  full_name: string;
  district: string;
  same_district: boolean;
  active: boolean;
  open_cases: number;
  invite_status?: string | null;
}

export interface DoctorInvite {
  id: string;
  case_id: string;
  invited_by_name: string;
  age_years: number;
  sex: string;
  status: string;
  created_at: string;
  expires_at?: string | null;
}
