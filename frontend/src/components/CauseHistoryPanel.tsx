"use client";

import { useState } from "react";
import { History } from "lucide-react";
import { CauseSignature } from "@/lib/types";

interface Props {
  history: CauseSignature[];
  canAmend: boolean;
  onAmend: (payload: { final_cause: string; final_icd10: string; amendment_reason: string }) => Promise<void>;
}

function when(iso: string): string {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return d.toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export default function CauseHistoryPanel({ history, canAmend, onAmend }: Props) {
  const [open, setOpen] = useState(false);
  const [cause, setCause] = useState("");
  const [icd, setIcd] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      await onAmend({ final_cause: cause.trim(), final_icd10: icd.trim(), amendment_reason: reason.trim() });
      setOpen(false);
      setCause("");
      setIcd("");
      setReason("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not amend");
    } finally {
      setBusy(false);
    }
  };

  const latest = history[history.length - 1];

  return (
    <div className="no-print space-y-3 rounded-2xl border border-stone-200 bg-white p-4 shadow-xs">
      <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
        <History className="h-4 w-4 text-slate-500" />
        <span>Signature history ({history.length})</span>
      </div>
      <ol className="space-y-2">
        {history.map((h) => (
          <li
            key={h.version}
            className={`rounded-xl border p-3 text-xs ${
              h === latest ? "border-emerald-300 bg-emerald-50/60" : "border-stone-200 bg-stone-50"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-900">
                v{h.version} · {h.action === "sign" ? "Original signature" : "Amendment"}
                {h === latest && <span className="ml-1.5 rounded-full bg-emerald-700 px-1.5 py-0.5 text-[10px] text-white">current</span>}
              </span>
            </div>
            <p className="mt-1 text-slate-800">
              {h.final_cause} <span className="text-slate-500">(ICD-10 {h.final_icd10})</span>
            </p>
            {h.amendment_reason && <p className="mt-1 text-slate-700">Reason: {h.amendment_reason}</p>}
            <p className="mt-1 text-[11px] text-slate-500">
              {h.signed_by_name} · {when(h.signed_at)}
            </p>
          </li>
        ))}
      </ol>

      {canAmend &&
        (!open ? (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="w-full rounded-xl border border-slate-300 bg-white py-2 text-xs font-semibold text-slate-800 hover:bg-stone-50"
          >
            Amend signed cause of death…
          </button>
        ) : (
          <div className="space-y-2 rounded-xl border border-amber-300 bg-amber-50/60 p-3">
            <p className="text-[11px] text-amber-950">
              The earlier signature stays on record. Your amendment is added as a new version with your name and the
              reason below.
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                value={cause}
                onChange={(e) => setCause(e.target.value)}
                placeholder="Corrected cause of death"
                className="rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
              />
              <input
                value={icd}
                onChange={(e) => setIcd(e.target.value)}
                placeholder="ICD-10 (e.g. I64)"
                className="rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
              />
            </div>
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Reason for amendment (required)"
              className="w-full rounded-xl border border-stone-300 px-3 py-2 text-xs focus:border-emerald-600 focus:outline-none"
            />
            {error && <p className="text-xs text-rose-600">{error}</p>}
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy || cause.trim().length < 2 || icd.trim().length < 2 || reason.trim().length < 5}
                onClick={submit}
                className="flex-1 rounded-xl bg-slate-900 py-2 text-xs font-semibold text-white hover:bg-black disabled:opacity-40"
              >
                Record amendment
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => setOpen(false)}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-xs font-medium text-slate-700"
              >
                Cancel
              </button>
            </div>
          </div>
        ))}
    </div>
  );
}
