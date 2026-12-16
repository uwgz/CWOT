// Numbers and dates the way the website writes them (app/utils/money.py): 46,000 · 277K · 14.11M · −36K

const grouped = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
// Currencies without cents (app/utils/money.py NO_CENTS); every other one shows its 2 decimals, as the website does
const NO_CENTS = new Set(["RWF", "UGX", "BIF", "JPY", "XOF", "XAF", "KRW", "VND", "CLP", "PYG", "GNF", "KMF", "DJF"]);
const cents = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
let withCents = false;

/** The signed-in business's currency: an amount with cents then shows 12.50, not 12.5 (App.tsx sets it once known). */
export function setCurrency(code: string | null | undefined): void {
  withCents = !!code && !NO_CENTS.has(code.toUpperCase());
}

/** 46000 → "46,000" ("46,000 RWF" with a currency; 12.5 USD → "12.50"; whole numbers stay whole). Real minus. */
export function amount(value: number | null | undefined, currency?: string): string {
  if (value === null || value === undefined) return "—";
  const twoPlaces = currency ? !NO_CENTS.has(currency.toUpperCase()) : withCents;
  const v = Math.abs(value);
  const fmt = twoPlaces && Math.round(v * 100) % 100 !== 0 ? cents : grouped;
  const text = (value < 0 ? "−" : "") + fmt.format(v);
  return currency ? `${text} ${currency}` : text;
}

/** 2810000 -> "2.81M", 85000 -> "85K", small amounts in full (like the website's |short_amount). */
export function shortAmount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const v = Math.abs(value);
  const sign = value < 0 ? "−" : "";
  const trim = (n: number) => n.toFixed(2).replace(/\.?0+$/, "");
  if (v >= 999_995_000) return sign + trim(v / 1e9) + "B";
  if (v >= 999_500) return sign + trim(v / 1e6) + "M"; // 999,600 is 1M, not 1000K
  if (v >= 10_000) return sign + Math.round(v / 1000) + "K";
  return sign + grouped.format(v);
}

/** Axis labels: 8M, 2.5M, 400K, 0 */
export function axis(value: number): string {
  const v = Math.abs(value);
  if (v >= 999_500) return +(value / 1e6).toFixed(1) + "M";
  if (v >= 1e3) return Math.round(value / 1e3) + "K";
  return String(+value.toFixed(2));
}

// Dates as the website writes them in the chosen language (set by i18n/index.tsx).
const MONTHS: Record<string, string[]> = {
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
  fr: ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
};
const SHORT_MONTHS: Record<string, string[]> = {
  en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  fr: ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
};
const WEEKDAYS: Record<string, string[]> = {
  en: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
  fr: ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
};
let lang = "en";

export function setDateLanguage(code: string): void {
  lang = code in SHORT_MONTHS ? code : "en";
}

/** "2026-11-14" (or a longer ISO time) -> "Nov 14, 2026" · "14 nov. 2026" */
export function day(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  if (!m) return iso || "";
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const mon = SHORT_MONTHS[lang][mo - 1];
  return lang === "en" ? `${mon} ${d}, ${y}` : `${d} ${mon} ${y}`;
}

/** "2026-11-01" -> "November 2026" · "novembre 2026" */
export function monthYear(iso: string): string {
  const m = /^(\d{4})-(\d{2})/.exec(iso || "");
  return m ? `${MONTHS[lang][Number(m[2]) - 1]} ${m[1]}` : iso || "";
}

/** Today, e.g. "Mon, Dec 14, 2026" · "lun. 14 déc. 2026" */
export function today(): string {
  const n = new Date();
  const iso = `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
  const wd = WEEKDAYS[lang][(n.getDay() + 6) % 7];
  return lang === "en" ? `${wd}, ${day(iso)}` : `${wd} ${day(iso)}`;
}

export function initials(name: string): string {
  const words = (name || "").replace(/[^A-Za-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  return (words.slice(0, 2).map((w) => w[0]).join("") || "?").toUpperCase();
}

const PALETTE = ["#3b82f6", "#f97316", "#10b981", "#a855f7", "#ef4444", "#0ea5e9", "#eab308", "#ec4899", "#14b8a6", "#6366f1"];

/** The same colour for the same name, like the website's avatars. */
export function avatarColor(name: string): string {
  let sum = 0;
  for (const ch of name || "") sum += ch.charCodeAt(0);
  return PALETTE[sum % PALETTE.length];
}

/** "just now", "5 min ago", "3 h ago", "Yesterday", "Nov 3": the website's time_ago */
export function ago(iso: string | null, lang: string, t: (s: string, v?: Record<string, string | number>) => string): string {
    if (!iso) return "";
    const d = new Date(iso);
    const s = Math.max(0, (Date.now() - d.getTime()) / 1000);
    if (s < 60) return t("just now");
    if (s < 3600) return t("{n} min ago", { n: Math.floor(s / 60) });
    if (s < 86400) return t("{n} h ago", { n: Math.floor(s / 3600) });
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    if (d.toDateString() === yesterday.toDateString()) return t("Yesterday");
    return d.toLocaleDateString(lang, { month: "short", day: "numeric" });
}
