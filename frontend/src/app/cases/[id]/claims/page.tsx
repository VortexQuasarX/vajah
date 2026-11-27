"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { CheckSquare, IndianRupee, Printer, Save, Square } from "lucide-react";
import TopNav from "@/components/TopNav";
import AudioPlayer from "@/components/AudioPlayer";
import MicButton from "@/components/MicButton";
import { assessClaims, assessClaimsVoice, getCase, listClaims, updateClaim } from "@/lib/api";
import { BenefitClaim, CaseItem } from "@/lib/types";

const BENEFITS_INTRO_TEXT =
  "Let us check which government support schemes the family may be eligible for. Final eligibility is confirmed after document verification.";

export default function ClaimsPage() {
  const params = useParams<{ id: string }>();
  const caseId = params.id;

  const [caseItem, setCaseItem] = useState<CaseItem | null>(null);
  const [claims, setClaims] = useState<BenefitClaim[]>([]);
  const [isMainEarner, setIsMainEarner] = useState(true);
  const [hasBplCard, setHasBplCard] = useState(true);
  const [hasPmjjby, setHasPmjjby] = useState(true);
  const [hasPmsby, setHasPmsby] = useState(false);
  const [hasWidow, setHasWidow] = useState(true);
  const [bankName, setBankName] = useState("");
  const [busy, setBusy] = useState(false);
  const [savedClaimId, setSavedClaimId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const load = async () => {
      const [c, existing] = await Promise.all([getCase(caseId), listClaims(caseId)]);
      setCaseItem(c);
      setClaims(existing);
    };
    load();
  }, [caseId]);

  const handleAssess = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await assessClaims(caseId, {
        is_main_earner: isMainEarner,
        has_bpl_card: hasBplCard,
        has_pmjjby: hasPmjjby,
        has_pmsby: hasPmsby,
        has_widow: hasWidow,
        bank_name: bankName.trim() || undefined,
      });
      setClaims(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not evaluate claims");
    } finally {
      setBusy(false);
    }
  };

  const handleVoiceAssess = async (opts: { audioBlob?: Blob; textInput?: string }) => {
    setError("");
    setBusy(true);
    try {
      const res = await assessClaimsVoice(caseId, opts);
      setClaims(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not parse voice benefits");
    } finally {
      setBusy(false);
    }
  };

  const toggleDoc = async (claim: BenefitClaim, idx: number) => {
    const updatedDocs = claim.required_docs.map((d, i) =>
      i === idx ? { ...d, checked: !d.checked } : d
    );
    const updated = await updateClaim(claim.id, { required_docs: updatedDocs });
    setClaims((prev) => prev.map((c) => (c.id === claim.id ? updated : c)));
  };

  const updateFormField = (claimId: string, key: string, value: string) => {
    setClaims((prev) =>
      prev.map((c) =>
        c.id === claimId
          ? { ...c, prefilled_form: { ...c.prefilled_form, [key]: value } }
          : c
      )
    );
  };

  const saveFormFields = async (claim: BenefitClaim) => {
    const updated = await updateClaim(claim.id, { prefilled_form: claim.prefilled_form });
    setClaims((prev) => prev.map((c) => (c.id === claim.id ? updated : c)));
    setSavedClaimId(claim.id);
    setTimeout(() => setSavedClaimId(null), 2000);
  };

  const changeStatus = async (claim: BenefitClaim, status: "drafted" | "submitted" | "paid") => {
    const updated = await updateClaim(claim.id, { claim_status: status });
    setClaims((prev) => prev.map((c) => (c.id === claim.id ? updated : c)));
  };

  const totalLikely = claims
    .filter((c) => c.eligibility_status === "likely_eligible")
    .reduce((sum, c) => sum + c.amount_inr, 0);

  return (
    <div className="min-h-screen pb-10">
      <div className="no-print">
        <TopNav title="Benefits & Claims" backHref={`/cases/${caseId}/review`} />
      </div>

      <div className="space-y-4 px-4 py-4">
        <div className="no-print space-y-2 rounded-2xl border border-amber-200 bg-amber-50/70 p-3.5">
          <p className="text-xs leading-relaxed text-slate-800">{BENEFITS_INTRO_TEXT}</p>
          <div className="flex items-center justify-between">
            <AudioPlayer textHi={BENEFITS_INTRO_TEXT} lang="en-IN" autoPlay={false} />
            {claims.length > 0 && (
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-stone-100"
              >
                <Printer className="h-3.5 w-3.5" /> Print Packet
              </button>
            )}
          </div>
        </div>

        {claims.length > 0 && (
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50/80 p-3.5 text-xs text-emerald-950">
            <span className="font-semibold">Potential Support Identified:</span> ₹
            {totalLikely.toLocaleString("en-IN")} (likely eligible; final payout subject to bank/district verification).
          </div>
        )}

        <div className="no-print space-y-2 rounded-2xl border border-stone-200 bg-white p-4">
          <p className="text-xs font-semibold text-slate-700">
            Speak or type household & insurance details (Tamil / English / Tanglish):
          </p>
          <p className="text-[11px] text-slate-500">
            Example: &quot;Main earner, BPL card irukku, bank-la PMJJBY insurance irundhuchu, wife irukkanga&quot;
          </p>
          <MicButton
            disabled={busy}
            onAudioCaptured={(blob) => handleVoiceAssess({ audioBlob: blob })}
            onTextSubmit={(txt) => handleVoiceAssess({ textInput: txt })}
          />
          {error && <p className="text-xs text-rose-600">{error}</p>}
        </div>

        <form onSubmit={handleAssess} className="no-print space-y-3 rounded-2xl border border-stone-200 bg-white p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Or Confirm Manually ({caseItem?.deceased_name || "Case"})
          </h2>

          <div className="grid grid-cols-1 gap-2 text-xs text-slate-800">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={isMainEarner} onChange={(e) => setIsMainEarner(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Primary breadwinner of the family (Main Earner)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={hasBplCard} onChange={(e) => setHasBplCard(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Family has a BPL / Antyodaya ration card
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={hasPmjjby} onChange={(e) => setHasPmjjby(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Bank account had PMJJBY insurance (₹436/year)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={hasPmsby} onChange={(e) => setHasPmsby(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Bank account had PMSBY accident insurance (₹20/year)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={hasWidow} onChange={(e) => setHasWidow(e.target.checked)} className="h-4 w-4 accent-emerald-700" />
              Surviving spouse (widow) in the household
            </label>
          </div>

          <input
            value={bankName}
            onChange={(e) => setBankName(e.target.value)}
            placeholder="Bank name (e.g. Indian Bank / SBI)"
            className="w-full rounded-xl border border-stone-300 px-3 py-2 text-xs"
          />

          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-emerald-700 py-3 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
          >
            {busy ? "Checking…" : "Check Eligibility & Pre-fill Forms"}
          </button>
        </form>

        <div className="space-y-3">
          {claims.map((claim) => (
            <div key={claim.id} className="space-y-3 rounded-2xl border border-stone-200 bg-white p-4 print:break-inside-avoid">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">{claim.scheme_name}</h3>
                  <p className="mt-0.5 flex items-center text-xs font-semibold text-emerald-800">
                    <IndianRupee className="h-3.5 w-3.5" />
                    {claim.amount_inr.toLocaleString("en-IN")}
                    {claim.scheme_code === "WIDOW_PENSION" ? " / month" : ""}
                  </p>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                    claim.eligibility_status === "likely_eligible"
                      ? "bg-emerald-100 text-emerald-900"
                      : claim.eligibility_status === "needs_verification"
                      ? "bg-amber-100 text-amber-900"
                      : "bg-stone-100 text-slate-600"
                  }`}
                >
                  {claim.eligibility_status.replace("_", " ")}
                </span>
              </div>

              {claim.eligibility_reason && (
                <p className="text-xs text-slate-600">{claim.eligibility_reason}</p>
              )}

              <div className="space-y-1.5 rounded-xl bg-stone-50 p-3 text-[11px] text-slate-700">
                <div className="flex items-center justify-between">
                  <p className="font-semibold text-slate-600">Pre-filled Form (Editable):</p>
                  <button
                    type="button"
                    onClick={() => saveFormFields(claim)}
                    className="no-print inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800 border border-emerald-200 hover:bg-emerald-50"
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

              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  Document Checklist
                </p>
                {claim.required_docs.map((d, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => toggleDoc(claim, i)}
                    className="flex w-full items-center gap-2 text-left text-xs text-slate-700"
                  >
                    {d.checked ? (
                      <CheckSquare className="h-4 w-4 shrink-0 text-emerald-600" />
                    ) : (
                      <Square className="h-4 w-4 shrink-0 text-stone-400" />
                    )}
                    <span className={d.checked ? "text-slate-400 line-through" : ""}>{d.doc}</span>
                  </button>
                ))}
              </div>

              <div className="no-print flex items-center justify-between border-t border-stone-100 pt-2.5">
                <span className="text-xs font-medium text-slate-500">Claim Status:</span>
                <div className="flex gap-1.5">
                  {(["drafted", "submitted", "paid"] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => changeStatus(claim, st)}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold capitalize ${
                        claim.claim_status === st
                          ? "bg-slate-900 text-white"
                          : "bg-stone-100 text-slate-600 hover:bg-stone-200"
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
      </div>
    </div>
  );
}
