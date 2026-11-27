"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Volume2, VolumeX } from "lucide-react";

interface AudioPlayerProps {
  textHi: string;
  audioB64?: string | null;
  mimeType?: string;
  lang?: string;
  autoPlay?: boolean;
}

export default function AudioPlayer({
  textHi,
  audioB64,
  mimeType = "audio/wav",
  lang = "ta-IN",
  autoPlay = true,
}: AudioPlayerProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [speaking, setSpeaking] = useState(false);

  const stopVoice = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const playVoice = useCallback(() => {
    if (!textHi) return;
    stopVoice();
    if (audioB64 && audioRef.current) {
      audioRef.current.src = `data:${mimeType};base64,${audioB64}`;
      setSpeaking(true);
      audioRef.current.onended = () => setSpeaking(false);
      audioRef.current.onerror = () => setSpeaking(false);
      audioRef.current.play().catch(() => setSpeaking(false));
      return;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      const utter = new SpeechSynthesisUtterance(textHi);
      utter.lang = lang;
      utter.rate = 0.92;
      utter.onstart = () => setSpeaking(true);
      utter.onend = () => setSpeaking(false);
      utter.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(utter);
    }
  }, [audioB64, lang, mimeType, stopVoice, textHi]);

  useEffect(() => {
    if (autoPlay && textHi) {
      playVoice();
    }
    return () => stopVoice();
  }, [autoPlay, playVoice, stopVoice, textHi]);

  return (
    <div className="flex items-center gap-1.5">
      <audio ref={audioRef} className="hidden" />
      <button
        type="button"
        onClick={speaking ? stopVoice : playVoice}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
          speaking
            ? "border-emerald-600 bg-emerald-50 text-emerald-900"
            : "border-stone-300 bg-white text-slate-700 hover:bg-stone-100"
        }`}
      >
        {speaking ? (
          <>
            <VolumeX className="h-3.5 w-3.5 text-emerald-700" />
            <span>Stop</span>
          </>
        ) : (
          <>
            <Volume2 className="h-3.5 w-3.5 text-emerald-700" />
            <span>Replay / கேட்க</span>
          </>
        )}
      </button>
    </div>
  );
}
