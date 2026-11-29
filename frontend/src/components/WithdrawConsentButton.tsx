"use client";

import { useState } from "react";
import { ShieldOff } from "lucide-react";
import { withdrawConsent } from "@/lib/api";
import { purgeQueuedTurnsForCase } from "@/lib/offlineQueue";

interface Props {
  caseId: string;
  onWithdrawn: () => void;
  className?: string;
}

export default function WithdrawConsentButton({ caseId, onWithdrawn, className }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async () => {
    const sure = window.confirm(
      "Withdraw consent for this case?\n\nThe conversation will stop and all recorded audio will be deleted. This cannot be undone."
    );
    if (!sure) return;
    setBusy(true);
    setError("");
    try {
      await withdrawConsent(caseId);
      await purgeQueuedTurnsForCase(caseId); // also drop any replies still waiting on this device
      onWithdrawn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not withdraw consent");
      setBusy(false);
    }
  };

  return (
    <div className={className}>
      <button
        type="button"
        disabled={busy}
        onClick={run}
        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-40"
      >
        <ShieldOff className="h-3.5 w-3.5" /> Withdraw consent &amp; delete audio
      </button>
      {error && <p className="mt-1 text-[11px] text-rose-700">{error}</p>}
    </div>
  );
}
