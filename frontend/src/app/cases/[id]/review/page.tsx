"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import TopNav from "@/components/TopNav";
import AudioPlayer from "@/components/AudioPlayer";
import MicButton from "@/components/MicButton";
import WhoFieldTracker from "@/components/WhoFieldTracker";
import InviteDoctorPanel from "@/components/InviteDoctorPanel";
import HandOffWorkerPanel from "@/components/HandOffWorkerPanel";
import WithdrawConsentButton from "@/components/WithdrawConsentButton";
import { useRouter } from "next/navigation";
import { confirmOrCorrectReadback, fetchReadback, getCase } from "@/lib/api";
import { WhoAnswer } from "@/lib/types";

export default function ReadbackReviewPage() {
  const params = useParams<{ id: string }>();
  const caseId = params.id;
  const router = useRouter();

  const [summaryHi, setSummaryHi] = useState("");
  const [audioB64, setAudioB64] = useState<string | null>(null);
  const [langCode, setLangCode] = useState<"ta-IN" | "tanglish" | "en-IN">("ta-IN");
  const [confirmed, setConfirmed] = useState(false);
  const [whoAnswers, setWhoAnswers] = useState<WhoAnswer[]>([]);
  const [busy, setBusy] = useState(false);
  const [signed, setSigned] = useState(false);
  const [sharedWith, setSharedWith] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setBusy(true);
      try {
        const [c, res] = await Promise.all([getCase(caseId), fetchReadback(caseId)]);
        setLangCode(c.language_code || "ta-IN");
        setSigned(c.status === "signed");
        setSharedWith(c.shared_with_username ?? null);
        setSummaryHi(res.summary_hi);
        setAudioB64(res.audio_b64 || null);
        setConfirmed(res.readback_confirmed);
        setWhoAnswers(res.who_answers);
      } finally {
        setBusy(false);
      }
    };
    load();
  }, [caseId]);

  const handleConfirm = async () => {
    setBusy(true);
    try {
      const res = await confirmOrCorrectReadback(caseId, { confirmed: true });
      setConfirmed(res.readback_confirmed);
    } finally {
      setBusy(false);
    }
  };

  const handleCorrection = async (opts: { audioBlob?: Blob; textInput?: string }) => {
    setBusy(true);
    try {
      const res = await confirmOrCorrectReadback(caseId, {
        correctionAudio: opts.audioBlob,
        correctionText: opts.textInput,
      });
      setSummaryHi(res.summary_hi);
      setAudioB64(res.audio_b64 || null);
      setConfirmed(res.readback_confirmed);
      setWhoAnswers(res.who_answers);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen pb-10">
      <TopNav title="Read-Back & Correct" backHref={`/cases/${caseId}/interview`} />

      <div className="space-y-4 px-4 py-4">
        <div className="space-y-2.5 rounded-2xl border border-amber-200 bg-amber-50/70 p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-amber-900">
              Vajah Read-Back
            </span>
            {summaryHi && (
              <AudioPlayer
                textHi={summaryHi}
                audioB64={audioB64}
                lang={langCode === "en-IN" ? "en-IN" : "ta-IN"}
              />
            )}
          </div>
          <p className="text-sm leading-relaxed text-slate-900">
            {summaryHi || "Preparing summary…"}
          </p>
        </div>

        {confirmed ? (
          <div className="space-y-2.5 rounded-2xl border border-emerald-300 bg-emerald-50 p-4 text-center">
            <div className="flex items-center justify-center gap-2 text-sm font-semibold text-emerald-900">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              <span>
                {signed
                  ? "Signed by a doctor — these answers are now locked."
                  : "Confirmed by family — ready for doctor review."}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Link
                href={`/cases/${caseId}/doctor`}
                className="inline-block rounded-xl bg-slate-800 py-2.5 text-xs font-semibold text-white hover:bg-slate-900"
              >
                Doctor Cause Card →
              </Link>
              <Link
                href={`/cases/${caseId}/claims`}
                className="inline-block rounded-xl bg-emerald-700 py-2.5 text-xs font-semibold text-white hover:bg-emerald-800"
              >
                Benefits & Claims →
              </Link>
            </div>
          </div>
        ) : (
          <button
            type="button"
            disabled={busy || !summaryHi}
            onClick={handleConfirm}
            className="w-full rounded-2xl bg-emerald-700 py-3.5 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
          >
            Yes, Everything is Correct / சரி, எல்லாம் சரியாக உள்ளது
          </button>
        )}

        {signed ? (
          <div className="rounded-2xl border border-stone-300 bg-white p-4 text-xs text-slate-700">
            <p className="font-semibold text-slate-900">Answers can no longer be changed.</p>
            <p className="mt-1">
              A doctor has signed this case, so the recorded answers are locked. If something is wrong, please ask the
              doctor to amend the cause of death.
            </p>
          </div>
        ) : (
          <>
            <div className="space-y-2 rounded-2xl border border-stone-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-600">
                Want to correct anything? Speak or type below (e.g. &quot;Kaichal illa&quot; / &quot;No fever&quot;):
              </p>
              <MicButton
                disabled={busy}
                onAudioCaptured={(blob) => handleCorrection({ audioBlob: blob })}
                onTextSubmit={(txt) => handleCorrection({ textInput: txt })}
              />
            </div>

            <InviteDoctorPanel caseId={caseId} />
          </>
        )}

        {confirmed && <HandOffWorkerPanel caseId={caseId} initialSharedWith={sharedWith} />}

        <WhoFieldTracker answers={whoAnswers} />

        <WithdrawConsentButton caseId={caseId} onWithdrawn={() => router.push("/")} className="pt-2 text-center" />
      </div>
    </div>
  );
}
