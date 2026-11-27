import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans, Noto_Sans_Tamil } from "next/font/google";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const notoTamil = Noto_Sans_Tamil({
  subsets: ["tamil"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-tamil",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Vajah · வஜா | Gentle Voice Agent",
  description: "One gentle conversation for answers and the support a family is owed.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#faf7f2",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ta" className={`${jakarta.variable} ${notoTamil.variable}`}>
      <body className="min-h-screen bg-[#faf7f2] text-slate-800">
        <div className="mx-auto min-h-screen max-w-md bg-[#faf7f2] shadow-sm sm:border-x sm:border-stone-200 print:max-w-none print:border-0 print:bg-white print:shadow-none">
          {children}
        </div>
      </body>
    </html>
  );
}
