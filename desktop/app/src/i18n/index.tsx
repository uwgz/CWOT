// The app's own words in English and French (strings.json, from tools/desktop_strings.py); server words stay as sent.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import strings from "./strings.json";
import { setDateLanguage } from "../format";

export const LANGUAGES: Record<string, string> = { en: "English", fr: "Français" };
const KEY = "cw.lang";
const catalogs = strings as Record<string, Record<string, string>>;

function stored(): string {
  try {
    const v = localStorage.getItem(KEY);
    return v && v in LANGUAGES ? v : "en";
  } catch {
    return "en";
  }
}

interface Lang {
  lang: string;
  setLang: (code: string) => void;
  /** The sentence in the chosen language; {name} parts filled with plain values. */
  t: (text: string, values?: Record<string, string | number>) => string;
  /** Like t, with parts that are elements (a bold email, a button). */
  tm: (text: string, values: Record<string, ReactNode>) => ReactNode[];
}

const Ctx = createContext<Lang | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState(() => {
    const code = stored();
    setDateLanguage(code); // dates follow the language (format.ts)
    return code;
  });
  const setLang = useCallback((code: string) => {
    setDateLanguage(code);
    setLangState(code);
    try {
      localStorage.setItem(KEY, code);
    } catch {
      /* this time only */
    }
    document.documentElement.lang = code;
  }, []);

  const value = useMemo<Lang>(() => {
    const find = (text: string) => (lang === "en" ? text : (catalogs[lang]?.[text] ?? text));
    return {
      lang,
      setLang,
      t: (text, values) =>
        find(text).replace(/\{(\w+)\}/g, (all, name: string) => (values && name in values ? String(values[name]) : all)),
      tm: (text, values) =>
        find(text)
          .split(/(\{\w+\})/)
          .map((part) => {
            const m = /^\{(\w+)\}$/.exec(part);
            return m && m[1] in values ? values[m[1]] : part;
          }),
    };
  }, [lang, setLang]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLang(): Lang {
  const v = useContext(Ctx);
  if (!v) throw new Error("useLang outside LanguageProvider");
  return v;
}
