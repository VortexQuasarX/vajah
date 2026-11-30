/**
 * The audio half of the voice call: play what Vajah says, then listen, and notice when the person has finished.
 *
 * The browser's own speech recognition is deliberately not used (it assumed English). The recording goes to the
 * server, which transcribes it in the family's language.
 */
import { useCallback, useEffect, useRef } from "react";

export const END_OF_ANSWER_SILENCE_MS = 2200; // generous: grieving people stop to think
const NO_ANSWER_MS = 12000;
const MAX_ANSWER_MS = 45000;
const MIN_SPEECH_MS = 180; // ignore a cough or a click

export type ListenResult = { kind: "answer"; audio: Blob } | { kind: "silence" } | { kind: "cancelled" };

export function useCallAudio(onLevel: (level: number) => void) {
  const player = useRef<HTMLAudioElement | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const context = useRef<AudioContext | null>(null);
  const analyser = useRef<AnalyserNode | null>(null);
  const stopSpeaking = useRef<(() => void) | null>(null);
  const stopListening = useRef<((send: boolean) => void) | null>(null);

  const setMicOpen = (open: boolean) => stream.current?.getAudioTracks().forEach((t) => (t.enabled = open));

  /** Must be called from a tap: browsers only allow sound and the microphone after one. Returns false without a mic. */
  const prepare = useCallback(async (): Promise<boolean> => {
    if (!player.current) player.current = new Audio();
    try {
      if (!stream.current) {
        stream.current = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
        context.current = new AudioContext();
        analyser.current = context.current.createAnalyser();
        analyser.current.fftSize = 1024;
        context.current.createMediaStreamSource(stream.current).connect(analyser.current);
        setMicOpen(false);
      }
      await context.current?.resume();
      return true;
    } catch {
      return false;
    }
  }, []);

  /** Resolves when the audio finishes (or is interrupted). Returns false if it could not be played. */
  const play = useCallback((base64Wav: string): Promise<boolean> => {
    const el = player.current;
    if (!el) return Promise.resolve(false);
    stopSpeaking.current?.();
    setMicOpen(false); // never record our own voice
    return new Promise((resolve) => {
      let done = false;
      const finish = (ok: boolean) => {
        if (done) return;
        done = true;
        el.onended = null;
        el.onerror = null;
        stopSpeaking.current = null;
        resolve(ok);
      };
      stopSpeaking.current = () => {
        el.pause();
        finish(true);
      };
      el.onended = () => finish(true);
      el.onerror = () => finish(false);
      el.src = `data:audio/wav;base64,${base64Wav}`;
      el.play().catch(() => finish(false));
    });
  }, []);

  /** Open the mic and wait for an answer: it ends by itself after a pause, or when finishAnswer() is called. */
  const listen = useCallback((): Promise<ListenResult> => {
    const mic = stream.current;
    const meter = analyser.current;
    if (!mic || !meter) return Promise.resolve({ kind: "cancelled" });
    stopListening.current?.(false);
    setMicOpen(true);

    return new Promise((resolve) => {
      const chunks: BlobPart[] = [];
      const recorder = new MediaRecorder(mic);
      const samples = new Uint8Array(meter.fftSize);
      const startedAt = Date.now();
      let speechMs = 0;
      let lastVoiceAt = startedAt;
      let noiseFloor = 0.02;
      let previous = startedAt;
      let outcome: "answer" | "silence" | "cancelled" = "cancelled";

      const end = (as: "answer" | "silence" | "cancelled") => {
        if (recorder.state !== "recording") return;
        outcome = as;
        clearInterval(timer);
        stopListening.current = null;
        recorder.stop();
      };

      recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
      recorder.onstop = () => {
        setMicOpen(false);
        onLevel(0);
        if (outcome === "answer") {
          resolve({ kind: "answer", audio: new Blob(chunks, { type: recorder.mimeType || "audio/webm" }) });
        } else {
          resolve({ kind: outcome });
        }
      };

      const timer = setInterval(() => {
        meter.getByteTimeDomainData(samples);
        let sum = 0;
        for (let i = 0; i < samples.length; i++) {
          const v = (samples[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / samples.length);
        const now = Date.now();
        const step = now - previous;
        previous = now;
        // follow the room's background noise: quickly down, very slowly up
        noiseFloor = rms < noiseFloor ? rms : noiseFloor + (rms - noiseFloor) * 0.005;
        const threshold = Math.min(0.07, Math.max(0.015, noiseFloor * 3));
        onLevel(Math.min(1, rms * 8));

        if (rms > threshold) {
          speechMs += step;
          lastVoiceAt = now;
        }
        const spoke = speechMs >= MIN_SPEECH_MS;
        if (spoke && now - lastVoiceAt > END_OF_ANSWER_SILENCE_MS) end("answer");
        else if (!spoke && now - startedAt > NO_ANSWER_MS) end("silence");
        else if (now - startedAt > MAX_ANSWER_MS) end(spoke ? "answer" : "silence");
      }, 60);

      stopListening.current = (send) => end(send ? "answer" : "cancelled");
      recorder.start();
    });
  }, [onLevel]);

  const finishAnswer = useCallback(() => stopListening.current?.(true), []);
  const interrupt = useCallback(() => stopSpeaking.current?.(), []);
  const silence = useCallback(() => {
    stopSpeaking.current?.();
    stopListening.current?.(false);
  }, []);

  const release = useCallback(() => {
    stopSpeaking.current?.();
    stopListening.current?.(false);
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    analyser.current = null;
    context.current?.close().catch(() => undefined);
    context.current = null;
  }, []);

  useEffect(() => release, [release]);

  return { prepare, play, listen, finishAnswer, interrupt, silence, release };
}
