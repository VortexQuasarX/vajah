"use client";

import Link from "next/link";
import { PauseCircle, ArrowLeft } from "lucide-react";

interface TopNavProps {
  title: string;
  backHref?: string;
  onPause?: () => void;
  showPause?: boolean;
}

export default function TopNav({ title, backHref, onPause, showPause }: TopNavProps) {
  return (
    <header className="sticky top-0 z-20 flex items-center justify-between border-b border-stone-200 bg-[#faf7f2]/95 px-4 py-3 backdrop-blur">
      <div className="flex items-center gap-2">
        {backHref && (
          <Link
            href={backHref}
            className="rounded-full p-1.5 text-slate-600 hover:bg-stone-200/70"
            aria-label="Back"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
        )}
        <div>
          <h1 className="text-base font-semibold text-slate-900">{title}</h1>
          <p className="text-[11px] text-slate-500">Vajah · வஜா</p>
        </div>
      </div>

      {showPause && onPause && (
        <button
          onClick={onPause}
          className="flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100"
        >
          <PauseCircle className="h-4 w-4" />
          <span>Pause / நிறுத்து</span>
        </button>
      )}
    </header>
  );
}
