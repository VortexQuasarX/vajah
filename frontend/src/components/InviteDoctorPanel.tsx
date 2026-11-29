"use client";

import { useCallback, useEffect, useState } from "react";
import { Stethoscope } from "lucide-react";
import { autoAssignDoctor, inviteDoctor, listCaseInvites, listDoctorOptions, revokeInvite } from "@/lib/api";
import { CaseInvite, DoctorOption } from "@/lib/types";

const STATUS_STYLE: Record<CaseInvite["status"], string> = {
  pending: "bg-amber-100 text-amber-900",
  accepted: "bg-emerald-100 text-emerald-900",
  declined: "bg-stone-100 text-slate-600",
  revoked: "bg-stone-100 text-slate-600",
  expired: "bg-stone-100 text-slate-600",
};

const SOURCE_LABEL: Record<CaseInvite["source"], string> = {
  manual: "chosen by you",
  auto: "assigned for you",
  escalation: "passed on automatically",
};

function formatDeadline(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  return d.toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export default function InviteDoctorPanel({ caseId }: { caseId: string }) {
  const [invites, setInvites] = useState<CaseInvite[]>([]);
  const [doctors, setDoctors] = useState<DoctorOption[]>([]);
  const [showList, setShowList] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setInvites(await listCaseInvites(caseId));
    } catch {
      setInvites([]);
    }
  }, [caseId]);

  useEffect(() => {
    refresh();
    // Poll so a hand-over to another doctor appears without a manual reload.
    const timer = setInterval(refresh, 20000);
    return () => clearInterval(timer);
  }, [refresh]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };

  const openList = async () => {
    setShowList(true);
    try {
      setDoctors(await listDoctorOptions(caseId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load doctors");
    }
  };

  const hasActive = invites.some((i) => i.status === "pending" || i.status === "accepted");

  return (
    <div className="space-y-2.5 rounded-2xl border border-purple-200 bg-purple-50/50 p-4">
      <div className="flex items-center gap-1.5 text-xs font-semibold text-purple-950">
        <Stethoscope className="h-4 w-4 text-purple-700" />
        <span>Doctor review</span>
      </div>
      <p className="text-[11px] text-slate-600">
        A doctor must review this case and sign the cause of death. Only the doctor assigned here can see it. If a
        doctor does not reply in time, the case is passed to the next suitable doctor automatically.
      </p>

      {!hasActive && (
        <div className="space-y-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => run(() => autoAssignDoctor(caseId))}
            className="w-full rounded-xl bg-purple-700 py-2.5 text-xs font-semibold text-white hover:bg-purple-800 disabled:opacity-40"
          >
            Not sure? Assign the best available doctor for me
          </button>
          {!showList ? (
            <button
              type="button"
              onClick={openList}
              className="w-full rounded-xl border border-purple-300 bg-white py-2 text-xs font-medium text-purple-900 hover:bg-purple-50"
            >
              Or choose a doctor from the list
            </button>
          ) : (
            <ul className="space-y-1.5">
              {doctors.length === 0 && <li className="text-[11px] text-slate-500">No doctors registered yet.</li>}
              {doctors.map((d) => (
                <li key={d.username} className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-xs">
                  <span className="min-w-0">
                    <span className="block truncate font-medium text-slate-900">{d.full_name}</span>
                    <span className="block text-[11px] text-slate-500">
                      {d.district}
                      {d.same_district ? " · in your area" : ""} · {d.active ? "active recently" : "not active recently"} ·{" "}
                      {d.open_cases} open {d.open_cases === 1 ? "case" : "cases"}
                    </span>
                  </span>
                  <button
                    type="button"
                    disabled={busy || d.invite_status === "pending" || d.invite_status === "accepted"}
                    onClick={() => run(() => inviteDoctor(caseId, d.username))}
                    className="shrink-0 rounded-lg bg-purple-700 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-purple-800 disabled:opacity-40"
                  >
                    {d.invite_status === "declined" || d.invite_status === "expired" ? "Ask again" : "Invite"}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {error && <p className="text-[11px] text-red-700">{error}</p>}

      {invites.length > 0 && (
        <ul className="space-y-1.5">
          {invites.map((inv) => (
            <li key={inv.id} className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-xs">
              <span className="min-w-0">
                <span className="block truncate text-slate-800">
                  {inv.doctor_name} <span className="text-slate-500">({inv.doctor_username})</span>
                </span>
                <span className="block text-[11px] text-slate-500">
                  {SOURCE_LABEL[inv.source]}
                  {inv.status === "pending" && inv.expires_at ? ` · reply expected by ${formatDeadline(inv.expires_at)}` : ""}
                </span>
              </span>
              <span className="flex shrink-0 items-center gap-2">
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${STATUS_STYLE[inv.status]}`}>
                  {inv.status}
                </span>
                {(inv.status === "pending" || inv.status === "accepted") && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => run(() => revokeInvite(caseId, inv.id))}
                    className="text-[11px] font-medium text-red-700 hover:underline disabled:opacity-40"
                  >
                    Revoke
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!hasActive && invites.length > 0 && (
        <p className="text-[11px] text-amber-800">
          No doctor currently holds this case. Assign one above to continue.
        </p>
      )}
    </div>
  );
}
