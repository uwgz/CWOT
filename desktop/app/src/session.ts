// 60 minutes without activity signs you out; clicks and typing tell the server now and then (POST /keepalive).
// The top bar's background checks don't count.
import { useEffect, useRef } from "react";
import { call } from "./api";

const IDLE_MS = 60 * 60 * 1000;
const KEEPALIVE_EVERY_MS = 5 * 60 * 1000;

export function useActivity(signedIn: boolean, onIdle: () => void): void {
  const last = useRef(Date.now());
  const told = useRef(Date.now());
  const idle = useRef(onIdle);
  idle.current = onIdle;

  useEffect(() => {
    if (!signedIn) return;
    last.current = told.current = Date.now();
    const active = () => {
      const now = Date.now();
      last.current = now;
      if (now - told.current > KEEPALIVE_EVERY_MS) {
        told.current = now;
        call("/keepalive", { method: "POST" }).catch(() => undefined);
      }
    };
    const events = ["pointerdown", "keydown", "wheel"] as const;
    events.forEach((t) => window.addEventListener(t, active, { passive: true }));
    const timer = window.setInterval(() => {
      if (Date.now() - last.current > IDLE_MS) idle.current();
    }, 15000);
    return () => {
      events.forEach((t) => window.removeEventListener(t, active));
      window.clearInterval(timer);
    };
  }, [signedIn]);
}
