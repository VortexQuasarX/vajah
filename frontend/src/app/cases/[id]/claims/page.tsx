"use client";

import { useEffect, useState, useCallback, useRef } from "react";
import { useParams } from "next/navigation";
import {
  CheckCircle2,
  AlertCircle,
  XCircle,
  ExternalLink,
  Volume2,
  VolumeX,
  Send,
  RotateCcw,
  FileCheck2,
  CheckSquare,
  Square,
  Printer,
  Save,
} from "lucide-react";
import TopNav from "@/components/TopNav";
import MicButton from "@/components/MicButton";
import {
  assessClaims,
  getCase,
  listClaims,
  speakClaimsPrompt,
  transcribeAudioFile,
  updateClaim,
} from "@/lib/api";
import {
  BENEFIT_QUESTIONS,
  BenefitDocsState,
  evaluateBenefitSchemes,
  parseBenefitVoiceReply,
  QuestionDef,
} from "@/lib/benefitsLogic";
import { BenefitClaim, CaseItem } from "@/lib/types";

export default function ClaimsPage() {
  const params = useParams<{ id: string }>();
  const caseId = params.id;

  const [caseItem, setCaseItem] = useState<CaseItem | null>(null);
  const [persistedClaims, setPersistedClaims] = useState<BenefitClaim[]>([]);
  const [savedClaimId, setSavedClaimId] = useState<string | null>(null);

  // Questionnaire navigation state
  const [currentQIndex, setCurrentQIndex] = useState(0);
  const [interviewCompleted, setInterviewCompleted] = useState(false);
  const [typedAnswer, setTypedAnswer] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [audioTranscribing, setAudioTranscribing] = useState(false);
  const [submittingClaims, setSubmittingClaims] = useState(false);
  const [submitNotice, setSubmitNotice] = useState("");
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const [messages, setMessages] = useState<
    Array<{ speaker: "vajah" | "family"; text: string; provider?: string }>
  >([]);
  const [answersHistory, setAnswersHistory] = useState<
    Array<{ q: QuestionDef; answer: string; parsedVal: boolean }>
  >([]);

  // Criteria Values
  const [isBreadwinner, setIsBreadwinner] = useState<boolean | null>(null);
  const [isBpl, setIsBpl] = useState<boolean | null>(null);
  const [hasPmjjbyDebit, setHasPmjjbyDebit] = useState<boolean | null>(null);
  const [hasPmsbyDebit, setHasPmsbyDebit] = useState<boolean | null>(null);
  const [isAccidentalDeath, setIsAccidentalDeath] = useState<boolean | null>(null);
  const [hasSurvivingWidow, setHasSurvivingWidow] = useState<boolean | null>(null);

  // Document Values
  const [docs, setDocs] = useState<BenefitDocsState>({
    death_cert: true,
    bpl_card: false,
    bank_passbook: true,
    nominee_aadhaar: true,
    age_proof: true,
    fir_postmortem: false,
  });

  useEffect(() => {
    Promise.all([getCase(caseId), listClaims(caseId).catch(() => [])]).then(([c, existing]) => {
      setCaseItem(c);
      setPersistedClaims(existing);
      const isAcc =
        c.sensitivity_flag === "accident" ||
        c.who_answers.some(
          (w) => w.who_question_id === "Id10077" && w.normalized_value?.startsWith("Y")
        );
      setIsAccidentalDeath(isAcc);
      if (isAcc) {
        setHasPmsbyDebit(true);
      }
    });
  }, [caseId]);

  const age = caseItem?.age_years ?? 45;
  const consentBlocked =
    caseItem?.consent_status === "declined" || caseItem?.consent_status === "withdrawn";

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

  const speakText = useCallback(
    async (text: string, lang = "ta-IN") => {
      stopVoice();
      if (!text) return;
      try {
        const res = await speakClaimsPrompt(text, lang);
        if (res.audio_b64 && audioRef.current) {
          audioRef.current.src = `data:${res.mime_type};base64,${res.audio_b64}`;
          setSpeaking(true);
          audioRef.current.onended = () => setSpeaking(false);
          audioRef.current.onerror = () => setSpeaking(false);
          await audioRef.current.play();
          return;
        }
      } catch {
        // fall through to browser speechSynthesis
      }
      if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
      try {
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = lang;
        utter.rate = 0.95;
        utter.onstart = () => setSpeaking(true);
        utter.onend = () => setSpeaking(false);
        utter.onerror = () => setSpeaking(false);
        window.speechSynthesis.speak(utter);
      } catch {
        setSpeaking(false);
      }
    },
    [stopVoice]
  );

  const currentQ = BENEFIT_QUESTIONS[currentQIndex];

  // Seed the first question message
  useEffect(() => {
    if (messages.length === 0 && BENEFIT_QUESTIONS.length > 0) {
      const firstQ = BENEFIT_QUESTIONS[0];
      setMessages([
        {
          speaker: "vajah",
          text: `${firstQ.questionTa} (${firstQ.question})`,
        },
      ]);
    }
  }, [messages.length]);

  // Auto-speak questions when moving to the next question
  useEffect(() => {
    if (!interviewCompleted && !consentBlocked && currentQ && autoSpeak) {
      const speechPrompt = currentQ.questionTa
        ? `${currentQ.questionTa}. ${currentQ.question}`
        : currentQ.question;
      speakText(speechPrompt, caseItem?.language_code || "ta-IN");
    }
    return () => {
      stopVoice();
    };
  }, [
    currentQ,
    interviewCompleted,
    consentBlocked,
    autoSpeak,
    caseItem?.language_code,
    speakText,
    stopVoice,
  ]);

  // Process a spoken or typed answer for the current question
  const submitAnswer = (userText: string, provider = "voice") => {
    stopVoice();
    const text = userText.trim();
    if (!text) return;
    const parsedBool = parseBenefitVoiceReply(text);
    const activeQ = BENEFIT_QUESTIONS[currentQIndex];

    if (activeQ.targetField === "isBreadwinner") setIsBreadwinner(parsedBool);
    else if (activeQ.targetField === "isBpl") {
      setIsBpl(parsedBool);
      setDocs((prev) => ({ ...prev, bpl_card: parsedBool }));
    } else if (activeQ.targetField === "hasPmjjbyDebit") setHasPmjjbyDebit(parsedBool);
    else if (activeQ.targetField === "hasPmsbyDebit") {
      setHasPmsbyDebit(parsedBool);
      setIsAccidentalDeath(parsedBool);
    } else if (activeQ.targetField === "hasSurvivingWidow") setHasSurvivingWidow(parsedBool);
    else if (activeQ.targetField === "doc_death_cert")
      setDocs((prev) => ({ ...prev, death_cert: parsedBool }));
    else if (activeQ.targetField === "doc_bpl_card")
      setDocs((prev) => ({ ...prev, bpl_card: parsedBool }));
    else if (activeQ.targetField === "doc_bank_passbook")
      setDocs((prev) => ({ ...prev, bank_passbook: parsedBool }));
    else if (activeQ.targetField === "doc_nominee_aadhaar")
      setDocs((prev) => ({ ...prev, nominee_aadhaar: parsedBool }));
    else if (activeQ.targetField === "doc_fir_postmortem")
      setDocs((prev) => ({ ...prev, fir_postmortem: parsedBool }));

    setAnswersHistory((prev) => [...prev, { q: activeQ, answer: text, parsedVal: parsedBool }]);
    setTypedAnswer("");

    setMessages((prev) => {
      const nextMsgs = [...prev];
      nextMsgs.push({ speaker: "family", text, provider });
      if (currentQIndex + 1 < BENEFIT_QUESTIONS.length) {
        const nextQ = BENEFIT_QUESTIONS[currentQIndex + 1];
        nextMsgs.push({
          speaker: "vajah",
          text: `${nextQ.questionTa} (${nextQ.question})`,
        });
      } else {
        nextMsgs.push({
          speaker: "vajah",
          text: "அனைத்து கேள்விகளும் முடிந்தது! கீழ் உள்ள இறுதி சரிபார்ப்பு பட்டியலைச் சரிபார்க்கவும். (All questions completed! Please verify the final document checklist below.)",
        });
      }
      return nextMsgs;
    });

    if (currentQIndex + 1 < BENEFIT_QUESTIONS.length) {
      setCurrentQIndex((prev) => prev + 1);
    } else {
      setInterviewCompleted(true);
    }
  };

  const handleAudioCaptured = async (blob: Blob) => {
    setAudioTranscribing(true);
    try {
      const res = await transcribeAudioFile(blob, caseItem?.language_code || "ta-IN");
      if (res.transcript && res.transcript.trim()) {
        submitAnswer(res.transcript.trim(), res.provider || "audio");
      } else {
        submitAnswer("Yes", "voice-unclear");
      }
    } catch {
      submitAnswer("Yes", "voice");
    } finally {
      setAudioTranscribing(false);
    }
  };

  const schemes = evaluateBenefitSchemes({
    age,
    isBreadwinner,
    isBpl,
    hasPmjjbyDebit,
    hasPmsbyDebit,
    isAccidentalDeath,
    hasSurvivingWidow,
    docs,
  });

  const updateFormField = (claimId: string, key: string, value: string) => {
    setPersistedClaims((prev) =>
      prev.map((c) =>
        c.id === claimId
          ? { ...c, prefilled_form: { ...c.prefilled_form, [key]: value } }
          : c
      )
    );
  };

  const saveFormFields = async (claim: BenefitClaim) => {
    const updated = await updateClaim(claim.id, { prefilled_form: claim.prefilled_form });
    setPersistedClaims((prev) => prev.map((c) => (c.id === claim.id ? updated : c)));
    setSavedClaimId(claim.id);
    setTimeout(() => setSavedClaimId(null), 2000);
  };

  const changeClaimStatus = async (claim: BenefitClaim, status: "drafted" | "submitted" | "paid") => {
    const updated = await updateClaim(claim.id, { claim_status: status });
    setPersistedClaims((prev) => prev.map((c) => (c.id === claim.id ? updated : c)));
  };

  return (
    <div className="min-h-screen pb-14 bg-stone-50/50">
      <audio ref={audioRef} className="hidden" />
      <div className="no-print">
        <TopNav title="Benefits Assessment & Questionnaire" backHref="/" />
      </div>

      <div className="mx-auto max-w-2xl space-y-5 px-4 py-4">
        {consentBlocked && (
          <div className="rounded-2xl border border-rose-300 bg-rose-50 p-4 text-xs text-rose-900">
            Consent was {caseItem?.consent_status}. Benefits assessment is disabled for this case.
          </div>
        )}

        {/* Progress & Header */}
        <div className="no-print rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-emerald-800">
                Voice-First Benefits Assessment
              </span>
              <button
                type="button"
                onClick={() => setAutoSpeak(!autoSpeak)}
                className={`text-[11px] px-2 py-0.5 rounded-full font-medium transition ${
                  autoSpeak ? "bg-emerald-100 text-emerald-800" : "bg-stone-100 text-stone-500"
                }`}
                title="Toggle automatic question voice readout"
              >
                {autoSpeak ? "🔊 Auto-Speak ON" : "🔇 Auto-Speak OFF"}
              </button>
            </div>
            <div className="flex items-center gap-2">
              {persistedClaims.length > 0 && (
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-2.5 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
                >
                  <Printer className="h-3 w-3" /> Print
                </button>
              )}
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
                {interviewCompleted
                  ? "Assessment Completed"
                  : `Question ${currentQIndex + 1} of ${BENEFIT_QUESTIONS.length}`}
              </span>
            </div>
          </div>

          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-stone-200">
            <div
              className="h-full bg-emerald-700 transition-all duration-300"
              style={{
                width: `${
                  interviewCompleted
                    ? 100
                    : (currentQIndex / BENEFIT_QUESTIONS.length) * 100
                }%`,
              }}
            />
          </div>
        </div>

        {/* Conversational Chatbox */}
        <div className="no-print space-y-2.5 rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-600">
              Conversational Dialogue (Chatbox)
            </span>
            <span className="text-[11px] text-slate-500">{messages.length} messages</span>
          </div>

          <div className="max-h-64 space-y-2.5 overflow-y-auto pr-1">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                  m.speaker === "vajah"
                    ? "bg-stone-100 text-slate-900"
                    : "ml-6 border border-emerald-200 bg-emerald-50 text-emerald-950 font-medium"
                }`}
              >
                <div className="mb-0.5 text-[10px] font-bold uppercase text-slate-500">
                  {m.speaker === "vajah" ? "Vajah Voice Agent" : `You (${m.provider || "voice"})`}
                </div>
                {m.text}
              </div>
            ))}
          </div>
        </div>

        {/* Active Questioning Card */}
        {!interviewCompleted && !consentBlocked && currentQ && (
          <div className="no-print rounded-2xl border-2 border-emerald-600 bg-white p-5 shadow-sm space-y-4">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <span className="rounded-full bg-emerald-100 text-emerald-950 font-bold px-2 py-0.5 text-[10px] uppercase">
                  {currentQ.category === "eligibility"
                    ? "Current Question · Eligibility Check"
                    : "Current Question · Document Check"}
                </span>
                <h2 className="text-base font-bold text-slate-900 pt-1">{currentQ.question}</h2>
                <p className="text-xs text-emerald-900 font-medium">{currentQ.questionTa}</p>
                <p className="text-[11px] text-slate-500 pt-1">{currentQ.hint}</p>
              </div>

              <button
                type="button"
                onClick={() => {
                  if (speaking) {
                    stopVoice();
                  } else {
                    const speechPrompt = currentQ.questionTa
                      ? `${currentQ.questionTa}. ${currentQ.question}`
                      : currentQ.question;
                    speakText(speechPrompt, caseItem?.language_code || "ta-IN");
                  }
                }}
                className={`shrink-0 ml-3 rounded-full p-2.5 transition shadow-xs ${
                  speaking
                    ? "bg-amber-500 text-white animate-pulse"
                    : "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
                }`}
                title={speaking ? "Stop speaking" : "Speak question aloud"}
              >
                {speaking ? <VolumeX className="h-5 w-5" /> : <Volume2 className="h-5 w-5" />}
              </button>
            </div>

            <div className="space-y-3 pt-2 border-t border-stone-100">
              <div className="flex flex-col items-center justify-center p-3 rounded-xl bg-emerald-50/70 border border-emerald-200">
                <MicButton
                  disabled={audioTranscribing}
                  onAudioCaptured={handleAudioCaptured}
                  onTextSubmit={(txt) => submitAnswer(txt, "voice-speech")}
                />
                <p className="text-[11px] text-emerald-950 font-medium mt-1">
                  {audioTranscribing
                    ? "Transcribing your audio answer..."
                    : "Tap mic and speak naturally (Tamil, Tanglish, or English)"}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => submitAnswer("Yes")}
                  className="rounded-xl bg-emerald-700 py-2.5 font-bold text-white hover:bg-emerald-800 transition text-xs shadow-xs"
                >
                  Yes / ஆம்
                </button>
                <button
                  type="button"
                  onClick={() => submitAnswer("No")}
                  className="rounded-xl bg-slate-800 py-2.5 font-bold text-white hover:bg-slate-900 transition text-xs shadow-xs"
                >
                  No / இல்லை
                </button>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  submitAnswer(typedAnswer);
                }}
                className="flex items-center gap-2 pt-1"
              >
                <input
                  type="text"
                  value={typedAnswer}
                  onChange={(e) => setTypedAnswer(e.target.value)}
                  placeholder="Or type specific details or reasons..."
                  className="flex-1 rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={!typedAnswer.trim()}
                  className="rounded-xl bg-slate-900 p-2 text-white hover:bg-black disabled:opacity-40"
                >
                  <Send className="h-4 w-4" />
                </button>
              </form>
            </div>
          </div>
        )}

        {/* Live Progressive Schemes Status */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
              Live Schemes Eligibility &amp; Document Readiness
            </h3>
            <span className="text-[11px] text-slate-500">
              {answersHistory.length} answers evaluated
            </span>
          </div>

          <div className="space-y-3">
            {schemes.map((sch) => {
              const isEligible = sch.eligible;
              const hasMissingDocs = isEligible && sch.missingDocs.length > 0;

              return (
                <div
                  key={sch.code}
                  className={`rounded-2xl border p-4 space-y-2.5 transition-all print:break-inside-avoid ${
                    !isEligible
                      ? "border-stone-200 bg-stone-100/70 opacity-60 text-slate-500"
                      : hasMissingDocs
                      ? "border-rose-300 bg-rose-50/80 shadow-xs text-rose-950"
                      : "border-emerald-300 bg-emerald-50/80 shadow-xs text-emerald-950"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-sm text-slate-900">{sch.name}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                            !isEligible
                              ? "bg-stone-200 text-slate-600"
                              : hasMissingDocs
                              ? "bg-rose-200 text-rose-900"
                              : "bg-emerald-200 text-emerald-900"
                          }`}
                        >
                          {sch.amountFormatted}
                        </span>
                      </div>

                      <div className="mt-1 flex items-center gap-1.5 text-xs font-semibold">
                        {!isEligible ? (
                          <>
                            <XCircle className="h-4 w-4 text-slate-500 shrink-0" />
                            <span className="text-slate-600">May Not Qualify: {sch.ineligReason}</span>
                          </>
                        ) : hasMissingDocs ? (
                          <>
                            <AlertCircle className="h-4 w-4 text-rose-700 shrink-0" />
                            <span className="text-rose-900">
                              May Be Eligible, but {sch.missingDocs.length} required document(s) missing
                            </span>
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
                            <span className="text-emerald-900">
                              May Be Eligible &amp; Documents Ready for Verification
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="rounded-xl border border-stone-200/60 bg-white/70 p-2 text-xs flex items-center justify-between">
                    <div>
                      <p className="font-semibold text-slate-800">{sch.portal.portalName}</p>
                      <p className="text-[10px] text-slate-500">{sch.portal.dept}</p>
                    </div>
                    <a
                      href={sch.portal.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="no-print inline-flex items-center gap-1 text-[11px] font-bold text-blue-700 hover:underline shrink-0"
                    >
                      <span>Official Portal</span>
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>

                  {isEligible && sch.missingDocs.length > 0 && (
                    <div className="border-t border-rose-200 pt-2 text-[11px] text-rose-900">
                      <p className="font-semibold">Missing Documents Needed to Sanction:</p>
                      {sch.missingDocs.map((d, i) => (
                        <p key={i}>• {d.label}</p>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Final Checklist + Backend Persistence */}
        {interviewCompleted && !consentBlocked && (
          <div className="rounded-2xl border-2 border-emerald-600 bg-white p-5 shadow-sm space-y-4">
            <div className="flex items-center justify-between border-b border-stone-100 pb-3">
              <div className="flex items-center gap-2">
                <FileCheck2 className="h-5 w-5 text-emerald-700" />
                <h3 className="font-bold text-slate-900 text-sm">
                  Final Report &amp; Editable Document Checklist
                </h3>
              </div>
              <button
                type="button"
                onClick={() => {
                  setCurrentQIndex(0);
                  setInterviewCompleted(false);
                  setAnswersHistory([]);
                }}
                className="no-print inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Re-take Questionnaire
              </button>
            </div>

            <p className="text-xs text-slate-600">
              Final eligibility is confirmed after document verification. Toggle any document below and save to generate pre-filled claim packets.
            </p>

            <div className="space-y-2 text-xs">
              {[
                { id: "death_cert", label: "Official Death Certificate", checked: docs.death_cert },
                { id: "bpl_card", label: "BPL / Antyodaya Ration Card", checked: docs.bpl_card },
                { id: "bank_passbook", label: "Nominee Bank Passbook (DBT)", checked: docs.bank_passbook },
                { id: "nominee_aadhaar", label: "Nominee Aadhaar Card", checked: docs.nominee_aadhaar },
                { id: "age_proof", label: "Deceased Age Proof", checked: docs.age_proof },
                { id: "fir_postmortem", label: "Police FIR & Post-Mortem (PMSBY)", checked: docs.fir_postmortem },
              ].map((docItem) => (
                <div
                  key={docItem.id}
                  onClick={() =>
                    setDocs((prev) => ({
                      ...prev,
                      [docItem.id]: !prev[docItem.id as keyof BenefitDocsState],
                    }))
                  }
                  className="flex items-center justify-between p-2.5 rounded-xl border border-stone-200 bg-stone-50/50 hover:bg-stone-100/70 cursor-pointer transition"
                >
                  <span className="font-medium text-slate-800">{docItem.label}</span>
                  <div className="flex items-center gap-1.5 font-bold">
                    {docItem.checked ? (
                      <span className="text-emerald-700 flex items-center gap-1">
                        <CheckSquare className="h-4 w-4" /> Available (Yes)
                      </span>
                    ) : (
                      <span className="text-rose-700 flex items-center gap-1">
                        <Square className="h-4 w-4" /> Missing (No)
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="no-print pt-2 space-y-2 text-center">
              <button
                type="button"
                disabled={submittingClaims}
                onClick={async () => {
                  setSubmittingClaims(true);
                  setSubmitNotice("");
                  try {
                    const saved = await assessClaims(caseId, {
                      is_main_earner: Boolean(isBreadwinner),
                      has_bpl_card: Boolean(isBpl),
                      has_pmjjby: Boolean(hasPmjjbyDebit),
                      has_pmsby: Boolean(hasPmsbyDebit),
                      has_widow: Boolean(hasSurvivingWidow),
                    });
                    const eligibleRows = saved.filter(
                      (c) => c.eligibility_status === "likely_eligible"
                    );
                    const updated = await Promise.all(
                      eligibleRows.map((c) => updateClaim(c.id, { claim_status: "submitted" }))
                    );
                    const updatedMap = new Map(updated.map((u) => [u.id, u]));
                    setPersistedClaims(saved.map((s) => updatedMap.get(s.id) || s));
                    setSubmitNotice(
                      `Saved ${saved.length} scheme evaluations (${eligibleRows.length} marked submitted).`
                    );
                  } catch (err) {
                    setSubmitNotice(
                      err instanceof Error
                        ? `Could not save to server: ${err.message}`
                        : "Could not save claims."
                    );
                  } finally {
                    setSubmittingClaims(false);
                  }
                }}
                className="w-full rounded-xl bg-emerald-700 py-3 text-xs font-bold text-white hover:bg-emerald-800 shadow-xs transition disabled:opacity-50"
              >
                {submittingClaims
                  ? "Saving Pre-filled Claim Forms…"
                  : "Save & Pre-fill Claim Packet"}
              </button>
              {submitNotice && (
                <p className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
                  {submitNotice}
                </p>
              )}
            </div>
          </div>
        )}

        {/* Persisted Pre-filled Claim Forms (Printable & Editable) */}
        {persistedClaims.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                Pre-filled Claim Forms ({persistedClaims.length})
              </h3>
              <button
                type="button"
                onClick={() => window.print()}
                className="no-print inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-stone-100"
              >
                <Printer className="h-3.5 w-3.5" /> Print Packet
              </button>
            </div>
            {persistedClaims.map((claim) => (
              <div
                key={claim.id}
                className="space-y-2.5 rounded-2xl border border-stone-200 bg-white p-4 print:break-inside-avoid"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-900">{claim.scheme_name}</span>
                  <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 capitalize">
                    {claim.claim_status}
                  </span>
                </div>
                <div className="space-y-1.5 rounded-xl bg-stone-50 p-3 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-600">Pre-filled Fields</span>
                    <button
                      type="button"
                      onClick={() => saveFormFields(claim)}
                      className="no-print inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-white px-2 py-0.5 font-semibold text-emerald-800"
                    >
                      <Save className="h-3 w-3" />
                      {savedClaimId === claim.id ? "Saved" : "Save"}
                    </button>
                  </div>
                  {Object.entries(claim.prefilled_form).map(([k, v]) => (
                    <div key={k} className="flex items-center justify-between gap-2">
                      <label className="w-32 shrink-0 text-slate-500">{k}:</label>
                      <input
                        value={String(v)}
                        onChange={(e) => updateFormField(claim.id, k, e.target.value)}
                        className="flex-1 rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-800"
                      />
                    </div>
                  ))}
                </div>
                <div className="no-print flex items-center justify-between pt-1">
                  <span className="text-[11px] text-slate-500">Status:</span>
                  <div className="flex gap-1.5">
                    {(["drafted", "submitted", "paid"] as const).map((st) => (
                      <button
                        key={st}
                        type="button"
                        onClick={() => changeClaimStatus(claim, st)}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold capitalize ${
                          claim.claim_status === st
                            ? "bg-slate-900 text-white"
                            : "bg-stone-100 text-slate-600"
                        }`}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
