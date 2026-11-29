"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Stethoscope,
  Download,
  ShieldCheck,
  User,
  ArrowRight,
} from "lucide-react";
import TopNav from "@/components/TopNav";
import CauseCandidateItem from "@/components/CauseCandidateItem";
import CauseHistoryPanel from "@/components/CauseHistoryPanel";
import {
  amendCause,
  computeCauseCard,
  getCase,
  getCauseCard,
  getCauseHistory,
  getStoredUser,
  signCauseCard,
} from "@/lib/api";
import { CaseItem, CauseCard, CauseSignature, User as AppUser } from "@/lib/types";

export default function DoctorCauseCardPage() {
  const params = useParams<{ id: string }>();
  const caseId = params.id;

  const [caseItem, setCaseItem] = useState<CaseItem | null>(null);
  const [card, setCard] = useState<CauseCard | null>(null);
  const [history, setHistory] = useState<CauseSignature[]>([]);
  const [overrideCause, setOverrideCause] = useState("");
  const [overrideIcd, setOverrideIcd] = useState("");
  const [overrideNote, setOverrideNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Read the stored user after mount (not during render) so server and browser markup match.
  const [user, setUser] = useState<AppUser | null>(null);
  useEffect(() => {
    setUser(getStoredUser());
  }, []);

  useEffect(() => {
    const load = async () => {
      setBusy(true);
      try {
        const c = await getCase(caseId);
        setCaseItem(c);
        try {
          const existing = await getCauseCard(caseId);
          setCard(existing);
          if (existing.signed_at) setHistory(await getCauseHistory(caseId).catch(() => []));
        } catch {
          const computed = await computeCauseCard(caseId);
          setCard(computed);
        }
      } finally {
        setBusy(false);
      }
    };
    load();
  }, [caseId]);

  const handleSign = async (cause: string, icd10: string, note?: string) => {
    setError("");
    setBusy(true);
    try {
      const signed = await signCauseCard(caseId, {
        final_cause: cause,
        final_icd10: icd10,
        doctor_override_note: note,
      });
      setCard(signed);
      setHistory(await getCauseHistory(caseId).catch(() => []));
      setCaseItem(await getCase(caseId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign cause");
    } finally {
      setBusy(false);
    }
  };

  const handleAmend = async (payload: { final_cause: string; final_icd10: string; amendment_reason: string }) => {
    const amended = await amendCause(caseId, payload);
    setCard(amended);
    setHistory(await getCauseHistory(caseId).catch(() => []));
    setCaseItem(await getCase(caseId));
  };

  const handleRecompute = async () => {
    setBusy(true);
    try {
      const computed = await computeCauseCard(caseId);
      setCard(computed);
    } finally {
      setBusy(false);
    }
  };

  const handlePrintPdf = () => {
    window.print();
  };

  const answeredAnswers = caseItem?.who_answers.filter((w) => w.status === "answered") || [];
  const readbackDone = caseItem?.readback_confirmed === true;
  const canSign = caseItem?.status === "ready_for_review" && readbackDone;

  return (
    <div className="min-h-screen pb-12 bg-stone-50/50">
      <div className="no-print">
        <TopNav title="Doctor Cause Card" backHref="/" />
      </div>

      <div className="mx-auto max-w-2xl space-y-4 px-4 py-4 print:p-0 print:max-w-none">
        {/* Top Header Card */}
        <div className="flex items-center justify-between no-print rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
          <div>
            <h1 className="text-base font-bold text-slate-900">
              Doctor Clinical Cause Review
            </h1>
            <p className="text-xs text-slate-500">
              WHO 2022 screening form · decision support for the physician
            </p>
          </div>
          <button
            onClick={handlePrintPdf}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-black transition shadow-xs"
          >
            <Download className="h-4 w-4" />
            <span>Download PDF</span>
          </button>
        </div>

        {/* Case Demographics Card */}
        {caseItem && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-3 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <User className="h-5 w-5 text-emerald-700" />
                <h2 className="font-bold text-slate-900">
                  {caseItem.deceased_name || "Family Case"} ({caseItem.age_years}y, {caseItem.sex})
                </h2>
              </div>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 uppercase">
                {caseItem.status}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs text-slate-600 border-t border-stone-100 pt-2.5">
              <p>• <b>Relation:</b> {caseItem.respondent_relation}</p>
              <p>• <b>Language:</b> {caseItem.language_code}</p>
              <p>• <b>Present at death:</b> {caseItem.respondent_present_at_death ? "Yes" : "No"}</p>
              <p>• <b>Consent:</b> {caseItem.consent_status === "given" ? `Given${caseItem.consent_method ? ` (${caseItem.consent_method})` : ""}` : caseItem.consent_status}</p>
            </div>

            {/* WHO Answered Symptoms in vertical bullet points */}
            <div className="border-t border-stone-100 pt-2.5">
              <p className="text-xs font-bold text-slate-700 mb-1.5 uppercase tracking-wide">
                Reported Symptoms & Timeline (WHO Verbal Autopsy)
              </p>
              <div className="space-y-1 text-xs">
                {answeredAnswers.length === 0 ? (
                  <p className="text-slate-400">No answered symptoms recorded.</p>
                ) : (
                  answeredAnswers.map((w) => (
                    <div key={w.who_question_id} className="flex items-start gap-2">
                      <span className="text-emerald-700 font-bold">•</span>
                      <span className="font-semibold text-slate-900">{w.question_label}:</span>
                      <span className="text-slate-700">{w.normalized_value}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {user?.role === "doctor" && card && !card.signed_at && caseItem && !canSign && (
          <div className="no-print rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950">
            <p className="font-semibold">Signing is locked: this case is not ready for review yet.</p>
            <p className="mt-1">
              Current status: <b>{caseItem.status}</b>
              {caseItem.status === "ready_for_review" && !readbackDone
                ? ". The interview is finished, but the family has not yet confirmed the read-back summary."
                : ". The interview must be finished and the family must confirm the read-back before a cause of death can be signed."}{" "}
              You can still read the draft below.
            </p>
          </div>
        )}

        {/* Signed Status Banner */}
        {card?.signed_at && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-400 bg-emerald-50 p-4 text-xs text-emerald-950 shadow-xs">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" />
            <div>
              <p className="text-sm font-bold">
                Signed: {card.final_cause} ({card.final_icd10})
              </p>
              {card.doctor_override_note && (
                <p className="mt-1 text-emerald-800">Note: {card.doctor_override_note}</p>
              )}
              <p className="mt-1 text-[11px] text-emerald-700">
                {history.length > 1 ? `Last amended by ${history[history.length - 1].signed_by_name} (v${history.length})` : `Signed by ${history[0]?.signed_by_name || "a doctor"}`}
              </p>
            </div>
          </div>
        )}

        {card?.signed_at && card.answers_intact === false && (
          <div className="no-print flex items-start gap-2.5 rounded-2xl border border-rose-400 bg-rose-50 p-4 text-xs text-rose-950 shadow-xs">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" />
            <div>
              <p className="text-sm font-bold">The recorded answers differ from what was signed.</p>
              <p className="mt-1">
                Answers are locked once a doctor signs, so this should not happen. Treat the signed cause with caution
                and report it to an administrator.
              </p>
            </div>
          </div>
        )}

        {card?.signed_at && history.length > 0 && (
          <CauseHistoryPanel
            history={history}
            canAmend={user?.role === "doctor"}
            onAmend={handleAmend}
          />
        )}

        {/* How much the answers can support: be upfront about data quality and what this tool is */}
        {card?.evidence && (
          <div
            className={`no-print rounded-2xl border p-4 text-xs shadow-xs ${
              card.evidence.level === "insufficient"
                ? "border-rose-300 bg-rose-50 text-rose-950"
                : card.evidence.level === "limited"
                ? "border-amber-300 bg-amber-50 text-amber-950"
                : "border-stone-200 bg-white text-slate-800"
            }`}
          >
            <p className="font-semibold">
              {card.evidence.level === "insufficient"
                ? "Not enough information to suggest a cause"
                : card.evidence.level === "limited"
                ? "Limited information — treat suggestions with extra caution"
                : "Screening suggestions (decision support only)"}
            </p>
            <p className="mt-1">{card.evidence.note}</p>
            <p className="mt-1 text-[11px] opacity-80">
              Answered {card.evidence.answered} of {card.evidence.asked} questions · Reported {card.evidence.reported} ·
              Denied {card.evidence.denied} · Don&apos;t know {card.evidence.unknown}. {card.evidence.coverage}. A physician
              makes the decision.
            </p>
          </div>
        )}

        {/* Disagreement Warning */}
        {card?.disagreement_flag && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950 shadow-xs">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <div>
              <p className="font-semibold">The two sources disagree</p>
              <p className="text-slate-600">The screening rules and the AI suggest different leading causes. Please check the family&apos;s own words before signing.</p>
            </div>
          </div>
        )}

        {/* Top 3 Probable Causes (InterVA5) */}
        {card && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-2.5 shadow-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                <Stethoscope className="h-4 w-4 text-emerald-700" />
                {card.engine_mode === "openva_r"
                  ? "InterVA5 (partial questionnaire)"
                  : card.engine_mode === "insufficient"
                  ? "Screening rules — no suggestion"
                  : "Screening rules (not a validated model)"}
              </span>
              {!card.signed_at && (
                <button
                  type="button"
                  onClick={handleRecompute}
                  disabled={busy}
                  className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-slate-900"
                >
                  <RefreshCw className="h-3 w-3" /> Recompute
                </button>
              )}
            </div>
            <div className="space-y-2">
              {card.interva_top3.map((c, idx) => (
                <div key={idx} className="flex items-center justify-between rounded-xl border border-stone-200 bg-stone-50 p-3 text-xs">
                  <CauseCandidateItem c={c} />
                  {user?.role === "doctor" && !card.signed_at && (
                    <button
                      type="button"
                      disabled={busy || !canSign}
                      onClick={() => handleSign(c.cause, c.icd10)}
                      className="rounded-lg bg-emerald-700 px-3 py-1.5 font-semibold text-white hover:bg-emerald-800 transition disabled:opacity-40"
                    >
                      Sign
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Top 3 Clinical Causes (Gemini) */}
        {card && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-2.5 shadow-xs">
            <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
              <ShieldCheck className="h-4 w-4 text-purple-700" />
              AI suggestions (Gemini, not validated)
            </span>
            {card.gemini_top3.length === 0 && (
              <p className="rounded-xl bg-stone-50 p-3 text-xs text-slate-600">
                {card.ai_status === "skipped"
                  ? "Not requested: there was not enough information to ask the AI."
                  : card.ai_status === "no_suggestion"
                  ? "The AI did not find a cause supported by the answers."
                  : "The AI second opinion is not available (not configured or temporarily failing). The suggestions above come from the screening rules alone."}
              </p>
            )}
            <div className="space-y-2">
              {card.gemini_top3.map((c, idx) => (
                <div key={idx} className="flex items-center justify-between rounded-xl border border-stone-200 bg-stone-50 p-3 text-xs">
                  <CauseCandidateItem c={c} />
                  {user?.role === "doctor" && !card.signed_at && (
                    <button
                      type="button"
                      disabled={busy || !canSign}
                      onClick={() => handleSign(c.cause, c.icd10)}
                      className="shrink-0 rounded-lg bg-slate-800 px-3 py-1.5 font-semibold text-white hover:bg-slate-900 transition disabled:opacity-40"
                    >
                      Sign
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Transcript Evidence Quotes in clean vertical bullets */}
        {card?.evidence_lines && card.evidence_lines.length > 0 && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-2 shadow-xs">
            <p className="text-xs font-bold text-slate-700 uppercase tracking-wide">
              Family Spoken Evidence (Interview Transcripts)
            </p>
            <div className="space-y-2">
              {card.evidence_lines.map((ev, i) => (
                <div key={i} className="rounded-xl border border-stone-200 bg-stone-50 p-3 text-xs space-y-1">
                  <p className="italic text-slate-800">&ldquo;{ev.quote}&rdquo;</p>
                  <p className="text-[11px] font-semibold text-emerald-800">Supports: {ev.supports}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Custom Override */}
        {user?.role === "doctor" && !card?.signed_at && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-2.5 shadow-xs">
            <p className="text-xs font-bold uppercase tracking-wide text-slate-700">
              Manual Physician Override
            </p>
            <div className="grid grid-cols-2 gap-2">
              <input
                value={overrideCause}
                onChange={(e) => setOverrideCause(e.target.value)}
                placeholder="Custom Cause of Death"
                className="rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
              />
              <input
                value={overrideIcd}
                onChange={(e) => setOverrideIcd(e.target.value)}
                placeholder="ICD-10 (e.g. I21)"
                className="rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
              />
            </div>
            <input
              value={overrideNote}
              onChange={(e) => setOverrideNote(e.target.value)}
              placeholder="Clinical note or observations (optional)..."
              className="w-full rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
            />
            {error && <p className="text-xs text-rose-600">{error}</p>}
            <button
              type="button"
              disabled={busy || !canSign || !overrideCause.trim() || !overrideIcd.trim()}
              onClick={() => handleSign(overrideCause.trim(), overrideIcd.trim(), overrideNote.trim() || undefined)}
              className="w-full rounded-xl bg-slate-900 py-2.5 text-xs font-semibold text-white hover:bg-black disabled:opacity-40 transition"
            >
              Sign with Custom Cause
            </button>
          </div>
        )}

        {/* Bottom Link to Benefits */}
        <div className="no-print pt-2 text-center">
          <Link
            href={`/cases/${caseId}/claims`}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-800 hover:underline"
          >
            <span>Proceed to Welfare Benefits & Claims Pre-fills</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    </div>
  );
}
