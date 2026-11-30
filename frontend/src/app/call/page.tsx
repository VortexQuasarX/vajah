"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, Keyboard, Loader2, Mic, Pause, PhoneCall, PhoneOff, Play, RotateCcw, Send, Volume2 } from "lucide-react";
import WithdrawConsentButton from "@/components/WithdrawConsentButton";
import { createCallCase, getHealthStatus, sendInterviewTurn, startInterview } from "@/lib/api";
import { InterviewTurnResponse } from "@/lib/types";
import { useCallAudio } from "@/lib/useCallAudio";

type Lang = "ta-IN" | "tanglish" | "en-IN";
type Activity = "connecting" | "speaking" | "listening" | "thinking" | "paused" | "problem";

const LANGUAGES: { code: Lang; label: string }[] = [
  { code: "ta-IN", label: "தமிழ்" },
  { code: "tanglish", label: "Tanglish" },
  { code: "en-IN", label: "English" },
];

const STEPS = [
  { stage: "consent", label: "Consent" },
  { stage: "about", label: "About them" },
  { stage: "questions", label: "Health" },
  { stage: "summary", label: "Summary" },
  { stage: "doctor", label: "Doctor" },
];

const STATUS: Record<Activity, string> = {
  connecting: "Connecting…",
  speaking: "Vajah is speaking",
  listening: "Your turn. Just speak",
  thinking: "One moment…",
  paused: "Paused. Take your time",
  problem: "Connection problem",
};

export default function CallPage() {
  const [language, setLanguage] = useState<Lang>("ta-IN");
  const [inCall, setInCall] = useState(false);
  const [over, setOver] = useState<null | "finished" | "left">(null);
  const [activity, setActivity] = useState<Activity>("connecting");
  const [caption, setCaption] = useState("");
  const [heard, setHeard] = useState("");
  const [stage, setStage] = useState("consent");
  const [healthDone, setHealthDone] = useState({ done: 0, total: 0 });
  const [hasMic, setHasMic] = useState(true);
  const [noVoice, setNoVoice] = useState(false);
  const [speechKeyMissing, setSpeechKeyMissing] = useState(false);
  const canTranscribe = useRef(true);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [showTranscript, setShowTranscript] = useState(false);
  const [lines, setLines] = useState<{ who: "Vajah" | "You"; text: string }[]>([]);
  const [error, setError] = useState("");
  const [level, setLevel] = useState(0);
  const [caseId, setCaseId] = useState("");

  const audio = useCallAudio(setLevel);
  const generation = useRef(0); // every new action cancels whatever was still in flight
  const questionId = useRef<string | null>(null);
  const question = useRef<{ text: string; audio?: string | null }>({ text: "" });
  const quietTurns = useRef(0);
  const retry = useRef<null | (() => void)>(null);
  const micAvailable = useRef(true);
  const caseRef = useRef("");

  useEffect(() => {
    const saved = localStorage.getItem("vajah_lang");
    if (saved === "ta-IN" || saved === "tanglish" || saved === "en-IN") setLanguage(saved);
    void getHealthStatus().then((health) => {
      if (!health) return; // unknown: say nothing rather than guess
      const c = health.capabilities;
      const missing = !(c.elevenlabs_voice || c.sarvam_voice || c.gemini_nlu);
      setSpeechKeyMissing(missing);
      canTranscribe.current = !missing || c.whisper_fallback;
    });
    return () => {
      generation.current += 1;
    };
  }, []);

  // ---- the conversation loop: speak -> listen -> send -> speak ... --------------------------------------
  const listenForAnswer = useCallback(async (mine: number) => {
    if (!micAvailable.current) {
      setActivity("listening");
      setTyping(true);
      return;
    }
    setActivity("listening");
    const result = await audio.listen();
    if (mine !== generation.current || result.kind === "cancelled") return;
    if (result.kind === "silence") {
      quietTurns.current += 1;
      if (quietTurns.current >= 2) {
        setActivity("paused"); // do not keep talking at someone who needs a moment
        return;
      }
      await speakThenListen(question.current, mine);
      return;
    }
    await sendAnswer({ audioBlob: result.audio });
  }, [audio]); // eslint-disable-line react-hooks/exhaustive-deps

  const speakThenListen = useCallback(
    async (say: { text: string; audio?: string | null }, mine: number, after: "listen" | "pause" | "finish" = "listen") => {
      setCaption(say.text);
      setActivity("speaking");
      const played = say.audio ? await audio.play(say.audio) : false;
      if (mine !== generation.current) return;
      setNoVoice(!played);
      if (!played) {
        // no sound available: leave time to read the words before the microphone opens
        await new Promise((r) => setTimeout(r, Math.min(9000, 2000 + say.text.length * 45)));
        if (mine !== generation.current) return;
      }
      if (after === "finish") {
        audio.release();
        setOver("finished");
      } else if (after === "pause") {
        setActivity("paused");
      } else {
        await new Promise((r) => setTimeout(r, 250)); // let the speaker's echo die away
        if (mine === generation.current) await listenForAnswer(mine);
      }
    },
    [audio, listenForAnswer]
  );

  const handleReply = useCallback(
    async (res: InterviewTurnResponse, mine: number) => {
      questionId.current = res.next_who_question_id || null;
      if (res.stage) setStage(res.stage);
      const health = res.who_answers.filter((a) => a.status !== "skipped");
      setHealthDone({ done: health.filter((a) => a.status === "answered").length, total: health.length });
      if (res.transcript_text) {
        setHeard(res.transcript_text);
        setLines((l) => [...l, { who: "You", text: res.transcript_text }]);
      }
      setLines((l) => [...l, { who: "Vajah", text: res.vajah_text_hi }]);
      const say = { text: res.vajah_text_hi, audio: res.vajah_audio_b64 };
      // "I couldn't hear you" must not replace the question that Repeat plays again
      if (res.transcript_text || !question.current.text) question.current = say;
      await speakThenListen(say, mine, res.completed ? "finish" : res.paused_for_care ? "pause" : "listen");
    },
    [speakThenListen]
  );

  const sendAnswer = useCallback(
    async (answer: { audioBlob?: Blob; textInput?: string }) => {
      const mine = ++generation.current;
      audio.silence();
      quietTurns.current = 0;
      setActivity("thinking");
      setError("");
      try {
        const res = await sendInterviewTurn(caseRef.current, { ...answer, currentQuestionId: questionId.current });
        if (mine === generation.current) await handleReply(res, mine);
      } catch (err) {
        if (mine !== generation.current) return;
        const message = err instanceof Error ? err.message : "";
        if (/consent was (declined|withdrawn)|signed by a doctor/i.test(message)) {
          audio.release();
          setOver("finished");
          return;
        }
        retry.current = () => sendAnswer(answer);
        setError("Your answer could not be sent. Check the connection, then try again.");
        setActivity("problem");
      }
    },
    [audio, handleReply]
  );

  const connect = useCallback(
    async (id: string) => {
      const mine = ++generation.current;
      setActivity("connecting");
      setError("");
      try {
        const res = await startInterview(id);
        if (mine === generation.current) {
          question.current = { text: res.vajah_text_hi, audio: res.vajah_audio_b64 };
          await handleReply(res, mine);
        }
      } catch (err) {
        if (mine !== generation.current) return;
        retry.current = () => connect(id);
        setError(err instanceof Error ? err.message : "Could not start the call.");
        setActivity("problem");
      }
    },
    [handleReply]
  );

  const startCall = async () => {
    localStorage.setItem("vajah_lang", language);
    const mic = await audio.prepare(); // inside the tap, so sound and mic are allowed
    micAvailable.current = mic;
    setHasMic(mic);
    setTyping(!mic || !canTranscribe.current); // without a speech key, spoken answers cannot be understood
    setInCall(true);
    setActivity("connecting");
    try {
      const created = await createCallCase(language);
      caseRef.current = created.id;
      setCaseId(created.id);
      await connect(created.id);
    } catch (err) {
      retry.current = () => startCall();
      setError(err instanceof Error ? err.message : "Could not start the call.");
      setActivity("problem");
    }
  };

  const repeat = () => {
    const mine = ++generation.current;
    audio.silence();
    quietTurns.current = 0;
    void speakThenListen(question.current, mine);
  };

  const pause = () => {
    generation.current += 1;
    audio.silence();
    setActivity("paused");
  };

  const endCall = () => {
    generation.current += 1;
    audio.release();
    setOver("left");
  };

  const orbTap = () => {
    if (activity === "listening") audio.finishAnswer();
    else if (activity === "speaking") audio.interrupt(); // answer without waiting for the end
    else if (activity === "paused") repeat();
  };

  // ---- screens ------------------------------------------------------------------------------------------
  if (!inCall) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-5 py-8 text-center">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Talk with Vajah</h1>
          <p className="mt-2 text-sm text-slate-600">
            It works like a phone call. Vajah speaks first. When it finishes, just answer. Stop talking for a moment and
            your answer is sent.
          </p>
        </div>
        <div className="grid grid-cols-3 gap-2" role="group" aria-label="Language">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              type="button"
              onClick={() => setLanguage(l.code)}
              aria-pressed={language === l.code}
              className={`rounded-2xl border py-3 text-sm font-semibold ${
                language === l.code ? "border-emerald-700 bg-emerald-700 text-white" : "border-stone-300 bg-white text-slate-700"
              }`}
            >
              {l.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={startCall}
          className="mx-auto flex h-36 w-36 flex-col items-center justify-center gap-2 rounded-full bg-emerald-700 text-white shadow-lg hover:bg-emerald-800 active:scale-95"
        >
          <PhoneCall className="h-10 w-10" />
          <span className="text-sm font-bold">Start call</span>
        </button>
        {speechKeyMissing && (
          <p role="status" className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <b>Speech key not set.</b> Vajah cannot speak aloud: read the words on screen. Add your own key in the
            .env file to hear the call.
          </p>
        )}
        <p className="text-xs text-slate-500">A quiet place or headphones help. Your browser will ask to use the microphone.</p>
        <div className="flex justify-center gap-5 text-xs text-slate-500">
          <Link href="/" className="underline">Back</Link>
          <Link href="/cases/new" className="underline">Fill a form instead</Link>
        </div>
      </main>
    );
  }

  if (over) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 px-5 py-8 text-center">
        <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-stone-200 text-slate-700">
          <PhoneOff className="h-7 w-7" />
        </div>
        <h1 className="text-xl font-bold text-slate-900">{over === "finished" ? "Call complete" : "Call ended"}</h1>
        {over === "finished" && <p className="text-sm text-slate-700">{caption}</p>}
        {(stage === "done" || stage === "doctor") && (
          <Link href={`/cases/${caseId}/review`} className="rounded-2xl bg-emerald-700 py-3 text-sm font-semibold text-white">
            See the summary and doctor status
          </Link>
        )}
        <Link href="/" className="rounded-2xl border border-stone-300 bg-white py-3 text-sm font-semibold text-slate-800">
          Home
        </Link>
        {over === "left" && stage !== "consent" && caseId && (
          <WithdrawConsentButton caseId={caseId} onWithdrawn={() => window.location.assign("/")} className="pt-2" />
        )}
      </main>
    );
  }

  const stepIndex = Math.max(0, STEPS.findIndex((s) => s.stage === (stage === "done" ? "doctor" : stage)));
  const ring = activity === "listening" ? 1 + level * 0.35 : 1;

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col px-5 py-4">
      <ol className="flex items-start justify-between gap-1" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s.stage} className="flex flex-1 flex-col items-center gap-1" aria-current={i === stepIndex ? "step" : undefined}>
            <span
              className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
                i < stepIndex ? "bg-emerald-700 text-white" : i === stepIndex ? "bg-slate-900 text-white" : "bg-stone-200 text-slate-500"
              }`}
            >
              {i < stepIndex ? <Check className="h-3.5 w-3.5" /> : i + 1}
            </span>
            <span className={`text-center text-[10px] ${i === stepIndex ? "font-bold text-slate-900" : "text-slate-500"}`}>
              {s.label}
              {s.stage === "questions" && i === stepIndex && healthDone.total > 0 ? ` ${healthDone.done}/${healthDone.total}` : ""}
            </span>
          </li>
        ))}
      </ol>

      <div className="flex flex-1 flex-col items-center justify-center gap-5 py-6 text-center">
        <button
          type="button"
          onClick={orbTap}
          disabled={activity === "thinking" || activity === "connecting" || activity === "problem"}
          aria-label={activity === "listening" ? "I have finished answering" : activity === "speaking" ? "Skip and answer now" : activity === "paused" ? "Continue" : STATUS[activity]}
          style={{ transform: `scale(${ring})` }}
          className={`flex h-40 w-40 items-center justify-center rounded-full text-white shadow-xl transition-transform duration-100 ${
            activity === "listening" ? "bg-rose-600 ring-8 ring-rose-200" : activity === "speaking" ? "animate-pulse bg-emerald-700 ring-8 ring-emerald-100" : activity === "paused" ? "bg-amber-600" : "bg-slate-500"
          }`}
        >
          {activity === "listening" ? <Mic className="h-14 w-14" /> : activity === "speaking" ? <Volume2 className="h-14 w-14" /> : activity === "paused" ? <Play className="h-14 w-14" /> : <Loader2 className="h-14 w-14 animate-spin" />}
        </button>

        <div aria-live="polite">
          <p className="text-base font-bold text-slate-900">{STATUS[activity]}</p>
          <p className="mt-1 text-xs text-slate-500">
            {activity === "listening" && hasMic ? "I will send it when you stop. Or tap the circle." : activity === "speaking" ? "Tap the circle to answer now." : activity === "paused" ? "Tap the circle when you are ready." : " "}
          </p>
        </div>

        <p className="min-h-[4.5rem] text-lg leading-relaxed text-slate-900">{caption}</p>
        {heard && <p className="text-xs text-slate-500">I heard: “{heard}”</p>}

        {noVoice && activity !== "connecting" && (
          <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-900">
            {speechKeyMissing ? "Speech key not set" : "Voice is not available right now"}, so please read the words above.
          </p>
        )}
        {!hasMic && (
          <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-900">
            The microphone is blocked. Allow it in your browser, or type your answers below.
          </p>
        )}
        {error && (
          <div className="space-y-2 rounded-xl border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-900">
            <p>{error}</p>
            <button type="button" onClick={() => retry.current?.()} className="rounded-lg bg-rose-700 px-3 py-1.5 font-semibold text-white">
              Try again
            </button>
          </div>
        )}
      </div>

      {typing && (
        <form
          className="mb-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!typed.trim() || activity === "thinking" || activity === "connecting") return;
            void sendAnswer({ textInput: typed.trim() });
            setTyped("");
          }}
        >
          <input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            onFocus={() => activity === "listening" && pause()}
            placeholder="Type your answer"
            className="min-w-0 flex-1 rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm focus:border-emerald-600 focus:outline-none"
          />
          <button type="submit" aria-label="Send answer" className="rounded-xl bg-slate-800 px-3 text-white">
            <Send className="h-4 w-4" />
          </button>
        </form>
      )}

      <div className="grid grid-cols-4 gap-2">
        <button type="button" onClick={repeat} disabled={activity === "thinking" || activity === "connecting"} className="flex flex-col items-center gap-1 rounded-2xl border border-stone-300 bg-white py-3 text-[11px] font-semibold text-slate-800 disabled:opacity-40">
          <RotateCcw className="h-5 w-5" /> Repeat
        </button>
        <button type="button" onClick={activity === "paused" ? repeat : pause} disabled={activity === "thinking" || activity === "connecting"} className="flex flex-col items-center gap-1 rounded-2xl border border-stone-300 bg-white py-3 text-[11px] font-semibold text-slate-800 disabled:opacity-40">
          {activity === "paused" ? <Play className="h-5 w-5" /> : <Pause className="h-5 w-5" />}
          {activity === "paused" ? "Continue" : "Pause"}
        </button>
        <button type="button" onClick={() => setTyping((t) => !t)} aria-pressed={typing} className="flex flex-col items-center gap-1 rounded-2xl border border-stone-300 bg-white py-3 text-[11px] font-semibold text-slate-800">
          <Keyboard className="h-5 w-5" /> Type
        </button>
        <button type="button" onClick={endCall} className="flex flex-col items-center gap-1 rounded-2xl bg-rose-600 py-3 text-[11px] font-semibold text-white">
          <PhoneOff className="h-5 w-5" /> End call
        </button>
      </div>

      <button type="button" onClick={() => setShowTranscript((s) => !s)} className="mt-3 text-xs text-slate-500 underline">
        {showTranscript ? "Hide conversation" : "Show conversation"}
      </button>
      {showTranscript && (
        <ul className="mt-2 max-h-48 space-y-1.5 overflow-y-auto rounded-2xl border border-stone-200 bg-white p-3 text-xs">
          {lines.map((l, i) => (
            <li key={i} className={l.who === "You" ? "text-emerald-900" : "text-slate-800"}>
              <b>{l.who}:</b> {l.text}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
