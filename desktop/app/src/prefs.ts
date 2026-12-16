// Day or night: like the website's moon/sun button. Until the person picks one, it follows Windows.
import { useCallback, useEffect, useState } from "react";

const KEY = "cw.theme";
type Choice = "light" | "dark" | null;

function stored(): Choice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

export function useTheme(): { dark: boolean; toggle: () => void } {
  const query = "(prefers-color-scheme: dark)";
  const [choice, setChoice] = useState<Choice>(stored);
  const [system, setSystem] = useState(() => window.matchMedia(query).matches);

  useEffect(() => {
    const list = window.matchMedia(query);
    const update = () => setSystem(list.matches);
    list.addEventListener("change", update);
    return () => list.removeEventListener("change", update);
  }, []);

  const dark = choice ? choice === "dark" : system;

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
  }, [dark]);

  const toggle = useCallback(() => {
    const next = dark ? "light" : "dark";
    setChoice(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* this time only */
    }
  }, [dark]);

  return { dark, toggle };
}
