"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Plus, HeartHandshake, LogOut, Stethoscope, UserCheck, Search } from "lucide-react";
import { clearAuth, getHealthStatus, getPilotMetrics, getStoredUser, listCases, login } from "@/lib/api";
import { CaseItem, HealthStatus, PilotMetrics, User } from "@/lib/types";

export default function HomePage() {
  const [user, setUser] = useState<User | null>(null);
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [metrics, setMetrics] = useState<PilotMetrics | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [username, setUsername] = useState("asha_rohtak");
  const [password, setPassword] = useState("asha123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const loadDashboard = async () => {
    try {
      const [caseList, pilotMetrics, healthRes] = await Promise.all([
        listCases(),
        getPilotMetrics(),
        getHealthStatus(),
      ]);
      setCases(caseList);
      setMetrics(pilotMetrics);
      setHealth(healthRes);
    } catch {
      setUser(null);
    }
  };

  useEffect(() => {
    const stored = getStoredUser();
    if (stored) {
      setUser(stored);
      loadDashboard();
    } else {
      getHealthStatus().then(setHealth);
    }
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await login(username, password);
      setUser(res.user);
      await loadDashboard();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      setError(msg ? `Login error: ${msg}` : "Invalid username or password");
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => {
    clearAuth();
    setUser(null);
    setCases([]);
    setMetrics(null);
  };

  if (!user) {
    return (
      <main className="flex min-h-screen flex-col justify-center px-5 py-10">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-800 text-white shadow-sm">
            <HeartHandshake className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-bold text-slate-900">Vajah · வஜா</h1>
          <p className="mt-1 text-sm text-slate-600">
            One gentle conversation — answers for the family, and the support they are owed.
          </p>
        </div>

        <form
          onSubmit={handleLogin}
          className="space-y-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-xs"
        >
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                setUsername("asha_rohtak");
                setPassword("asha123");
              }}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-xl border py-2.5 text-xs font-medium ${
                username === "asha_rohtak"
                  ? "border-emerald-700 bg-emerald-50 text-emerald-900"
                  : "border-stone-200 text-slate-600"
              }`}
            >
              <UserCheck className="h-4 w-4" /> Health Worker
            </button>
            <button
              type="button"
              onClick={() => {
                setUsername("dr_rohtak");
                setPassword("doctor123");
              }}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-xl border py-2.5 text-xs font-medium ${
                username === "dr_rohtak"
                  ? "border-emerald-700 bg-emerald-50 text-emerald-900"
                  : "border-stone-200 text-slate-600"
              }`}
            >
              <Stethoscope className="h-4 w-4" /> Doctor
            </button>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Username</label>
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-xl border border-stone-300 px-3 py-2.5 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl border border-stone-300 px-3 py-2.5 text-sm"
            />
          </div>

          {error && <p className="text-xs text-rose-600">{error}</p>}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-emerald-700 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            {loading ? "Signing in…" : "Login"}
          </button>

          {health && (
            <p className="text-center text-[11px] text-slate-500">
              API: {health.status} ·{" "}
              {health.capabilities.sarvam_voice && health.capabilities.gemini_nlu
                ? "Live Sarvam + Gemini"
                : "Offline-Ready Fallback Active"}
            </p>
          )}
        </form>
      </main>
    );
  }

  const normalizedQuery = query.trim().toLowerCase();
  const filteredCases = cases.filter((c) => {
    const matchesStatus = statusFilter === "all" || c.status === statusFilter;
    const matchesQuery =
      !normalizedQuery ||
      (c.deceased_name || "family case").toLowerCase().includes(normalizedQuery) ||
      c.language_code.toLowerCase().includes(normalizedQuery);
    return matchesStatus && matchesQuery;
  });

  return (
    <main className="min-h-screen px-4 py-5">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Vajah · வஜா</h1>
          <p className="text-xs text-slate-600">
            {user.full_name} · {user.district}
          </p>
        </div>
        <button
          onClick={handleLogout}
          className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-700"
        >
          <LogOut className="h-3.5 w-3.5" /> Logout
        </button>
      </div>

      {health && (
        <div className="mb-3 flex flex-wrap gap-1.5 text-[10px]">
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-800">
            Voice: {health.capabilities.sarvam_voice ? "Sarvam Live" : "Browser Speech Fallback"}
          </span>
          <span className="rounded-full bg-stone-200/70 px-2.5 py-0.5 font-medium text-slate-700">
            NLU: {health.capabilities.gemini_nlu ? "Gemini Live" : "Offline Rules"}
          </span>
          <span className="rounded-full bg-stone-200/70 px-2.5 py-0.5 font-medium text-slate-700">
            VA Engine: {health.capabilities.openva_r ? "openVA R" : "InterVA5 Adapter"}
          </span>
        </div>
      )}

      {metrics && (
        <div className="mb-4 grid grid-cols-2 gap-2">
          <div className="rounded-xl border border-stone-200 bg-white p-3">
            <p className="text-[11px] text-slate-500">Completed / Signed</p>
            <p className="text-lg font-bold text-slate-900">
              {metrics.completed_interviews}{" "}
              <span className="text-xs font-medium text-emerald-700">({metrics.signed_causes} signed)</span>
            </p>
          </div>
          <div className="rounded-xl border border-stone-200 bg-white p-3">
            <p className="text-[11px] text-slate-500">AI–Doctor Concordance</p>
            <p className="text-lg font-bold text-slate-900">{metrics.concordance_pct}%</p>
          </div>
          <div className="rounded-xl border border-stone-200 bg-white p-3">
            <p className="text-[11px] text-slate-500">Claims Pipeline</p>
            <p className="text-sm font-semibold text-slate-900">
              {metrics.claims_drafted} drafted · {metrics.claims_submitted + metrics.claims_paid} filed
            </p>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <p className="text-[11px] text-emerald-900">Support Identified</p>
            <p className="text-lg font-bold text-emerald-800">
              ₹{metrics.total_potential_inr.toLocaleString("en-IN")}
            </p>
          </div>
        </div>
      )}

      <Link
        href="/cases/new"
        className="mb-4 flex w-full items-center justify-center gap-2 rounded-2xl bg-emerald-700 py-3.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-800"
      >
        <Plus className="h-5 w-5" />
        <span>Start Conversation / உரையாடல் தொடங்கு</span>
      </Link>

      <div className="mb-3 space-y-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search cases by name or language…"
            className="w-full rounded-xl border border-stone-300 bg-white py-2 pr-3 pl-9 text-xs focus:border-emerald-600 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-between gap-2 overflow-x-auto">
          <h2 className="shrink-0 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Cases ({filteredCases.length})
          </h2>
          <div className="flex gap-1.5">
            {[
              { id: "all", label: "All" },
              { id: "ready_for_review", label: "Review" },
              { id: "signed", label: "Signed" },
              { id: "paused", label: "Paused" },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                  statusFilter === tab.id
                    ? "bg-slate-900 text-white"
                    : "border border-stone-200 bg-white text-slate-600"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {filteredCases.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-white p-6 text-center text-sm text-slate-500">
          No matching cases found.
        </div>
      ) : (
        <div className="space-y-2.5">
          {filteredCases.map((c) => {
            const done = c.who_answers.filter((w) => w.status === "answered").length;
            return (
              <div
                key={c.id}
                className="rounded-2xl border border-stone-200 bg-white p-4 shadow-xs"
              >
                <Link
                  href={user.role === "doctor" ? `/cases/${c.id}/doctor` : `/cases/${c.id}/interview`}
                  className="block"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">
                      {c.deceased_name || "Family Case"} ({c.age_years}y, {c.sex})
                    </span>
                    <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700">
                      {c.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    WHO Fields: {done}/{c.who_answers.length} · Lang: {c.language_code} · Mode: {c.entry_mode}
                  </p>
                </Link>

                <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-stone-100 pt-2">
                  <Link
                    href={`/cases/${c.id}/interview`}
                    className="rounded-lg bg-stone-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-200"
                  >
                    Interview
                  </Link>
                  <Link
                    href={`/cases/${c.id}/review`}
                    className="rounded-lg bg-stone-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-200"
                  >
                    Read-Back
                  </Link>
                  <Link
                    href={`/cases/${c.id}/doctor`}
                    className="rounded-lg bg-stone-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-200"
                  >
                    Cause Card
                  </Link>
                  <Link
                    href={`/cases/${c.id}/claims`}
                    className="rounded-lg bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-800 hover:bg-emerald-100"
                  >
                    Claims
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </main>
  );
}
