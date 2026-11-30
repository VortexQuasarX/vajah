"use client";

import { useState } from "react";
import { ShieldOff, Trash2 } from "lucide-react";
import { eraseCase, withdrawConsent } from "@/lib/api";
import { purgeQueuedTurnsForCase } from "@/lib/offlineQueue";

interface Props {
  caseId: string;
  canErase?: boolean;
  onWithdrawn: () => void;
  onErased?: () => void;
  className?: string;
}

export default function WithdrawConsentButton({
  caseId,
  canErase = false,
  onWithdrawn,
  onErased,
  className,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const runWithdraw = async () => {
    const sure = window.confirm(
      "Withdraw consent for this case?\n\nThe conversation will stop and all recorded audio will be deleted. This cannot be undone."
    );
    if (!sure) return;
    setBusy(true);
    setError("");
    try {
      await withdrawConsent(caseId);
      await purgeQueuedTurnsForCase(caseId);
      onWithdrawn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not withdraw consent");
      setBusy(false);
    }
  };

  const runErase = async () => {
    const sure = window.confirm(
      "Permanently erase this unsigned case, all transcripts, and all audio?\n\nThis removes the entire record and cannot be undone."
    );
    if (!sure) return;
    setBusy(true);
    setError("");
    try {
      await eraseCase(caseId);
      await purgeQueuedTurnsForCase(caseId);
      if (onErased) onErased();
      else onWithdrawn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not erase case data");
      setBusy(false);
    }
  };

  return (
    <div className={className}>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={runWithdraw}
          className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-40"
        >
          <ShieldOff className="h-3.5 w-3.5" /> Withdraw consent &amp; delete audio
        </button>
        {canErase && (
          <button
            type="button"
            disabled={busy}
            onClick={runErase}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-400 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-900 hover:bg-rose-100 disabled:opacity-40"
          >
            <Trash2 className="h-3.5 w-3.5" /> Erase full record
          </button>
        )}
      </div>
      {error && <p className="mt-1 text-[11px] text-rose-700">{error}</p>}
    </div>
  );
}
