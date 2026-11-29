"use client";

import { useCallback, useEffect, useState } from "react";
import { listMyInvites, respondToInvite } from "@/lib/api";
import { DoctorInvite } from "@/lib/types";

export default function DoctorInvitesInbox({ onAccepted }: { onAccepted: () => void }) {
  const [invites, setInvites] = useState<DoctorInvite[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setInvites(await listMyInvites());
    } catch {
      setInvites([]);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 20000);
    return () => clearInterval(timer);
  }, [refresh]);

  const respond = async (id: string, action: "accept" | "decline") => {
    setBusyId(id);
    try {
      await respondToInvite(id, action);
      await refresh();
      if (action === "accept") onAccepted();
    } finally {
      setBusyId(null);
    }
  };

  if (invites.length === 0) return null;

  return (
    <div className="mb-4 space-y-2 rounded-2xl border border-amber-300 bg-amber-50 p-3.5">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-amber-900">
        Case invitations ({invites.length})
      </h2>
      {invites.map((inv) => (
        <div key={inv.id} className="rounded-xl bg-white p-3 text-xs">
          <p className="font-medium text-slate-900">
            {inv.age_years}y, {inv.sex} — invited by {inv.invited_by_name}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Case details are shown only after you accept.
            {inv.expires_at && (
              <> Please reply by {new Date(inv.expires_at.endsWith("Z") ? inv.expires_at : `${inv.expires_at}Z`).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}, or it will pass to another doctor.</>
            )}
          </p>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              disabled={busyId === inv.id}
              onClick={() => respond(inv.id, "accept")}
              className="rounded-lg bg-emerald-700 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
            >
              Accept
            </button>
            <button
              type="button"
              disabled={busyId === inv.id}
              onClick={() => respond(inv.id, "decline")}
              className="rounded-lg border border-stone-300 px-3 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-stone-50 disabled:opacity-40"
            >
              Decline
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
