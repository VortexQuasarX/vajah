export interface SchemePortal {
  portalName: string;
  url: string;
  dept: string;
}

export const SCHEME_PORTALS: Record<string, SchemePortal> = {
  NFBS: {
    portalName: "NSAP Official Portal",
    url: "https://nsap.nic.in/",
    dept: "Ministry of Rural Development",
  },
  PMJJBY: {
    portalName: "JanSuraksha Portal",
    url: "https://www.jansuraksha.gov.in/",
    dept: "Department of Financial Services",
  },
  PMSBY: {
    portalName: "JanSuraksha Portal",
    url: "https://www.jansuraksha.gov.in/",
    dept: "Department of Financial Services",
  },
  WIDOW: {
    portalName: "e-Sevai / NSAP Portal",
    url: "https://nsap.nic.in/",
    dept: "Social Welfare Department",
  },
};

export interface QuestionDef {
  id: string;
  category: "eligibility" | "document";
  question: string;
  questionTa: string;
  hint: string;
  targetField: string;
}

export const BENEFIT_QUESTIONS: QuestionDef[] = [
  {
    id: "q_breadwinner",
    category: "eligibility",
    question: "Was the deceased person the primary breadwinner (main earner) of the family?",
    questionTa: "இறந்தவர் குடும்பத்தில் முக்கியமாக சம்பாதிப்பவரா (Main Earner)?",
    hint: "Say 'Yes' / 'Aam' or 'No' / 'Illa'",
    targetField: "isBreadwinner",
  },
  {
    id: "q_bpl",
    category: "eligibility",
    question: "Does the family hold a BPL (Below Poverty Line) or Antyodaya Ration Card?",
    questionTa: "குடும்பத்திடம் BPL அல்லது அந்த்யோதயா ரேஷன் கார்டு உள்ளதா?",
    hint: "Required for NFBS (₹20,000) and Widow Pension",
    targetField: "isBpl",
  },
  {
    id: "q_pmjjby",
    category: "eligibility",
    question: "Did their bank account have a ₹436 annual deduction for PMJJBY life insurance?",
    questionTa: "அவர்களின் வங்கி கணக்கில் PMJJBY ஆயுள் காப்பீட்டுக்காக ₹436 பிடித்தம் செய்யப்பட்டுள்ளதா?",
    hint: "Covers death due to any natural or medical cause (₹2,00,000)",
    targetField: "hasPmjjbyDebit",
  },
  {
    id: "q_pmsby",
    category: "eligibility",
    question: "Did their bank account have a ₹20 deduction for PMSBY accidental insurance?",
    questionTa: "விபத்து காப்பீடான PMSBY திட்டத்திற்காக வங்கியில் ₹20 பிடித்தம் செய்யப்பட்டுள்ளதா?",
    hint: "Covers accidental death (₹2,00,000)",
    targetField: "hasPmsbyDebit",
  },
  {
    id: "q_widow",
    category: "eligibility",
    question: "Is there a surviving widow (spouse) in the family?",
    questionTa: "குடும்பத்தில் இறந்தவரின் மனைவி (விதவை) உள்ளாரா?",
    hint: "Required for monthly Widow Pension",
    targetField: "hasSurvivingWidow",
  },
  {
    id: "q_doc_death_cert",
    category: "document",
    question: "Do you currently have the Official Death Certificate in hand?",
    questionTa: "இறப்புச் சான்றிதழ் (Death Certificate) தற்போது கையில் உள்ளதா?",
    hint: "Essential for all government welfare claims",
    targetField: "doc_death_cert",
  },
  {
    id: "q_doc_bpl_card",
    category: "document",
    question: "Is the BPL / Ration Card or Income Certificate physically available?",
    questionTa: "BPL / ரேஷன் கார்டு அல்லது வருமான சான்றிதழ் தற்போது உள்ளதா?",
    hint: "Needed for NFBS & Widow Pension",
    targetField: "doc_bpl_card",
  },
  {
    id: "q_doc_passbook",
    category: "document",
    question: "Do you have the nominee's Bank Passbook (for DBT transfer)?",
    questionTa: "நியமனதாரரின் (Nominee) வங்கி பாஸ்புக் உள்ளதா?",
    hint: "Required for direct bank transfer of benefit funds",
    targetField: "doc_bank_passbook",
  },
  {
    id: "q_doc_aadhaar",
    category: "document",
    question: "Do you have the Nominee's Aadhaar Card ready?",
    questionTa: "நியமனதாரரின் ஆதார் கார்டு (Aadhaar) உள்ளதா?",
    hint: "Required for KYC verification",
    targetField: "doc_nominee_aadhaar",
  },
  {
    id: "q_doc_fir",
    category: "document",
    question: "For accidental death (PMSBY), do you have the Police FIR and Post-Mortem report?",
    questionTa: "விபத்து மரணத்திற்கான காவல்துறை FIR மற்றும் உடற்கூராய்வு அறிக்கை உள்ளதா?",
    hint: "Say 'No' if natural death or documents not issued",
    targetField: "doc_fir_postmortem",
  },
];

export interface BenefitDocsState {
  death_cert: boolean;
  bpl_card: boolean;
  bank_passbook: boolean;
  nominee_aadhaar: boolean;
  age_proof: boolean;
  fir_postmortem: boolean;
}

export interface EvaluatedScheme {
  code: string;
  name: string;
  payout: string;
  amountFormatted: string;
  eligible: boolean;
  ineligReason: string;
  missingDocs: { label: string; available: boolean }[];
  allDocs: { label: string; available: boolean }[];
  portal: SchemePortal;
}

export function parseBenefitVoiceReply(userText: string): boolean {
  const lower = userText.trim().toLowerCase();
  const isNo =
    /\b(no|nope|not|never|none|illa|illai|naahi)\b/.test(lower) ||
    lower.includes("இல்லை") ||
    lower.includes("இல்ல") ||
    lower.includes("illa");
  if (isNo) return false;
  const isYes =
    /\b(yes|yeah|sure|aam|aama|kandippa|haan|have|irukku|irundhuchu|earner)\b/.test(lower) ||
    lower.includes("ஆம்") ||
    lower.includes("ஆமா") ||
    lower.includes("இருக்கு");
  return isYes ? true : true;
}

export function evaluateBenefitSchemes(input: {
  age: number;
  isBreadwinner: boolean | null;
  isBpl: boolean | null;
  hasPmjjbyDebit: boolean | null;
  hasPmsbyDebit: boolean | null;
  isAccidentalDeath: boolean | null;
  hasSurvivingWidow: boolean | null;
  docs: BenefitDocsState;
}): EvaluatedScheme[] {
  const {
    age,
    isBreadwinner,
    isBpl,
    hasPmjjbyDebit,
    hasPmsbyDebit,
    isAccidentalDeath,
    hasSurvivingWidow,
    docs,
  } = input;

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

  return [
    {
      code: "NFBS",
      name: "National Family Benefit Scheme (NFBS)",
      payout: "₹20,000",
      amountFormatted: "₹20,000",
      eligible: nfbsCritEligible,
      ineligReason: nfbsIneligReason,
      missingDocs: nfbsDocsRequired.filter((d) => !d.available),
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
      missingDocs: pmjjbyDocsRequired.filter((d) => !d.available),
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
      missingDocs: pmsbyDocsRequired.filter((d) => !d.available),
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
      missingDocs: widowDocsRequired.filter((d) => !d.available),
      allDocs: widowDocsRequired,
      portal: SCHEME_PORTALS.WIDOW,
    },
  ];
}
