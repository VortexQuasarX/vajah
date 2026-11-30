"use client";

import { useEffect, useState, useCallback } from "react";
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
} from "lucide-react";
import TopNav from "@/components/TopNav";
import MicButton from "@/components/MicButton";
import { assessClaims, getCase, transcribeAudioFile, updateClaim } from "@/lib/api";
import { CaseItem } from "@/lib/types";

// Official Government Portal Links
const SCHEME_PORTALS: Record<string, { portalName: string; url: string; dept: string }> = {
  NFBS: {
    portalName: "National Social Assistance Programme (NSAP)",
    url: "https://nsap.nic.in/",
    dept: "Ministry of Rural Development, Govt. of India",
  },
  PMJJBY: {
    portalName: "Jan Suraksha Scheme Portal (PMJJBY)",
    url: "https://www.jansuraksha.gov.in/",
    dept: "Department of Financial Services (DFS), Ministry of Finance",
  },
  PMSBY: {
    portalName: "Jan Suraksha Portal - PMSBY Claim Form",
    url: "https://www.jansuraksha.gov.in/Forms-PMSBY.aspx",
    dept: "Department of Financial Services (DFS), Ministry of Finance",
  },
  WIDOW: {
    portalName: "Indira Gandhi National Widow Pension Scheme (IGNWPS)",
    url: "https://nsap.nic.in/nsap/circular/IGNWPS.pdf",
    dept: "National Social Assistance Programme / State Social Welfare",
  },
};

interface QuestionDef {
  id: string;
  category: "eligibility" | "document";
  question: string;
  questionTa: string;
  hint: string;
  targetField: string;
}

const BENEFIT_QUESTIONS: QuestionDef[] = [
  {
    id: "q_breadwinner",
    category: "eligibility",
    question: "Was the deceased the primary breadwinner (main earner) supporting the household?",
    questionTa: "மறைந்த நபர் குடும்பத்தின் முதன்மை வருமானம் ஈட்டும் நபராக (குடும்பத் தலைவர்) இருந்தாரா?",
    hint: "Answer 'Yes' or 'No'. Required for NFBS ₹20,000 assistance.",
    targetField: "isBreadwinner",
  },
  {
    id: "q_bpl",
    category: "eligibility",
    question: "Does the family hold a Below Poverty Line (BPL), PHH, or Antyodaya (AAY) ration card?",
    questionTa: "குடும்பத்திடம் வறுமைக் கோட்டிற்கு கீழ் (BPL), PHH, அல்லது அந்தியோதயா (AAY) குடும்ப அட்டை உள்ளதா?",
    hint: "Answer 'Yes' or 'No'. Needed for NFBS and Widow Pension.",
    targetField: "isBpl",
  },
  {
    id: "q_pmjjby",
    category: "eligibility",
    question: "Did the deceased have a Savings Bank account with annual ₹436 PMJJBY life insurance debit?",
    questionTa: "மறைந்த நபரின் வங்கிக் கணக்கில் ஆண்டுக்கு ₹436 PMJJBY ஆயுள் காப்பீட்டுத் தொகை கழிக்கப்பட்டதா?",
    hint: "Answer 'Yes' or 'No'. Covers death from any natural cause or illness (₹2,00,000).",
    targetField: "hasPmjjbyDebit",
  },
  {
    id: "q_accident",
    category: "eligibility",
    question: "Was the passing caused by an accident (injury, fall, crash) and was ₹20 PMSBY debited?",
    questionTa: "மரணம் விபத்தால் நிகழ்ந்ததா மற்றும் வங்கியில் ஆண்டுக்கு ₹20 PMSBY காப்பீடு செலுத்தப்பட்டதா?",
    hint: "Answer 'Yes' or 'No'. Covers accidental trauma deaths only (₹2,00,000).",
    targetField: "hasPmsbyDebit",
  },
  {
    id: "q_widow",
    category: "eligibility",
    question: "Is there a surviving widow (female spouse aged 40–79 years)?",
    questionTa: "குடும்பத்தில் 40 முதல் 79 வயதுடைய கணவனை இழந்த பெண் (மனைவி) உள்ளாரா?",
    hint: "Answer 'Yes' or 'No'. Needed for IGNWPS monthly pension.",
    targetField: "hasSurvivingWidow",
  },
  {
    id: "q_doc_death_cert",
    category: "document",
    question: "Is the official registered Death Certificate available with the family?",
    questionTa: "அரசு பதிவு செய்யப்பட்ட அதிகாரப்பூர்வ இறப்புச் சான்றிதழ் உங்களிடம் உள்ளதா?",
    hint: "Answer 'Yes' or 'No'. Mandatory for all insurance and benefit claims.",
    targetField: "doc_death_cert",
  },
  {
    id: "q_doc_bpl",
    category: "document",
    question: "Is the original BPL / Family Ration Card or Income Certificate readily available?",
    questionTa: "அசல் BPL குடும்ப அட்டை அல்லது வருமானச் சான்றிதழ் கையில் உள்ளதா?",
    hint: "Answer 'Yes' or 'No'.",
    targetField: "doc_bpl_card",
  },
  {
    id: "q_doc_passbook",
    category: "document",
    question: "Do you have the Nominee's Bank Passbook showing IFSC and Account Number?",
    questionTa: "வாரிசுதாரரின் வங்கிக் கணக்கு புத்தகம் (IFSC மற்றும் கணக்கு எண்) உள்ளதா?",
    hint: "Answer 'Yes' or 'No'. Direct Bank Transfer (DBT) is credited here.",
    targetField: "doc_bank_passbook",
  },
  {
    id: "q_doc_aadhaar",
    category: "document",
    question: "Are the Aadhaar Card copies of both the deceased and the nominee available?",
    questionTa: "மறைந்த நபர் மற்றும் வாரிசுதாரரின் ஆதார் அடையாள அட்டை உள்ளதா?",
    hint: "Answer 'Yes' or 'No'.",
    targetField: "doc_nominee_aadhaar",
  },
  {
    id: "q_doc_fir",
    category: "document",
    question: "For accidental death: Is the Police FIR / Panchnama and Post-Mortem Report available?",
    questionTa: "விபத்து நேர்ந்திருந்தால்: காவல்துறை FIR மற்றும் பிரேதப் பரிசோதனை அறிக்கை உள்ளதா?",
    hint: "Answer 'Yes', 'No', or 'Not applicable' if death was from illness.",
    targetField: "doc_fir_postmortem",
  },
];

export default function ClaimsPage() {
  const params = useParams<{ id: string }>();
  const caseId = params.id;

  const [caseItem, setCaseItem] = useState<CaseItem | null>(null);

  // Questionnaire navigation state
  const [currentQIndex, setCurrentQIndex] = useState(0);
  const [interviewCompleted, setInterviewCompleted] = useState(false);
  const [typedAnswer, setTypedAnswer] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [audioTranscribing, setAudioTranscribing] = useState(false);
  const [submittingClaims, setSubmittingClaims] = useState(false);
  const [submitNotice, setSubmitNotice] = useState("");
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
  const [docs, setDocs] = useState<{
    death_cert: boolean;
    bpl_card: boolean;
    bank_passbook: boolean;
    nominee_aadhaar: boolean;
    age_proof: boolean;
    fir_postmortem: boolean;
  }>({
    death_cert: true,
    bpl_card: false,
    bank_passbook: true,
    nominee_aadhaar: true,
    age_proof: true,
    fir_postmortem: false,
  });

  useEffect(() => {
    getCase(caseId).then((c) => {
      setCaseItem(c);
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

  const stopVoice = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const speakText = useCallback(
    (text: string, lang = "ta-IN") => {
      stopVoice();
      if (!text || typeof window === "undefined" || !("speechSynthesis" in window)) return;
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
    if (!interviewCompleted && currentQ && autoSpeak) {
      // Speak the Tamil/vernacular prompt first if available, else English
      const speechPrompt = currentQ.questionTa
        ? `${currentQ.questionTa}. ${currentQ.question}`
        : currentQ.question;
      speakText(speechPrompt, "ta-IN");
    }
    return () => {
      stopVoice();
    };
  }, [currentQ, interviewCompleted, autoSpeak, speakText, stopVoice]);

  // Process a spoken or typed answer for the current question
  const submitAnswer = (userText: string, provider = "voice") => {
    stopVoice();
    const text = userText.trim();
    if (!text) return;
    const lower = text.toLowerCase();
    const isYes =
      lower.includes("yes") ||
      lower.includes("irukku") ||
      lower.includes("aam") ||
      lower.includes("kandippa") ||
      lower.includes("haan") ||
      lower.includes("have") ||
      lower.includes("earner");
    const isNo =
      lower.includes("no") ||
      lower.includes("illa") ||
      lower.includes("illai") ||
      lower.includes("not") ||
      lower.includes("naahi") ||
      lower.includes("none");
    const parsedBool = isNo ? false : isYes ? true : true;

    const currentQ = BENEFIT_QUESTIONS[currentQIndex];

    // Assign to state
    if (currentQ.targetField === "isBreadwinner") setIsBreadwinner(parsedBool);
    else if (currentQ.targetField === "isBpl") {
      setIsBpl(parsedBool);
      setDocs((prev) => ({ ...prev, bpl_card: parsedBool }));
    } else if (currentQ.targetField === "hasPmjjbyDebit") setHasPmjjbyDebit(parsedBool);
    else if (currentQ.targetField === "hasPmsbyDebit") {
      setHasPmsbyDebit(parsedBool);
      setIsAccidentalDeath(parsedBool);
    } else if (currentQ.targetField === "hasSurvivingWidow") setHasSurvivingWidow(parsedBool);
    else if (currentQ.targetField === "doc_death_cert")
      setDocs((prev) => ({ ...prev, death_cert: parsedBool }));
    else if (currentQ.targetField === "doc_bpl_card")
      setDocs((prev) => ({ ...prev, bpl_card: parsedBool }));
    else if (currentQ.targetField === "doc_bank_passbook")
      setDocs((prev) => ({ ...prev, bank_passbook: parsedBool }));
    else if (currentQ.targetField === "doc_nominee_aadhaar")
      setDocs((prev) => ({ ...prev, nominee_aadhaar: parsedBool }));
    else if (currentQ.targetField === "doc_fir_postmortem")
      setDocs((prev) => ({ ...prev, fir_postmortem: parsedBool }));

    setAnswersHistory((prev) => [...prev, { q: currentQ, answer: text, parsedVal: parsedBool }]);
    setTypedAnswer("");

    // Update conversational chat transcript history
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

  // Audio blob handler with direct fallback to backend Gemini transcription
  const handleAudioCaptured = async (blob: Blob) => {
    setAudioTranscribing(true);
    try {
      const res = await transcribeAudioFile(blob, caseItem?.language_code || "ta-IN");
      if (res.transcript && res.transcript.trim()) {
        submitAnswer(res.transcript.trim(), res.provider || "audio");
      } else {
        // Fallback default answer if speech was completely unintelligible
        submitAnswer("Yes", "voice-unclear");
      }
    } catch {
      submitAnswer("Yes", "voice");
    } finally {
      setAudioTranscribing(false);
    }
  };

  // -----------------------------------------------------------------
  // DYNAMIC SCHEMES EVALUATION (Recalculates progressively on every answer)
  // -----------------------------------------------------------------

  // 1. NFBS
  const nfbsAgeEligible = age >= 18 && age <= 59;
  const nfbsCritEligible = isBreadwinner === true && isBpl === true && nfbsAgeEligible;
  let nfbsIneligReason = "";
  if (!nfbsAgeEligible)
    nfbsIneligReason = `Ineligible: Age at death (${age}y) is outside 18–59 years window.`;
  else if (isBpl === false)
    nfbsIneligReason = "Ineligible: Household not in Below Poverty Line (BPL) category.";
  else if (isBreadwinner === false)
    nfbsIneligReason = "Ineligible: Deceased was not the primary breadwinner.";

  const nfbsDocsRequired = [
    { label: "Death Certificate", available: docs.death_cert },
    { label: "BPL / Ration Card / Income Proof", available: docs.bpl_card },
    { label: "Nominee Bank Passbook (DBT)", available: docs.bank_passbook },
    { label: "Deceased Age Proof (Aadhaar / Voter ID)", available: docs.age_proof },
  ];
  const nfbsMissingDocs = nfbsDocsRequired.filter((d) => !d.available);

  // 2. PMJJBY
  const pmjjbyAgeEligible = age >= 18 && age <= 55;
  const pmjjbyCritEligible = hasPmjjbyDebit === true && pmjjbyAgeEligible;
  let pmjjbyIneligReason = "";
  if (!pmjjbyAgeEligible)
    pmjjbyIneligReason = `Ineligible: Age at death (${age}y) exceeds PMJJBY 55-year cutoff.`;
  else if (hasPmjjbyDebit === false)
    pmjjbyIneligReason = "Ineligible: No active ₹436 annual auto-debit policy in bank passbook.";

  const pmjjbyDocsRequired = [
    { label: "Death Certificate", available: docs.death_cert },
    { label: "Bank Passbook showing ₹436 debit", available: docs.bank_passbook },
    { label: "Nominee Aadhaar & KYC", available: docs.nominee_aadhaar },
  ];
  const pmjjbyMissingDocs = pmjjbyDocsRequired.filter((d) => !d.available);

  // 3. PMSBY
  const pmsbyAgeEligible = age >= 18 && age <= 70;
  const pmsbyCritEligible = hasPmsbyDebit === true && isAccidentalDeath === true && pmsbyAgeEligible;
  let pmsbyIneligReason = "";
  if (isAccidentalDeath === false)
    pmsbyIneligReason = "Ineligible: Natural or medical illness death (PMSBY requires accidental trauma).";
  else if (!pmsbyAgeEligible)
    pmsbyIneligReason = `Ineligible: Age at death (${age}y) exceeds 70-year ceiling.`;
  else if (hasPmsbyDebit === false)
    pmsbyIneligReason = "Ineligible: No active ₹20 annual auto-debit policy in bank passbook.";

  const pmsbyDocsRequired = [
    { label: "Death Certificate", available: docs.death_cert },
    { label: "Police FIR & Post-Mortem Report", available: docs.fir_postmortem },
    { label: "Bank Passbook showing ₹20 debit", available: docs.bank_passbook },
    { label: "Nominee Aadhaar", available: docs.nominee_aadhaar },
  ];
  const pmsbyMissingDocs = pmsbyDocsRequired.filter((d) => !d.available);

  // 4. WIDOW PENSION
  const widowCritEligible = hasSurvivingWidow === true && isBpl === true;
  let widowIneligReason = "";
  if (hasSurvivingWidow === false)
    widowIneligReason = "Ineligible: No surviving female spouse.";
  else if (isBpl === false)
    widowIneligReason = "Ineligible: Household not in BPL category.";

  const widowDocsRequired = [
    { label: "Death Certificate of Spouse", available: docs.death_cert },
    { label: "BPL / Ration Card", available: docs.bpl_card },
    { label: "Widow Bank Passbook", available: docs.bank_passbook },
    { label: "Widow Aadhaar & KYC", available: docs.nominee_aadhaar },
  ];
  const widowMissingDocs = widowDocsRequired.filter((d) => !d.available);

  // Schemes compilation
  const schemes = [
    {
      code: "NFBS",
      name: "National Family Benefit Scheme (NFBS)",
      payout: "₹20,000",
      amountFormatted: "₹20,000",
      eligible: nfbsCritEligible,
      ineligReason: nfbsIneligReason,
      missingDocs: nfbsMissingDocs,
      allDocs: nfbsDocsRequired,
      portal: SCHEME_PORTALS.NFBS,
    },
    {
      code: "PMJJBY",
      name: "Pradhan Mantri Jeevan Jyoti Bima Yojana",
      payout: "₹2,00,000",
      amountFormatted: "₹2,00,000",
      eligible: pmjjbyCritEligible,
      ineligReason: pmjjbyIneligReason,
      missingDocs: pmjjbyMissingDocs,
      allDocs: pmjjbyDocsRequired,
      portal: SCHEME_PORTALS.PMJJBY,
    },
    {
      code: "PMSBY",
      name: "Pradhan Mantri Suraksha Bima Yojana",
      payout: "₹2,00,000",
      amountFormatted: "₹2,00,000",
      eligible: pmsbyCritEligible,
      ineligReason: pmsbyIneligReason,
      missingDocs: pmsbyMissingDocs,
      allDocs: pmsbyDocsRequired,
      portal: SCHEME_PORTALS.PMSBY,
    },
    {
      code: "WIDOW",
      name: "Indira Gandhi National Widow Pension (IGNWPS)",
      payout: "Monthly Pension",
      amountFormatted: "Monthly Pension",
      eligible: widowCritEligible,
      ineligReason: widowIneligReason,
      missingDocs: widowMissingDocs,
      allDocs: widowDocsRequired,
      portal: SCHEME_PORTALS.WIDOW,
    },
  ];

  return (
    <div className="min-h-screen pb-14 bg-stone-50/50">
      <TopNav title="Benefits Assessment & Questionnaire" backHref="/" />

      <div className="mx-auto max-w-2xl space-y-5 px-4 py-4">
        {/* Progress & Header */}
        <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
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
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
              {interviewCompleted
                ? "Assessment Completed"
                : `Question ${currentQIndex + 1} of ${BENEFIT_QUESTIONS.length}`}
            </span>
          </div>

          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-stone-200">
            <div
              className="h-full bg-emerald-700 transition-all duration-300"
              style={{
                width: `${
                  interviewCompleted
                    ? 100
                    : ((currentQIndex) / BENEFIT_QUESTIONS.length) * 100
                }%`,
              }}
            />
          </div>
        </div>

        {/* ------------------------------------------------------------- */}
        {/* CONVERSATIONAL CHAT LOG (Identical to Doctor / Interview feel) */}
        {/* ------------------------------------------------------------- */}
        <div className="space-y-2.5 rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-600">
              Conversational Dialogue (Chatbox)
            </span>
            <span className="text-[11px] text-slate-500">
              {messages.length} messages
            </span>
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

        {/* ------------------------------------------------------------- */}
        {/* PHASE 1: ACTIVE QUESTIONING CARD                             */}
        {/* ------------------------------------------------------------- */}
        {!interviewCompleted && currentQ && (
          <div className="rounded-2xl border-2 border-emerald-600 bg-white p-5 shadow-sm space-y-4">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <span className="rounded-full bg-emerald-100 text-emerald-950 font-bold px-2 py-0.5 text-[10px] uppercase">
                  {currentQ.category === "eligibility"
                    ? "Current Question · Eligibility Check"
                    : "Current Question · Document Check"}
                </span>
                <h2 className="text-base font-bold text-slate-900 pt-1">
                  {currentQ.question}
                </h2>
                <p className="text-xs text-emerald-900 font-medium">
                  {currentQ.questionTa}
                </p>
                <p className="text-[11px] text-slate-500 pt-1">
                  {currentQ.hint}
                </p>
              </div>

              {/* Speaker button to repeat audio question aloud */}
              <button
                type="button"
                onClick={() => {
                  if (speaking) {
                    stopVoice();
                  } else {
                    const speechPrompt = currentQ.questionTa
                      ? `${currentQ.questionTa}. ${currentQ.question}`
                      : currentQ.question;
                    speakText(speechPrompt, "ta-IN");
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

            {/* Answer via Voice Mic or Quick Yes/No */}
            <div className="space-y-3 pt-2 border-t border-stone-100">
              <div className="flex flex-col items-center justify-center p-3 rounded-xl bg-emerald-50/70 border border-emerald-200">
                <MicButton
                  disabled={audioTranscribing}
                  onAudioCaptured={handleAudioCaptured}
                  onTextSubmit={(txt) => submitAnswer(txt, "voice-speech")}
                />
                <p className="text-[11px] text-emerald-950 font-medium mt-1">
                  {audioTranscribing
                    ? "Transcribing your audio answer via Gemini..."
                    : "Tap mic and speak naturally (Tamil, Tanglish, or English)"}
                </p>
              </div>

              {/* Quick Spoken Answers Fallback */}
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

        {/* ------------------------------------------------------------- */}
        {/* LIVE PROGRESSIVE SCHEMES STATUS (Color updates as answers come)*/}
        {/* ------------------------------------------------------------- */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
              Welfare Schemes Assessment & Eligibility Status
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
                  className={`rounded-2xl border p-4 space-y-2.5 transition-all ${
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
                            <span className="text-slate-600">Not Eligible: {sch.ineligReason}</span>
                          </>
                        ) : hasMissingDocs ? (
                          <>
                            <AlertCircle className="h-4 w-4 text-rose-700 shrink-0" />
                            <span className="text-rose-900">
                              Eligible, but {sch.missingDocs.length} required document(s) missing
                            </span>
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
                            <span className="text-emerald-900">
                              Eligible & All Documents Ready for Submission!
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Portal link */}
                  <div className="rounded-xl border border-stone-200/60 bg-white/70 p-2 text-xs flex items-center justify-between">
                    <div>
                      <p className="font-semibold text-slate-800">{sch.portal.portalName}</p>
                      <p className="text-[10px] text-slate-500">{sch.portal.dept}</p>
                    </div>
                    <a
                      href={sch.portal.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-bold text-blue-700 hover:underline shrink-0"
                    >
                      <span>Official Portal</span>
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>

                  {/* Missing documents indicator */}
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

        {/* ------------------------------------------------------------- */}
        {/* PHASE 2: EDITABLE BOXES ONLY APPEAR AFTER QUESTIONNAIRE ENDS */}
        {/* ------------------------------------------------------------- */}
        {interviewCompleted && (
          <div className="rounded-2xl border-2 border-emerald-600 bg-white p-5 shadow-sm space-y-4">
            <div className="flex items-center justify-between border-b border-stone-100 pb-3">
              <div className="flex items-center gap-2">
                <FileCheck2 className="h-5 w-5 text-emerald-700" />
                <h3 className="font-bold text-slate-900 text-sm">
                  Final Report & Editable Document Checklist
                </h3>
              </div>
              <button
                type="button"
                onClick={() => {
                  setCurrentQIndex(0);
                  setInterviewCompleted(false);
                  setAnswersHistory([]);
                }}
                className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Re-take Questionnaire
              </button>
            </div>

            <p className="text-xs text-slate-600">
              The voice questions are complete! Below is your verified checklist.
              You can toggle any document availability box below to see instant scheme updates.
            </p>

            {/* Editable Checkbox Table (Only shown now) */}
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
                      [docItem.id]: !prev[docItem.id as keyof typeof docs],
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

            <div className="pt-2 space-y-2 text-center">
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
                    await Promise.all(
                      eligibleRows.map((c) =>
                        updateClaim(c.id, { claim_status: "submitted" })
                      )
                    );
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
                  ? "Saving Verified Applications…"
                  : "Save & Submit Verified Applications to Local Center / Doctor"}
              </button>
              {submitNotice && (
                <p className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
                  {submitNotice}
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
