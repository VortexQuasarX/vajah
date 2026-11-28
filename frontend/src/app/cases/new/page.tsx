"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import TopNav from "@/components/TopNav";
import AudioPlayer from "@/components/AudioPlayer";
import { createCase } from "@/lib/api";

const CONDOLENCE_BY_LANG: Record<string, string> = {
  "ta-IN":
    "வணக்கம், நான் வஜா. உங்கள் குடும்பத்தில் ஏற்பட்ட இந்த துயரமான இழப்புக்கு எங்கள் ஆழ்ந்த இரங்கல்கள். நீங்கள் எப்போது வேண்டுமானாலும் நிறுத்தலாம், அல்லது தெரியாத கேள்விக்கு 'தெரியாது' என்று சொல்லலாம்.",
  tanglish:
    "Vanakkam, naan Vajah. Ungal kudumbathil nadandha indha izhappukku engal aazhndha irangalgal. Neenga eppo venumnaalum stop pannalam, illa theriyadha kelvikku 'theriyala' nu sollalam.",
  "en-IN":
    "Hello, I am Vajah. I am very sorry for your family's loss. You can pause or stop at any time, or say 'I don't know' for any question.",
  "hi-IN":
    "नमस्ते, मैं वजह हूँ। आपके परिवार की इस दुखद क्षति पर हमारी गहरी संवेदनाएं। आप किसी भी समय रुक सकते हैं या 'पता नहीं' कह सकते हैं।",
};

export default function NewCasePage() {
  const router = useRouter();
  const [languageCode, setLanguageCode] = useState<"ta-IN" | "tanglish" | "en-IN">("ta-IN");
  const [deceasedName, setDeceasedName] = useState("");
  const [ageYears, setAgeYears] = useState("45");
  const [sex, setSex] = useState<"male" | "female" | "other">("male");
  const [relation, setRelation] = useState("spouse");
  const [presentAtDeath, setPresentAtDeath] = useState(true);
  const [consentGiven, setConsentGiven] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");

  useEffect(() => {
    const savedLang = localStorage.getItem("vajah_lang");
    if (savedLang === "en-IN" || savedLang === "tanglish" || savedLang === "ta-IN") {
      setLanguageCode(savedLang);
    }
  }, []);

  const handleStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!consentGiven) return;
    setFormError("");
    setSubmitting(true);
    try {
      const created = await createCase({
        entry_mode: "family",
        language_code: languageCode,
        deceased_name: deceasedName.trim() || undefined,
        age_years: Number(ageYears) || 45,
        sex,
        respondent_relation: relation,
        respondent_present_at_death: presentAtDeath,
        consent_given: true,
      });
      router.push(`/cases/${created.id}/interview`);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not start case. Please check your login.");
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen pb-10 max-w-lg mx-auto">
      <TopNav title="Start Conversation · தொடக்கம்" backHref="/" />

      <div className="space-y-4 px-4 py-4">
        <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4">
          <p className="text-sm leading-relaxed text-slate-800">{CONDOLENCE_BY_LANG[languageCode] || CONDOLENCE_BY_LANG["ta-IN"]}</p>
          <div className="mt-2.5">
            <AudioPlayer
              textHi={CONDOLENCE_BY_LANG[languageCode] || CONDOLENCE_BY_LANG["ta-IN"]}
              lang={languageCode === "en-IN" ? "en-IN" : "ta-IN"}
              autoPlay={false}
            />
          </div>
        </div>

        <form onSubmit={handleStart} className="space-y-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700">Language / மொழி</label>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => setLanguageCode("ta-IN")}
                className={`rounded-xl border py-2 text-xs font-medium ${
                  languageCode === "ta-IN"
                    ? "border-emerald-700 bg-emerald-50 text-emerald-900 font-semibold ring-1 ring-emerald-700"
                    : "border-stone-200 text-slate-600 hover:bg-stone-50"
                }`}
              >
                தமிழ் (Tamil)
              </button>
              <button
                type="button"
                onClick={() => setLanguageCode("tanglish")}
                className={`rounded-xl border py-2 text-xs font-medium ${
                  languageCode === "tanglish"
                    ? "border-emerald-700 bg-emerald-50 text-emerald-900 font-semibold ring-1 ring-emerald-700"
                    : "border-stone-200 text-slate-600 hover:bg-stone-50"
                }`}
              >
                Tanglish
              </button>
              <button
                type="button"
                onClick={() => setLanguageCode("en-IN")}
                className={`rounded-xl border py-2 text-xs font-medium ${
                  languageCode === "en-IN"
                    ? "border-emerald-700 bg-emerald-50 text-emerald-900 font-semibold ring-1 ring-emerald-700"
                    : "border-stone-200 text-slate-600 hover:bg-stone-50"
                }`}
              >
                English
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Deceased Name (Optional)
            </label>
            <input
              type="text"
              value={deceasedName}
              onChange={(e) => setDeceasedName(e.target.value)}
              placeholder="e.g. Murugan S"
              className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Age *</label>
              <input
                type="number"
                min={12}
                max={120}
                required
                value={ageYears}
                onChange={(e) => setAgeYears(e.target.value)}
                className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Sex *</label>
              <select
                value={sex}
                onChange={(e) => setSex(e.target.value as "male" | "female" | "other")}
                className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
              >
                <option value="male">Male / ஆண்</option>
                <option value="female">Female / பெண்</option>
                <option value="other">Other / மற்றவை</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Relation to Deceased</label>
              <select
                value={relation}
                onChange={(e) => setRelation(e.target.value)}
                className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
              >
                <option value="spouse">Spouse (மனைவி / கணவன்)</option>
                <option value="child">Son / Daughter (மகன் / மகள்)</option>
                <option value="parent">Mother / Father (பெற்றோர்)</option>
                <option value="sibling">Brother / Sister (உடன்பிறப்பு)</option>
                <option value="other">Other Relative</option>
              </select>
            </div>
            <div className="flex items-center pt-5">
              <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={presentAtDeath}
                  onChange={(e) => setPresentAtDeath(e.target.checked)}
                  className="rounded text-emerald-700 focus:ring-emerald-600"
                />
                <span>Present at death</span>
              </label>
            </div>
          </div>

          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <label className="flex items-start gap-2 text-xs text-emerald-950 cursor-pointer">
              <input
                type="checkbox"
                checked={consentGiven}
                onChange={(e) => setConsentGiven(e.target.checked)}
                className="mt-0.5 rounded text-emerald-700 focus:ring-emerald-600"
              />
              <span>
                Family gave spoken consent. Data is used strictly for health records and benefit claims,
                and never shared without consent.
              </span>
            </label>
          </div>

          {formError && <p className="text-xs text-rose-600">{formError}</p>}

          <button
            type="submit"
            disabled={submitting || !consentGiven}
            className="w-full rounded-2xl bg-emerald-700 py-3.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-800 disabled:opacity-40"
          >
            {submitting ? "Opening Conversation…" : "Start Interview / உரையாடல் தொடங்கு"}
          </button>
        </form>
      </div>
    </div>
  );
}
