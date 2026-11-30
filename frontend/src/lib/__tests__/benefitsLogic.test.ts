import { describe, expect, it } from "vitest";
import { evaluateBenefitSchemes, parseBenefitVoiceReply } from "../benefitsLogic";

describe("parseBenefitVoiceReply", () => {
  it("detects Tamil, Tanglish, and English negation even with affirmative words", () => {
    expect(parseBenefitVoiceReply("not earner")).toBe(false);
    expect(parseBenefitVoiceReply("No, BPL card illa")).toBe(false);
    expect(parseBenefitVoiceReply("இல்லை")).toBe(false);
  });

  it("detects Tamil, Tanglish, and English affirmations", () => {
    expect(parseBenefitVoiceReply("Yes, main earner")).toBe(true);
    expect(parseBenefitVoiceReply("Aam irukku")).toBe(true);
    expect(parseBenefitVoiceReply("ஆம்")).toBe(true);
  });
});

describe("evaluateBenefitSchemes", () => {
  it("marks NFBS, PMJJBY, and Widow Pension eligible for 45yo BPL PMJJBY breadwinner", () => {
    const schemes = evaluateBenefitSchemes({
      age: 45,
      isBreadwinner: true,
      isBpl: true,
      hasPmjjbyDebit: true,
      hasPmsbyDebit: false,
      isAccidentalDeath: false,
      hasSurvivingWidow: true,
      docs: {
        death_cert: true,
        bpl_card: true,
        bank_passbook: true,
        nominee_aadhaar: true,
        age_proof: true,
        fir_postmortem: false,
      },
    });
    const byCode = Object.fromEntries(schemes.map((s) => [s.code, s]));
    expect(byCode.NFBS.eligible).toBe(true);
    expect(byCode.NFBS.payout).toBe("₹20,000");
    expect(byCode.NFBS.missingDocs).toHaveLength(0);
    expect(byCode.PMJJBY.eligible).toBe(true);
    expect(byCode.PMSBY.eligible).toBe(false);
    expect(byCode.WIDOW.eligible).toBe(true);
  });

  it("enforces age cutoffs and flags missing documents accurately", () => {
    const schemes = evaluateBenefitSchemes({
      age: 62,
      isBreadwinner: true,
      isBpl: true,
      hasPmjjbyDebit: true,
      hasPmsbyDebit: true,
      isAccidentalDeath: true,
      hasSurvivingWidow: false,
      docs: {
        death_cert: true,
        bpl_card: false,
        bank_passbook: true,
        nominee_aadhaar: false,
        age_proof: true,
        fir_postmortem: false,
      },
    });
    const byCode = Object.fromEntries(schemes.map((s) => [s.code, s]));
    expect(byCode.NFBS.eligible).toBe(false);
    expect(byCode.PMJJBY.eligible).toBe(false);
    expect(byCode.PMSBY.eligible).toBe(true);
    expect(byCode.PMSBY.missingDocs.map((d) => d.label)).toEqual([
      "Police FIR & Post-Mortem Report",
      "Nominee Aadhaar",
    ]);
  });
});
