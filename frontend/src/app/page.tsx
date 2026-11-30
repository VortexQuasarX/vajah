"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  HeartHandshake,
  LogOut,
  Stethoscope,
  User as UserIcon,
  Search,
  Mic,
  ShieldCheck,
  FileText,
  ArrowRight,
  Globe,
} from "lucide-react";
import {
  listCases,
  login,
  logout,
  logoutEverywhere,
  restoreSession,
  signup,
} from "@/lib/api";
import DoctorInvitesInbox from "@/components/DoctorInvitesInbox";
import { countQueuedTurns } from "@/lib/offlineQueue";
import { CaseItem, User } from "@/lib/types";

// Demo sign-ins (published in the README) are a development convenience. Set NEXT_PUBLIC_DEMO_LOGINS=false
// to hide them and stop pre-filling the sign-in form.
const DEMO_LOGINS = process.env.NEXT_PUBLIC_DEMO_LOGINS !== "false";

const PASSWORD_MIN = 8;

function passwordProblem(pw: string, username: string): string | null {
  if (pw.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters`;
  if (username.trim().length >= 4 && pw.toLowerCase().includes(username.trim().toLowerCase())) {
    return "Don't include your username";
  }
  if (/^(.)\1+$/.test(pw)) return "Don't repeat one character";
  return null;
}

export default function HomePage() {
  const [mounted, setMounted] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");

  // Auth form states - Default to Login, Family Member, no auto-login
  const [authMode, setAuthMode] = useState<"login" | "signup">("login");
  const [selectedRole, setSelectedRole] = useState<"user" | "doctor">("user");
  const [preferredLang, setPreferredLang] = useState<string>("ta-IN");
  const [username, setUsername] = useState(DEMO_LOGINS ? "user_family" : "");
  const [password, setPassword] = useState(DEMO_LOGINS ? "user123" : "");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [district, setDistrict] = useState("Chengalpattu / Pilot");
  const [professionalId, setProfessionalId] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // On load, get a fresh access token from the refresh cookie (tokens are not kept in localStorage).
  useEffect(() => {
    let cancelled = false;
    restoreSession()
      .then((restored) => {
        if (cancelled) return;
        setUser(restored);
        if (restored) {
          listCases()
            .then((data) => setCases(Array.isArray(data) ? data : []))
            .catch(() => setCases([]));
        }
      })
      .finally(() => {
        if (!cancelled) setMounted(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSelectRole = (role: "user" | "doctor", mode: "login" | "signup" = authMode) => {
    setSelectedRole(role);
    // Never pre-fill credentials on the sign-up form, and only on sign-in when demo logins are enabled.
    if (mode === "signup" || !DEMO_LOGINS) return;
    if (role === "user") {
      setUsername("user_family");
      setPassword("user123");
    } else {
      setUsername("dr_rohtak");
      setPassword("doctor123");
    }
  };

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (authMode === "signup") {
      const problem = passwordProblem(password, username);
      if (problem) {
        setError(problem);
        return;
      }
    }
    setError("");
    setLoading(true);
    try {
      if (authMode === "login") {
        const res = await login(username, password);
        setUser(res.user);
      } else {
        const res = await signup({
          username,
          password,
          role: selectedRole,
          full_name: fullName.trim() || username,
          district: district.trim() || "Tamil Nadu",
          email: email.trim() || undefined,
          professional_id: professionalId.trim() || undefined,
          invite_code: selectedRole === "doctor" ? inviteCode.trim() || undefined : undefined,
        });
        setUser(res.user);
      }
      const caseList = await listCases();
      setCases(caseList);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      setError(msg ? `Error: ${msg}` : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const confirmDiscardQueued = async (): Promise<boolean> => {
    const waiting = await countQueuedTurns();
    if (waiting === 0) return true;
    return window.confirm(
      `${waiting} reply(ies) saved on this device have not been sent yet. Signing out will delete them. Sign out anyway?`
    );
  };

  const handleLogout = async () => {
    if (!(await confirmDiscardQueued())) return;
    await logout();
    setUser(null);
    setCases([]);
  };

  const handleLogoutEverywhere = async () => {
    if (!window.confirm("Sign out of all devices where this account is signed in?")) return;
    if (!(await confirmDiscardQueued())) return;
    await logoutEverywhere().catch(() => undefined);
    setUser(null);
    setCases([]);
  };

  // ----------------------------------------------------
  // LOGIN / SIGNUP SCREEN
  // ----------------------------------------------------
  if (!mounted) {
    return (
      <main className="flex min-h-screen items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-emerald-700 border-t-transparent" />
      </main>
    );
  }

  if (!user) {
    return (
      <main className="flex min-h-screen flex-col justify-center px-4 py-8">
        <div className="mx-auto w-full max-w-md">
          <div className="mb-6 text-center">
            <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-800 text-white shadow-sm">
              <HeartHandshake className="h-7 w-7" />
            </div>
            <h1 className="text-2xl font-bold text-slate-900">Vajah · வஜா</h1>
            <p className="mt-1 text-sm text-slate-600">
              One gentle conversation — answers for the family, and government support they are owed.
            </p>
          </div>

          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
            {/* Login / Sign Up Tab Switcher */}
            <div className="mb-4 flex rounded-xl bg-stone-100 p-1">
              <button
                type="button"
                onClick={() => {
                  setAuthMode("login");
                  setError("");
                  handleSelectRole(selectedRole, "login");
                }}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition ${
                  authMode === "login"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthMode("signup");
                  setError("");
                  setUsername("");
                  setPassword("");
                }}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition ${
                  authMode === "signup"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Create Account / Sign Up
              </button>
            </div>

            {/* 2 Primary Roles: Family Member & Doctor */}
            <div className="mb-4">
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-500">
                Sign in as
              </label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => handleSelectRole("user")}
                  className={`flex flex-col items-center justify-center gap-1.5 rounded-xl border p-3 text-center text-xs font-medium transition ${
                    selectedRole === "user"
                      ? "border-emerald-700 bg-emerald-50 text-emerald-950 font-semibold ring-1 ring-emerald-700"
                      : "border-stone-200 text-slate-600 hover:bg-stone-50"
                  }`}
                >
                  <UserIcon className="h-5 w-5 text-emerald-800" />
                  <span>Family Member (Citizen)</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleSelectRole("doctor")}
                  className={`flex flex-col items-center justify-center gap-1.5 rounded-xl border p-3 text-center text-xs font-medium transition ${
                    selectedRole === "doctor"
                      ? "border-emerald-700 bg-emerald-50 text-emerald-950 font-semibold ring-1 ring-emerald-700"
                      : "border-stone-200 text-slate-600 hover:bg-stone-50"
                  }`}
                >
                  <Stethoscope className="h-5 w-5 text-purple-700" />
                  <span>Doctor</span>
                </button>
              </div>
            </div>

            {/* Preferred Language Selection */}
            <div className="mb-4">
              <label className="mb-1.5 flex items-center gap-1 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <Globe className="h-3.5 w-3.5 text-slate-500" />
                <span>Preferred Language / விருப்பமான மொழி</span>
              </label>
              <div className="grid grid-cols-4 gap-1.5">
                {[
                  { code: "ta-IN", label: "தமிழ்" },
                  { code: "tanglish", label: "Tanglish" },
                  { code: "en-IN", label: "English" },
                  { code: "hi-IN", label: "हिंदी" },
                ].map((item) => (
                  <button
                    key={item.code}
                    type="button"
                    onClick={() => {
                      setPreferredLang(item.code);
                      if (typeof window !== "undefined") {
                        localStorage.setItem("vajah_lang", item.code);
                      }
                    }}
                    className={`rounded-xl border py-2 text-center text-xs font-medium transition ${
                      preferredLang === item.code
                        ? "border-emerald-700 bg-emerald-700 text-white font-semibold"
                        : "border-stone-200 bg-white text-slate-700 hover:bg-stone-50"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            {/* 2 Sample Demos Info Box */}
            {authMode === "login" && DEMO_LOGINS && (
              <div className="mb-4 rounded-xl bg-stone-50 p-2.5 text-[11px] text-slate-600 border border-stone-200 space-y-1">
                <div className="font-semibold text-slate-700">Sample Demo Accounts (Click to test):</div>
                <div
                  onClick={() => handleSelectRole("user")}
                  className="cursor-pointer hover:underline text-emerald-800"
                >
                  • <b>Family Member:</b> user_family / user123
                </div>
                <div
                  onClick={() => handleSelectRole("doctor")}
                  className="cursor-pointer hover:underline text-purple-800"
                >
                  • <b>Doctor:</b> dr_rohtak / doctor123
                </div>
              </div>
            )}

            <form onSubmit={handleAuthSubmit} className="space-y-3.5">
              {authMode === "signup" && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600">
                      Full Name *
                    </label>
                    <input
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder={selectedRole === "doctor" ? "Dr. Priya Raman" : "Meena Sundaram"}
                      className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600">
                      Email Address (Verification / Contact) *
                    </label>
                    <input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="name@example.com"
                      className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600">
                      District / Region
                    </label>
                    <input
                      value={district}
                      onChange={(e) => setDistrict(e.target.value)}
                      placeholder="e.g. Chengalpattu / Madurai"
                      className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                    />
                  </div>
                  {selectedRole === "doctor" && (
                    <>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-600">
                          NMC / State Medical Council Registration No. *
                        </label>
                        <input
                          required
                          value={professionalId}
                          onChange={(e) => setProfessionalId(e.target.value)}
                          placeholder="e.g. NMC-TN-2019-94821"
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-600">
                          Invitation Code (from your programme administrator) *
                        </label>
                        <input
                          required
                          type="password"
                          value={inviteCode}
                          onChange={(e) => setInviteCode(e.target.value)}
                          className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                        />
                      </div>
                    </>
                  )}
                </>
              )}

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Username *</label>
                <input
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Password *</label>
                <input
                  required
                  type="password"
                  value={password}
                  minLength={authMode === "signup" ? PASSWORD_MIN : undefined}
                  autoComplete={authMode === "signup" ? "new-password" : "current-password"}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
                />
                {authMode === "signup" && (
                  <p
                    className={`mt-1 text-[11px] ${
                      password && passwordProblem(password, username) ? "text-rose-600" : "text-slate-500"
                    }`}
                  >
                    {password
                      ? passwordProblem(password, username) ?? "Long enough. Very common passwords are still rejected when you register."
                      : `At least ${PASSWORD_MIN} characters. A few words you can remember work well, e.g. "blue mango tree 2026".`}
                  </p>
                )}
              </div>

              {selectedRole === "user" && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-emerald-950">
                  Vajah asks for the family&apos;s consent at the start of every conversation, and explains how their
                  voice and answers are used. They can withdraw it at any time.
                </div>
              )}

              {error && <p className="text-xs text-rose-600">{error}</p>}

              <button
                type="submit"
                disabled={loading}
                className="w-full rounded-xl bg-emerald-700 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                {loading
                  ? "Processing…"
                  : authMode === "login"
                  ? "Sign In"
                  : "Complete Registration"}
              </button>
            </form>
          </div>
        </div>
      </main>
    );
  }

  // ----------------------------------------------------
  // LOGGED IN DASHBOARDS
  // ----------------------------------------------------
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
    <main className="min-h-screen px-4 py-5 max-w-3xl mx-auto">
      {/* Top Header */}
      <div className="mb-4 flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Vajah · வஜா</h1>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                user.role === "doctor"
                  ? "bg-purple-100 text-purple-800"
                  : "bg-emerald-100 text-emerald-800"
              }`}
            >
              {user.role === "doctor" ? "Doctor" : "Family Member"}
            </span>
          </div>
          <p className="text-xs text-slate-600">
            {user.full_name} · {user.district}
            {user.professional_id ? ` · ${user.professional_id}` : ""}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <button
            onClick={handleLogout}
            className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-700 hover:bg-stone-50"
          >
            <LogOut className="h-3.5 w-3.5" /> Logout
          </button>
          <button
            type="button"
            onClick={handleLogoutEverywhere}
            className="text-[11px] text-slate-500 underline hover:text-slate-800"
          >
            Sign out of all devices
          </button>
        </div>
      </div>

      {/* ------------------------------------------------------------ */}
      {/* 1. FAMILY MEMBER LANDING VIEW (Centered Round Mic Action)    */}
      {/* ------------------------------------------------------------ */}
      {user.role === "user" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-6 shadow-xs text-center">
            <h2 className="text-lg font-bold text-emerald-950">
              Gentle Voice Support After Loss
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-emerald-900 max-w-md mx-auto">
              In one calm conversation, Vajah guides you gently through the WHO Verbal Autopsy questions,
              reads back a plain-language summary for spoken confirmation, and prepares government
              support (NFBS ₹20,000, PMJJBY ₹2 Lakh, Widow Pension) for doctor sign-off.
            </p>

            {/* Circular Round Mic Button for Start Conversation */}
            <div className="my-6 flex flex-col items-center justify-center">
              <Link
                href="/call"
                aria-label="Start a voice call with Vajah"
                className="group flex h-24 w-24 items-center justify-center rounded-full bg-emerald-700 text-white shadow-lg transition-all hover:bg-emerald-800 hover:scale-105 active:scale-95 ring-8 ring-emerald-100"
              >
                <Mic className="h-10 w-10 transition-transform group-hover:scale-110" />
              </Link>
              <Link
                href="/call"
                className="mt-3 text-sm font-bold text-emerald-950 hover:underline"
              >
                Start a call with Vajah / அழைப்பைத் தொடங்கு
              </Link>
              <p className="text-[11px] text-emerald-800">
                Vajah speaks first, then you just answer
              </p>
              <Link href="/cases/new" className="mt-2 text-[11px] text-slate-600 underline">
                Fill a form instead
              </Link>
            </div>

            {/* Language-Aware Guidance Note on Landing Page */}
            <div className="mt-3 rounded-xl border border-emerald-300 bg-emerald-100/60 p-3 text-left text-xs text-emerald-950">
              <p className="font-bold">
                {preferredLang === "ta-IN"
                  ? "📌 குறிப்பு: நலத்திட்ட உதவி & தகுதி வழிகாட்டி"
                  : preferredLang === "tanglish"
                  ? "📌 Note: Nala Thitta Udhavi & Eligibility Guide"
                  : preferredLang === "hi-IN"
                  ? "📌 ध्यान दें: सरकारी कल्याणकारी योजना पात्रता"
                  : "📌 Note: Government Welfare Schemes & Eligibility Assessment"}
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-emerald-900">
                {preferredLang === "ta-IN"
                  ? "இந்தக் குரல் உரையாடலில் கேட்கப்படும் கேள்விகள் மற்றும் ஆவண விபரங்கள், குடும்பத்திற்கு கிடைக்கக்கூடிய அரசு நிவாரணங்கள் (NFBS ₹20,000, PMJJBY ₹2 லட்சம் ஆயுள் காப்பீடு, PMSBY விபத்துக் காப்பீடு மற்றும் விதவை மாதாந்திர ஓய்வூதியம்) தகுதியை உடனுக்குடன் தீர்மானிக்கப் பயன்படுகின்றன."
                  : preferredLang === "tanglish"
                  ? "Indha voice conversation-la kekkappadra kelvigal, ungal kudumbathukku kedaika vendiya govt welfare schemes (NFBS ₹20,000, PMJJBY ₹2 Lakhs, PMSBY, Widow Pension) eligibility-ah direct-ah calculate panna dhaan kekkappadudhu."
                  : preferredLang === "hi-IN"
                  ? "इस बातचीत में पूछे जाने वाले प्रश्न परिवार के लिए उपलब्ध सरकारी सहायता योजनाओं (NFBS ₹20,000, PMJJBY ₹2 लाख, विधवा पेंशन) की पात्रता निर्धारित करने के लिए हैं।"
                  : "The questions asked during this voice conversation determine immediate eligibility for government welfare assistance (NFBS ₹20,000, PMJJBY ₹2 Lakh Life Insurance, PMSBY Accidental Cover, and Widow Pension) for the family."}
              </p>
            </div>

            {/* 3 Steps integrated right into the welcome card */}
            <div className="grid grid-cols-3 gap-2 border-t border-emerald-200/80 pt-4 text-left">
              <div className="rounded-xl bg-white/80 p-2.5">
                <HeartHandshake className="h-4 w-4 text-emerald-700 mb-1" />
                <p className="text-[11px] font-semibold text-slate-900">1. Gentle Voice</p>
                <p className="text-[10px] text-slate-600">Tamil, Hindi & English spoken questions</p>
              </div>
              <div className="rounded-xl bg-white/80 p-2.5">
                <FileText className="h-4 w-4 text-amber-600 mb-1" />
                <p className="text-[11px] font-semibold text-slate-900">2. Voice Read-Back</p>
                <p className="text-[10px] text-slate-600">Review & verify with spoken correction</p>
              </div>
              <div className="rounded-xl bg-white/80 p-2.5">
                <ShieldCheck className="h-4 w-4 text-blue-600 mb-1" />
                <p className="text-[11px] font-semibold text-slate-900">3. Support & Doctor</p>
                <p className="text-[10px] text-slate-600">Pre-filled claims & physician sign-off</p>
              </div>
            </div>
          </div>

          <div>
            <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Your Submissions ({cases.length})
            </h2>
            {cases.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-stone-300 bg-white p-6 text-center text-xs text-slate-500">
                No conversations yet. Tap the round microphone button above to start.
              </div>
            ) : (
              <div className="space-y-2.5">
                {cases.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-2xl border border-stone-200 bg-white p-4 shadow-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        {c.deceased_name || "Family Case"} ({c.age_years}y, {c.sex})
                      </span>
                      <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
                        {c.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      Language: {c.language_code} · {c.turns.length} turns recorded
                    </p>
                    <div className="mt-3 flex gap-2 border-t border-stone-100 pt-2.5">
                      <Link
                        href={`/cases/${c.id}/interview`}
                        className="flex-1 rounded-xl bg-emerald-700 py-2 text-center text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        Continue Conversation
                      </Link>
                      <Link
                        href={`/cases/${c.id}/review`}
                        className="rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-stone-100"
                      >
                        Read-Back Summary
                      </Link>
                      <Link
                        href={`/cases/${c.id}/claims`}
                        className="rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-stone-100"
                      >
                        Benefits
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------ */}
      {/* 2. DOCTOR VIEW (Operational & Review)                        */}
      {/* ------------------------------------------------------------ */}
      {user.role === "doctor" && (
        <div>
          <div className="mb-4 rounded-xl border border-purple-200 bg-purple-50/60 p-3.5 text-xs text-purple-950">
            <div className="flex items-center gap-1.5 font-semibold">
              <Stethoscope className="h-4 w-4 text-purple-700" />
              <span>Doctor Cause Review Portal</span>
            </div>
            <p className="mt-1 text-slate-600">
              Review submitted Verbal Autopsy cases, compare InterVA5 and Gemini cause rankings, sign off on ICD-10 medical certifications, and approve welfare benefit forms.
            </p>
          </div>

          <DoctorInvitesInbox
            onAccepted={() =>
              listCases()
                .then((data) => setCases(Array.isArray(data) ? data : []))
                .catch(() => undefined)
            }
          />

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
                    <Link href={`/cases/${c.id}/doctor`} className="block">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-900">
                          {c.deceased_name || "Family Case"} ({c.age_years}y, {c.sex})
                        </span>
                        <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700">
                          {c.status}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        WHO Fields: {done}/{c.who_answers.length} · Lang: {c.language_code}
                      </p>
                    </Link>

                    <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-stone-100 pt-2">
                      <Link
                        href={`/cases/${c.id}/doctor`}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-800"
                      >
                        <Stethoscope className="h-3 w-3" />
                        <span>Doctor Cause Card</span>
                        <ArrowRight className="h-3 w-3" />
                      </Link>
                      <Link
                        href={`/cases/${c.id}/claims`}
                        className="rounded-lg bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-800 hover:bg-emerald-100"
                      >
                        Benefit Claims
                      </Link>
                      <Link
                        href={`/cases/${c.id}/review`}
                        className="rounded-lg bg-stone-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-200"
                      >
                        Summary
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </main>
  );
}
