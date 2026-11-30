import {
  BenefitClaim,
  CaseInvite,
  CaseItem,
  CauseCard,
  CauseSignature,
  ChecklistDoc,
  DoctorInvite,
  DoctorOption,
  HealthStatus,
  InterviewTurnResponse,
  PilotMetrics,
  ReadbackResponse,
  User,
} from "./types";
import { clearOfflineQueue, migrateLegacyQueue } from "./offlineQueue";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

// The short-lived access token lives only in memory. It is never written to localStorage, so a script
// running on the page cannot read and reuse it. A refresh token in an HttpOnly cookie (which scripts also
// cannot read) lets the app quietly get a fresh access token after a reload or when the old one expires.
let accessToken: string | null = null;
let refreshInFlight: Promise<User | null> | null = null;

function getToken(): string | null {
  return accessToken;
}

export function saveAuth(token: string, user: User) {
  accessToken = token;
  if (typeof window === "undefined") return;
  const previous = getStoredUser();
  // Only the (non-secret) profile is kept, to show the right screens quickly.
  localStorage.setItem("vajah_user", JSON.stringify(user));
  localStorage.removeItem("vajah_token"); // tokens used to be stored here; remove any leftover
  // Replies queued offline belong to one person: wipe them if someone else signs in, then move any
  // plain-text queue left by an older version into the encrypted store.
  void (async () => {
    if (previous && previous.id !== user.id) await clearOfflineQueue();
    await migrateLegacyQueue();
  })();
}

export function getStoredUser(): User | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem("vajah_user");
  return raw ? (JSON.parse(raw) as User) : null;
}

export function clearAuth() {
  accessToken = null;
  if (typeof window === "undefined") return;
  localStorage.removeItem("vajah_token");
  localStorage.removeItem("vajah_user");
}

/** Ask the server for a new access token using the refresh cookie. Resolves to the user, or null if signed out. */
export function restoreSession(): Promise<User | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/auth/refresh`, { method: "POST", credentials: "include" });
        if (!res.ok) {
          clearAuth();
          return null;
        }
        const data = (await res.json()) as { access_token: string; user: User };
        saveAuth(data.access_token, data.user);
        return data.user;
      } catch {
        return null; // offline: keep whatever we have
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export async function logout(): Promise<void> {
  try {
    await fetch(`${API_BASE}/api/auth/logout`, { method: "POST", credentials: "include" });
  } catch {
    // offline: still forget the local state below
  }
  clearAuth();
  await clearOfflineQueue(); // an explicit logout removes anything still waiting on this device
}

export async function logoutEverywhere(): Promise<void> {
  try {
    await apiFetch<{ sessions_ended: number }>("/api/auth/logout-all", { method: "POST" });
  } finally {
    clearAuth();
    await clearOfflineQueue();
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isAuthPath = path.startsWith("/api/auth/") && path !== "/api/auth/logout-all";
  // After a page reload there is no token in memory yet: get one from the refresh cookie first.
  if (!getToken() && !isAuthPath) await restoreSession();

  const send = () => {
    const headers = new Headers(init.headers || {});
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    return fetch(`${API_BASE}${path}`, { ...init, headers, credentials: isAuthPath ? "include" : init.credentials });
  };

  let res = await send();
  if (res.status === 401 && !isAuthPath) {
    // The short-lived token expired (or the session ended): try once to get a new one, then retry.
    if (await restoreSession()) res = await send();
  }
  if (res.status === 401 && !isAuthPath) {
    clearAuth();
    if (typeof window !== "undefined" && window.location.pathname !== "/") window.location.assign("/");
    throw new Error("Session expired. Please sign in again.");
  }
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const parsed = await res.json();
      if (parsed?.detail) msg = String(parsed.detail);
    } catch {
      const txt = await res.text();
      if (txt) msg = txt;
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function login(username: string, password: string) {
  const data = await apiFetch<{ access_token: string; user: User }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  saveAuth(data.access_token, data.user);
  return data;
}

export async function signup(payload: {
  username: string;
  password: string;
  role: "user" | "asha" | "doctor";
  full_name: string;
  district?: string;
  email?: string;
  professional_id?: string;
  invite_code?: string;
}) {
  const data = await apiFetch<{ access_token: string; user: User }>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  saveAuth(data.access_token, data.user);
  return data;
}

export function listCases(): Promise<CaseItem[]> {
  return apiFetch<CaseItem[]>("/api/cases");
}

export function getPilotMetrics(): Promise<PilotMetrics> {
  return apiFetch<PilotMetrics>("/api/cases/metrics/summary");
}

export async function getHealthStatus(): Promise<HealthStatus | null> {
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    if (!res.ok) return null;
    return (await res.json()) as HealthStatus;
  } catch {
    return null;
  }
}

export function createCase(payload: {
  entry_mode: "asha" | "family";
  language_code: "ta-IN" | "tanglish" | "en-IN";
  deceased_name?: string;
  age_years: number;
  sex: "female" | "male" | "other";
  respondent_relation: string;
  respondent_present_at_death: boolean;
}): Promise<CaseItem> {
  return apiFetch<CaseItem>("/api/cases", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getCase(caseId: string): Promise<CaseItem> {
  return apiFetch<CaseItem>(`/api/cases/${caseId}`);
}

export function updateCaseStatus(caseId: string, status: "in_progress" | "paused" | "stopped") {
  return apiFetch<CaseItem>(`/api/cases/${caseId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

export function purgeCaseAudio(caseId: string): Promise<{ case_id: string; deleted_files: number }> {
  return apiFetch<{ case_id: string; deleted_files: number }>(`/api/cases/${caseId}/audio`, {
    method: "DELETE",
  });
}

export function startInterview(caseId: string): Promise<InterviewTurnResponse> {
  return apiFetch<InterviewTurnResponse>(`/api/interview/${caseId}/start`, {
    method: "POST",
  });
}

export function sendInterviewTurn(
  caseId: string,
  params: {
    audioBlob?: Blob;
    textInput?: string;
    currentQuestionId?: string | null;
    silenceDetected?: boolean;
  }
): Promise<InterviewTurnResponse> {
  const form = new FormData();
  if (params.audioBlob) form.append("audio_file", params.audioBlob, "recording.webm");
  if (params.textInput) form.append("text_input", params.textInput);
  if (params.currentQuestionId) form.append("current_question_id", params.currentQuestionId);
  if (params.silenceDetected) form.append("silence_detected", "true");

  return apiFetch<InterviewTurnResponse>(`/api/interview/${caseId}/turn`, {
    method: "POST",
    body: form,
  });
}

export function fetchReadback(caseId: string): Promise<ReadbackResponse> {
  return apiFetch<ReadbackResponse>(`/api/cases/${caseId}/readback`, {
    method: "POST",
  });
}

export function confirmOrCorrectReadback(
  caseId: string,
  params: { confirmed?: boolean; correctionText?: string; correctionAudio?: Blob }
): Promise<ReadbackResponse> {
  const form = new FormData();
  if (params.confirmed) form.append("confirmed", "true");
  if (params.correctionText) form.append("correction_text", params.correctionText);
  if (params.correctionAudio) form.append("correction_audio", params.correctionAudio, "correction.webm");
  return apiFetch<ReadbackResponse>(`/api/cases/${caseId}/readback/confirm`, {
    method: "POST",
    body: form,
  });
}

export function computeCauseCard(caseId: string): Promise<CauseCard> {
  return apiFetch<CauseCard>(`/api/cases/${caseId}/cause/compute`, {
    method: "POST",
  });
}

export function getCauseCard(caseId: string): Promise<CauseCard> {
  return apiFetch<CauseCard>(`/api/cases/${caseId}/cause`);
}

export function signCauseCard(
  caseId: string,
  payload: { final_cause: string; final_icd10: string; doctor_override_note?: string }
): Promise<CauseCard> {
  return apiFetch<CauseCard>(`/api/cases/${caseId}/cause/sign`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listClaims(caseId: string): Promise<BenefitClaim[]> {
  return apiFetch<BenefitClaim[]>(`/api/claims/${caseId}`);
}

export function assessClaims(
  caseId: string,
  payload: {
    is_main_earner: boolean;
    has_bpl_card: boolean;
    has_pmjjby: boolean;
    has_pmsby: boolean;
    has_widow: boolean;
    bank_name?: string;
  }
): Promise<BenefitClaim[]> {
  return apiFetch<BenefitClaim[]>(`/api/claims/${caseId}/assess`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function assessClaimsVoice(
  caseId: string,
  params: { audioBlob?: Blob; textInput?: string }
): Promise<BenefitClaim[]> {
  const form = new FormData();
  if (params.audioBlob) form.append("audio_file", params.audioBlob, "benefits.webm");
  if (params.textInput) form.append("text_input", params.textInput);
  return apiFetch<BenefitClaim[]>(`/api/claims/${caseId}/assess-voice`, {
    method: "POST",
    body: form,
  });
}

export function updateClaim(
  claimId: string,
  payload: {
    claim_status?: "drafted" | "submitted" | "paid";
    required_docs?: ChecklistDoc[];
    prefilled_form?: Record<string, unknown>;
  }
): Promise<BenefitClaim> {
  return apiFetch<BenefitClaim>(`/api/claims/${claimId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function transcribeAudioFile(
  blob: Blob,
  languageCode = "ta-IN"
): Promise<{ transcript: string; provider: string }> {
  const form = new FormData();
  form.append("audio_file", blob, "answer.webm");
  form.append("language_code", languageCode);
  return apiFetch<{ transcript: string; provider: string }>("/api/claims/transcribe", {
    method: "POST",
    body: form,
  });
}

export function inviteDoctor(caseId: string, doctorUsername: string): Promise<CaseInvite> {
  return apiFetch<CaseInvite>(`/api/cases/${caseId}/invites`, {
    method: "POST",
    body: JSON.stringify({ doctor_username: doctorUsername }),
  });
}

export function listCaseInvites(caseId: string): Promise<CaseInvite[]> {
  return apiFetch<CaseInvite[]>(`/api/cases/${caseId}/invites`);
}

export function revokeInvite(caseId: string, inviteId: string): Promise<CaseInvite> {
  return apiFetch<CaseInvite>(`/api/cases/${caseId}/invites/${inviteId}`, { method: "DELETE" });
}

export function listMyInvites(): Promise<DoctorInvite[]> {
  return apiFetch<DoctorInvite[]>("/api/invites");
}

export function respondToInvite(inviteId: string, action: "accept" | "decline"): Promise<DoctorInvite> {
  return apiFetch<DoctorInvite>(`/api/invites/${inviteId}/${action}`, { method: "POST" });
}

export function listDoctorOptions(caseId: string): Promise<DoctorOption[]> {
  return apiFetch<DoctorOption[]>(`/api/cases/${caseId}/doctors`);
}

export function autoAssignDoctor(caseId: string): Promise<CaseInvite> {
  return apiFetch<CaseInvite>(`/api/cases/${caseId}/invites/auto`, { method: "POST" });
}

export function amendCause(
  caseId: string,
  payload: { final_cause: string; final_icd10: string; amendment_reason: string; doctor_override_note?: string }
): Promise<CauseCard> {
  return apiFetch<CauseCard>(`/api/cases/${caseId}/cause/amend`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getCauseHistory(caseId: string): Promise<CauseSignature[]> {
  return apiFetch<CauseSignature[]>(`/api/cases/${caseId}/cause/history`);
}

export function withdrawConsent(caseId: string): Promise<CaseItem> {
  return apiFetch<CaseItem>(`/api/cases/${caseId}/consent/withdraw`, { method: "POST" });
}

export function eraseCase(caseId: string): Promise<{ case_id: string; erased: boolean; deleted_files: number }> {
  return apiFetch<{ case_id: string; erased: boolean; deleted_files: number }>(`/api/cases/${caseId}`, {
    method: "DELETE",
  });
}

export function shareCase(caseId: string, username: string): Promise<CaseItem> {
  return apiFetch<CaseItem>(`/api/cases/${caseId}/share`, {
    method: "POST",
    body: JSON.stringify({ username }),
  });
}

export function unshareCase(caseId: string): Promise<CaseItem> {
  return apiFetch<CaseItem>(`/api/cases/${caseId}/share`, {
    method: "DELETE",
  });
}

export function speakClaimsPrompt(
  text: string,
  languageCode = "ta-IN"
): Promise<{ audio_b64?: string | null; mime_type: string }> {
  const form = new FormData();
  form.append("text", text);
  form.append("language_code", languageCode);
  return apiFetch<{ audio_b64?: string | null; mime_type: string }>("/api/claims/speak", {
    method: "POST",
    body: form,
  });
}

/** A voice call starts with only the language; the rest is asked in the conversation, after consent. */
export function createCallCase(language_code: "ta-IN" | "tanglish" | "en-IN"): Promise<CaseItem> {
  return apiFetch<CaseItem>("/api/cases/call", { method: "POST", body: JSON.stringify({ language_code }) });
}
