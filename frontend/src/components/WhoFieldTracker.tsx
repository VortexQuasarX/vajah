"use client";

import { CheckCircle2, Circle } from "lucide-react";
import { WhoAnswer } from "@/lib/types";

export default function WhoFieldTracker({ answers }: { answers: WhoAnswer[] }) {
  const answeredCount = answers.filter((a) => a.status === "answered").length;

  return (
    <div className="rounded-2xl border border-stone-200 bg-white p-3.5 shadow-xs">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          WHO 2022 Fields
        </span>
        <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
          {answeredCount} / {answers.length} filled
        </span>
      </div>

      <div className="grid grid-cols-1 gap-1.5">
        {answers.map((item) => {
          const isDone = item.status === "answered";
          return (
            <div
              key={item.who_question_id}
              className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs transition-colors ${
                isDone
                  ? "border-emerald-400 bg-emerald-50 text-emerald-950"
                  : "border-stone-200 bg-stone-50/60 text-slate-600"
              }`}
            >
              <div className="flex items-center gap-2">
                {isDone ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <Circle className="h-4 w-4 shrink-0 text-stone-400" />
                )}
                <span className="font-medium">
                  {item.who_question_id} · {item.question_label}
                </span>
              </div>
              {isDone && (
                <span className="rounded-md bg-emerald-700 px-2 py-0.5 text-[11px] font-semibold text-white">
                  {item.normalized_value}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
