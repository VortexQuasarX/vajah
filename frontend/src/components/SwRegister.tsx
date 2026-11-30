"use client";

import { useEffect } from "react";

export default function SwRegister() {
  useEffect(() => {
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {
        // Registration can fail on non-HTTPS dev/test hosts cleanly without surfacing errors.
      });
    }
  }, []);

  return null;
}
