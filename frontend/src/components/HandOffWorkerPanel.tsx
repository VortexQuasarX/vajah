"use client";

import { FormEvent, useEffect, useState } from "react";
import { Users } from "lucide-react";
import { shareCase, unshareCase } from "@/lib/api";

interface Props {
  caseId: string;
  initialSharedWith?: string | null;
}

export default function HandOffWorkerPanel({ caseId, initialSharedWith = null }: Props) {
  const [sharedWith, setSharedWith] = useState<string | null>(initialSharedWith);
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setSharedWith(initialSharedWith ?? null);
  }, [initialSharedWith]);

  const handleShare = async (e: FormEvent) => {
    e.preventDefault();
    const target = username.trim();
    if (!target) {
      setError("Enter the health worker's username.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await shareCase(caseId, target);
      setSharedWith(updated.shared_with_username ?? target);
      setUsername("");
      setNotice(`Handed off to ${updated.shared_with_username ?? target}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not hand off case");
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async () => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await unshareCase(caseId);
      setSharedWith(null);
      setNotice("Health worker handoff revoked.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke handoff");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2.5 rounded-2xl border border-teal-200 bg-teal-50/50 p-4">
      <div className="flex items-center gap-1.5 text-xs font-semibold text-teal-950">
        <Users className="h-4 w-4 text-teal-700" />
        <span>Hand off to Health Worker</span>
      </div>
      <p className="text-[11px] text-slate-600">
        Share this case with an ASHA or community health worker so they can view the summary and help file benefit
        claims. Consent withdrawal and erasure stay restricted to you.
      </p>

      {sharedWith && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-xs">
          <span className="truncate text-slate-800">
            Shared with <span className="font-semibold text-teal-900">{sharedWith}</span>
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={handleRevoke}
            className="shrink-0 text-[11px] font-medium text-red-700 hover:underline disabled:opacity-40"
          >
            Revoke
          </button>
        </div>
      )}

      <form onSubmit={handleShare} className="flex flex-col gap-2 sm:flex-row">
        <input
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Health worker username (e.g. asha_rohtak)"
          aria-label="Health worker username"
          disabled={busy}
          className="min-w-0 flex-1 rounded-xl border border-teal-200 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-teal-600 disabled:opacity-50"
        />
        <button
          type="submit"
          disabled={busy || !username.trim()}
          className="shrink-0 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
        >
          {sharedWith ? "Reassign" : "Hand off"}
        </button>
      </form>

      {error && <p className="text-[11px] text-red-700">{error}</p>}
      {notice && !error && <p className="text-[11px] text-teal-800">{notice}</p>}
    </div>
  );
}
