import type { Metadata, Viewport } from "next";
import "./globals.css";
import SwRegister from "@/components/SwRegister";

export const metadata: Metadata = {
  title: "Vajah · வஜா | Gentle Voice Agent",
  description: "One gentle conversation for answers and the support a family is owed.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: "/icon.svg",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#faf7f2",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ta">
      <body className="min-h-screen bg-[#faf7f2] text-slate-800">
        <SwRegister />
        <div className="mx-auto min-h-screen max-w-md bg-[#faf7f2] shadow-sm sm:border-x sm:border-stone-200 print:max-w-none print:border-0 print:bg-white print:shadow-none">
          {children}
        </div>
      </body>
    </html>
  );
}
