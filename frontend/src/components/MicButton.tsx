"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, Square, Send } from "lucide-react";

interface MicButtonProps {
  disabled?: boolean;
  onAudioCaptured: (blob: Blob) => void;
  onTextSubmit: (text: string) => void;
  onSilenceDetected?: () => void;
}

export default function MicButton({
  disabled,
  onAudioCaptured,
  onTextSubmit,
  onSilenceDetected,
}: MicButtonProps) {
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(0);
  const [micError, setMicError] = useState("");
  const [textFallback, setTextFallback] = useState("");

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const rafRef = useRef<number | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recognitionRef = useRef<unknown>(null);
  const recognizedTextRef = useRef<string>("");

  const cleanupAudioGraph = () => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    if (recognitionRef.current) {
      try {
        (recognitionRef.current as { abort: () => void }).abort();
      } catch {}
      recognitionRef.current = null;
    }
    if (audioCtxRef.current && audioCtxRef.current.state !== "closed") {
      audioCtxRef.current.close().catch(() => {});
    }
    audioCtxRef.current = null;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setLevel(0);
  };

  useEffect(() => {
    return () => cleanupAudioGraph();
  }, []);

  const startRecording = async () => {
    if (disabled || recording) return;
    setMicError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];

      // Real-time Web Audio RMS energy meter + VAD silence detector
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const dataArray = new Uint8Array(analyser.frequencyBinCount);

      let hadSpeech = false;
      let silenceAutoStopped = false;
      let lastActiveAt = Date.now();
      const startedAt = Date.now();

      const tick = () => {
        analyser.getByteTimeDomainData(dataArray);
        let sumSq = 0;
        for (let i = 0; i < dataArray.length; i++) {
          const norm = (dataArray[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / dataArray.length);
        setLevel(Math.min(100, Math.round(rms * 420)));

        const now = Date.now();
        if (rms > 0.012) {
          hadSpeech = true;
          lastActiveAt = now;
        } else if (onSilenceDetected) {
          const silentMs = now - lastActiveAt;
          if ((hadSpeech && silentMs > 5500) || (!hadSpeech && now - startedAt > 9000)) {
            if (mediaRecorderRef.current?.state === "recording") {
              silenceAutoStopped = !hadSpeech;
              mediaRecorderRef.current.stop();
              setRecording(false);
              if (!hadSpeech) {
                onSilenceDetected();
              }
              return;
            }
          }
        }
        rafRef.current = requestAnimationFrame(tick);
      };
      rafRef.current = requestAnimationFrame(tick);

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };

      recorder.onstop = () => {
        cleanupAudioGraph();
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        const liveText = recognizedTextRef.current.trim();
        // If live text was captured from speech recognition, submit text directly!
        // Otherwise, send raw audio blob for backend Gemini transcription.
        if (liveText) {
          onTextSubmit(liveText);
        } else if (blob.size > 0 && !silenceAutoStopped) {
          onAudioCaptured(blob);
        }
      };

      // Start browser Web Speech API in parallel for instant client-side transcription
      recognizedTextRef.current = "";
      const windowWithSpeech = window as unknown as {
        SpeechRecognition?: new () => {
          continuous: boolean;
          interimResults: boolean;
          lang: string;
          onresult: (evt: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
          start: () => void;
          abort: () => void;
        };
        webkitSpeechRecognition?: new () => {
          continuous: boolean;
          interimResults: boolean;
          lang: string;
          onresult: (evt: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
          start: () => void;
          abort: () => void;
        };
      };
      const SpeechRecognition =
        windowWithSpeech.SpeechRecognition || windowWithSpeech.webkitSpeechRecognition;
      if (SpeechRecognition) {
        try {
          const rec = new SpeechRecognition();
          rec.continuous = true;
          rec.interimResults = true;
          rec.lang = "en-IN";
          rec.onresult = (evt) => {
            let full = "";
            for (let i = 0; i < evt.results.length; ++i) {
              full += evt.results[i][0].transcript + " ";
            }
            recognizedTextRef.current = full.trim();
            setTextFallback(full.trim());
          };
          rec.start();
          recognitionRef.current = rec;
        } catch {
          // Web speech not available or already started
        }
      }

      recorder.start();
      mediaRecorderRef.current = recorder;
      setRecording(true);
    } catch {
      cleanupAudioGraph();
      setMicError("Microphone access is unavailable. You can type your response below.");
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && recording) {
      mediaRecorderRef.current.stop();
      setRecording(false);
    }
  };

  const handleText = (e: React.FormEvent) => {
    e.preventDefault();
    if (!textFallback.trim() || disabled) return;
    onTextSubmit(textFallback.trim());
    setTextFallback("");
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-col items-center gap-2">
        <button
          type="button"
          disabled={disabled}
          onClick={recording ? stopRecording : startRecording}
          className={`flex h-20 w-20 items-center justify-center rounded-full shadow-md transition-all active:scale-95 disabled:opacity-50 ${
            recording
              ? "bg-rose-600 text-white ring-4 ring-rose-200"
              : "bg-emerald-700 text-white hover:bg-emerald-800"
          }`}
          aria-label={recording ? "Stop recording" : "Start recording"}
        >
          {recording ? <Square className="h-8 w-8" /> : <Mic className="h-9 w-9" />}
        </button>

        {recording && (
          <div className="flex h-3 w-36 items-center gap-1 overflow-hidden rounded-full bg-stone-200 px-1">
            <div
              className="h-1.5 rounded-full bg-rose-500 transition-all duration-75"
              style={{ width: `${Math.max(8, level)}%` }}
            />
          </div>
        )}

        <p className="text-xs font-medium text-slate-600">
          {recording ? "Listening… tap again to finish" : "Tap mic to speak (Tamil / English / Tanglish)"}
        </p>
      </div>

      {micError && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          {micError}
        </div>
      )}

      <form onSubmit={handleText} className="flex items-center gap-2">
        <input
          type="text"
          value={textFallback}
          onChange={(e) => setTextFallback(e.target.value)}
          disabled={disabled}
          placeholder="Or type here in Tamil / English / Tanglish…"
          className="flex-1 rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm focus:border-emerald-600 focus:outline-none"
        />
        <button
          type="submit"
          disabled={disabled || !textFallback.trim()}
          className="rounded-xl bg-slate-800 p-2.5 text-white hover:bg-slate-900 disabled:opacity-40"
          aria-label="Send text"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}
