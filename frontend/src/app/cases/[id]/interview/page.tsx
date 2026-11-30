"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { WifiOff, RefreshCw } from "lucide-react";
import TopNav from "@/components/TopNav";
import MicButton from "@/components/MicButton";
import WhoFieldTracker from "@/components/WhoFieldTracker";
import AudioPlayer from "@/components/AudioPlayer";
import WithdrawConsentButton from "@/components/WithdrawConsentButton";
import { getCase, sendInterviewTurn, startInterview, updateCaseStatus } from "@/lib/api";
import {
  OfflineStorageUnavailable,
  countQueuedTurns,
  enqueueOfflineTurn,
  getQueuedTurns,
  purgeQueuedTurnsForCase,
  readQueuedTurn,
  removeQueuedTurn,
} from "@/lib/offlineQueue";
import { WhoAnswer } from "@/lib/types";

interface ChatLine {
  speaker: "vajah" | "family";
  text: string;
  provider?: string;
}

export default function LiveInterviewPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const caseId = params.id;

  const [whoAnswers, setWhoAnswers] = useState<WhoAnswer[]>([]);
  const [langCode, setLangCode] = useState<"ta-IN" | "tanglish" | "en-IN">("ta-IN");
  const [messages, setMessages] = useState<ChatLine[]>([]);
  const [currentQuestionId, setCurrentQuestionId] = useState<string | null>(null);
  const [vajahAudioB64, setVajahAudioB64] = useState<string | null>(null);
  const [latestVajahText, setLatestVajahText] = useState("");
  const [busy, setBusy] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [paused, setPaused] = useState(false);
  const [deathOverOneYear, setDeathOverOneYear] = useState(false);
  const [sensitivityFlag, setSensitivityFlag] = useState("none");
  const [queuedCount, setQueuedCount] = useState(0);
  const [showStopConfirm, setShowStopConfirm] = useState(false);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const [ended, setEnded] = useState<"declined" | "withdrawn" | null>(null);
  const [offlineError, setOfflineError] = useState("");

  const refreshQueuedCount = useCallback(async () => {
    setQueuedCount(await countQueuedTurns(caseId));
  }, [caseId]);

  const syncOfflineQueue = useCallback(async () => {
    const pending = await getQueuedTurns(caseId);
    if (pending.length === 0) return;
    setBusy(true);
    try {
      for (const info of pending) {
        const item = await readQueuedTurn(info.id); // decrypted only now, just before sending
        if (!item) continue;
        const res = await sendInterviewTurn(caseId, {
          audioBlob: item.audioBlob,
          textInput: item.textInput,
          currentQuestionId: item.currentQuestionId,
        });
        await removeQueuedTurn(item.id);
        setWhoAnswers(res.who_answers);
        setCurrentQuestionId(res.next_who_question_id || null);
        setLatestVajahText(res.vajah_text_hi);
        setVajahAudioB64(res.vajah_audio_b64 || null);
        setCompleted(res.completed);
        setMessages((prev) => [
          ...prev,
          ...(res.transcript_text
            ? [{ speaker: "family" as const, text: res.transcript_text, provider: res.stt_provider }]
            : []),
          { speaker: "vajah" as const, text: res.vajah_text_hi },
        ]);
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : "";
      if (/consent was (declined|withdrawn)/i.test(message)) {
        await purgeQueuedTurnsForCase(caseId); // nothing may be sent or kept once consent is gone
        setEnded(/withdrawn/i.test(message) ? "withdrawn" : "declined");
      }
    } finally {
      await refreshQueuedCount();
      setBusy(false);
    }
  }, [caseId, refreshQueuedCount]);

  useEffect(() => {
    refreshQueuedCount();
    const onOnline = () => {
      syncOfflineQueue();
    };
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, [caseId, syncOfflineQueue, refreshQueuedCount]);

  useEffect(() => {
    const init = async () => {
      setBusy(true);
      try {
        const c = await getCase(caseId);
        setWhoAnswers(c.who_answers);
        setLangCode(c.language_code || "ta-IN");
        setPaused(c.status === "paused");
        setDeathOverOneYear(Boolean(c.death_over_one_year));
        setSensitivityFlag(c.sensitivity_flag || "none");
        setCompleted(c.status === "ready_for_review" || c.status === "signed");
        if (c.consent_status === "declined" || c.consent_status === "withdrawn") {
          setEnded(c.consent_status);
        }
        if (c.turns.length > 0) {
          setMessages(
            c.turns.map((t) => ({
              speaker: t.speaker as "vajah" | "family",
              text: (t.speaker === "vajah" ? t.prompt_text_hi : t.transcript_text) || "",
              provider: t.stt_provider || undefined,
            }))
          );
          const lastVajah = [...c.turns].reverse().find((t) => t.speaker === "vajah");
          if (lastVajah) {
            setCurrentQuestionId(lastVajah.who_question_id || null);
            setLatestVajahText(lastVajah.prompt_text_hi || "");
          }
        } else {
          const started = await startInterview(caseId);
          setWhoAnswers(started.who_answers);
          setCurrentQuestionId(started.next_who_question_id || null);
          setLatestVajahText(started.vajah_text_hi);
          setVajahAudioB64(started.vajah_audio_b64 || null);
          setMessages([{ speaker: "vajah", text: started.vajah_text_hi }]);
        }
      } finally {
        setBusy(false);
      }
    };
    init();
  }, [caseId]);

  const handleTurn = async (opts: { audioBlob?: Blob; textInput?: string; silenceDetected?: boolean }) => {
    setBusy(true);
    try {
      const res = await sendInterviewTurn(caseId, {
        ...opts,
        currentQuestionId,
      });
      setWhoAnswers(res.who_answers);
      setCurrentQuestionId(res.next_who_question_id || null);
      setLatestVajahText(res.vajah_text_hi);
      setVajahAudioB64(res.vajah_audio_b64 || null);
      setCompleted(res.completed);
      if (res.status === "stopped") setEnded("declined");
      setPaused(res.paused_for_care);
      setSensitivityFlag(res.sensitivity_flag || "none");
      if (res.death_over_one_year) setDeathOverOneYear(true);

      setMessages((prev) => {
        const next = [...prev];
        const spokenText = opts.textInput || res.transcript_text;
        if (spokenText) {
          next.push({ speaker: "family", text: spokenText, provider: opts.textInput ? "voice" : res.stt_provider });
        }
        next.push({ speaker: "vajah", text: res.vajah_text_hi });
        return next;
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "";
      if (/consent was (declined|withdrawn)/i.test(message)) {
        await purgeQueuedTurnsForCase(caseId);
        setEnded(/withdrawn/i.test(message) ? "withdrawn" : "declined");
      } else if (!opts.silenceDetected) {
        try {
          await enqueueOfflineTurn({
            caseId,
            currentQuestionId,
            textInput: opts.textInput,
            audioBlob: opts.audioBlob,
          });
          setOfflineError("");
          await refreshQueuedCount();
        } catch (queueErr) {
          // Never fall back to storing the reply unencrypted.
          setOfflineError(
            queueErr instanceof OfflineStorageUnavailable
              ? "No connection, and this device cannot store replies securely offline. Please reconnect and say it again."
              : "Could not send or save that reply. Please try again."
          );
        }
      }
    } finally {
      setBusy(false);
    }
  };

  // Keep the newest message in view as the conversation grows.
  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const handlePause = async () => {
    await updateCaseStatus(caseId, "paused");
    setPaused(true);
    setShowStopConfirm(true);
  };

  const handleWithdrawn = () => {
    router.push("/");
  };

  return (
    <div className="flex min-h-screen flex-col pb-6">
      <TopNav title="Live Interview · உரையாடல்" backHref="/" showPause={!completed && !ended} onPause={handlePause} />

      <div className="flex-1 space-y-4 px-4 py-4">
        <WhoFieldTracker answers={whoAnswers} />

        {(sensitivityFlag !== "none" || deathOverOneYear) && (
          <div className="flex flex-wrap gap-1.5 text-[11px]">
            {sensitivityFlag !== "none" && (
              <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 font-medium text-rose-800">
                Sensitive Care Mode ({sensitivityFlag})
              </span>
            )}
            {deathOverOneYear && (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-medium text-amber-900">
                Over 1 year ago — approximate recall is okay
              </span>
            )}
          </div>
        )}

        {offlineError && (
          <div className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs text-rose-900">{offlineError}</div>
        )}

        {queuedCount > 0 && (
          <div className="flex items-center justify-between rounded-2xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
            <span className="flex items-center gap-1.5">
              <WifiOff className="h-4 w-4 shrink-0" />
              {queuedCount} {queuedCount === 1 ? "reply" : "replies"} saved offline — will sync automatically when online.
            </span>
            <button
              type="button"
              onClick={syncOfflineQueue}
              disabled={busy}
              className="inline-flex items-center gap-1 rounded-lg bg-amber-800 px-2.5 py-1 font-semibold text-white"
            >
              <RefreshCw className="h-3 w-3" /> Sync
            </button>
          </div>
        )}

        {(paused || showStopConfirm) && (
          <div className="space-y-2.5 rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
            <p>Conversation paused gently. You can resume anytime, or withdraw consent, which stops everything and deletes the recorded audio.</p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={async () => {
                  await updateCaseStatus(caseId, "in_progress");
                  setPaused(false);
                  setShowStopConfirm(false);
                }}
                className="rounded-xl bg-emerald-700 px-3 py-1.5 font-semibold text-white"
              >
                Resume Interview
              </button>
              <WithdrawConsentButton
                caseId={caseId}
                canErase={!completed}
                onWithdrawn={handleWithdrawn}
                onErased={handleWithdrawn}
              />
            </div>
          </div>
        )}

        <div className="space-y-2.5 rounded-2xl border border-stone-200 bg-white p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Live Transcript
            </span>
            {latestVajahText && (
              <AudioPlayer
                textHi={latestVajahText}
                audioB64={vajahAudioB64}
                lang={langCode === "en-IN" ? "en-IN" : "ta-IN"}
              />
            )}
          </div>

          <div ref={transcriptRef} className="max-h-64 space-y-2 overflow-y-auto pr-1">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`rounded-xl px-3 py-2 text-sm leading-relaxed ${
                  m.speaker === "vajah"
                    ? "bg-stone-100 text-slate-900"
                    : "ml-6 border border-emerald-200 bg-emerald-50 text-emerald-950"
                }`}
              >
                <div className="mb-0.5 text-[10px] font-semibold uppercase text-slate-500">
                  {m.speaker === "vajah" ? "Vajah" : `Family (${m.provider || "voice"})`}
                </div>
                {m.text}
              </div>
            ))}
          </div>
        </div>

        {ended ? (
          <div className="space-y-3 rounded-2xl border border-stone-300 bg-white p-4 text-center">
            <p className="text-sm font-medium text-slate-900">
              {ended === "withdrawn"
                ? "Consent was withdrawn. The conversation has stopped and the audio was deleted."
                : "Consent was not given. Nothing further will be recorded."}
            </p>
            <Link
              href="/"
              className="inline-block w-full rounded-xl bg-slate-800 py-3 text-sm font-semibold text-white hover:bg-slate-900"
            >
              Back to home
            </Link>
          </div>
        ) : completed ? (
          <div className="space-y-3 rounded-2xl border border-emerald-300 bg-emerald-50 p-4 text-center">
            <p className="text-sm font-medium text-emerald-950">
              All interview questions are complete.
            </p>
            <Link
              href={`/cases/${caseId}/review`}
              className="inline-block w-full rounded-xl bg-emerald-700 py-3 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Next: Read-Back & Correct →
            </Link>
          </div>
        ) : (
          <div className="rounded-2xl border border-stone-200 bg-white p-4">
            <MicButton
              disabled={busy}
              onAudioCaptured={(blob) => handleTurn({ audioBlob: blob })}
              onTextSubmit={(txt) => handleTurn({ textInput: txt })}
              onSilenceDetected={() => handleTurn({ silenceDetected: true })}
            />
          </div>
        )}
      </div>
    </div>
  );
}
