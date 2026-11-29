import { CauseCandidate } from "@/lib/types";

const SUPPORT_STYLE: Record<string, string> = {
  strong: "bg-emerald-100 text-emerald-900",
  moderate: "bg-amber-100 text-amber-900",
  weak: "bg-stone-200 text-slate-700",
  none: "bg-stone-100 text-slate-500",
};

const SUPPORT_LABEL: Record<string, string> = {
  strong: "Strong support",
  moderate: "Moderate support",
  weak: "Weak support",
  none: "No suggestion",
};

/** One suggested cause: ICD-10, how well the answers support it (or a real probability), and why. */
export default function CauseCandidateItem({ c }: { c: CauseCandidate }) {
  const hasProbability = typeof c.probability === "number";
  return (
    <div className="min-w-0 pr-2">
      <p className="font-semibold text-slate-900">{c.cause}</p>
      <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
        <span>
          ICD-10: <b>{c.icd10}</b>
        </span>
        {hasProbability && <span>· Probability: {Math.round((c.probability as number) * 100)}%</span>}
        {c.support && (
          <span className={`rounded-full px-2 py-0.5 font-medium ${SUPPORT_STYLE[c.support] ?? SUPPORT_STYLE.none}`}>
            {SUPPORT_LABEL[c.support] ?? c.support}
          </span>
        )}
      </p>
      {c.matched_findings && c.matched_findings.length > 0 && (
        <p className="mt-1 text-[11px] text-slate-600">
          <span className="font-medium text-slate-700">Based on:</span> {c.matched_findings.join(" · ")}
        </p>
      )}
      {c.rationale && <p className="mt-1 text-[11px] text-slate-600">{c.rationale}</p>}
    </div>
  );
}
