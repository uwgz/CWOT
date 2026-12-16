// Working offline (app/utils/offline_lock.py). One person takes the business offline; on this computer:
//   * pages show what was loaded before (cache.ts loads them all first);
//   * what they record is kept in an outbox, in order ("Waiting to send");
//   * what needs the internet says so and waits; idle sign-out is off.
// Back online: if the session is still active, each record goes through the website's rules one at a time (removed
// once saved), then the session ends; refusals are listed.
import { ApiError, call, webAction } from "./api";

export interface OfflineSession {
  code: string;
  since: string;
  by: string;
}

export interface OutboxItem {
  id: string;
  at: string;
  kind: "call" | "web";
  path: string;
  body: unknown;
  label: string;
}

const SESSION = "cw.offline.session.";
const OUTBOX = "cw.offline.outbox.";
let owner = "";
let current: OfflineSession | null = null;
const listeners = new Set<() => void>();

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* full */
  }
}

function changed(): void {
  listeners.forEach((fn) => fn());
}

/** Who is signed in on this computer (user@business): their own offline session and outbox. */
export function setOwner(who: string): void {
  owner = who;
  current = who ? read<OfflineSession | null>(SESSION + who, null) : null;
  changed();
}

export function onOfflineChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function offlineSession(): OfflineSession | null {
  return current;
}

export function workingOffline(): boolean {
  return current !== null;
}

export function outbox(): OutboxItem[] {
  return owner ? read<OutboxItem[]>(OUTBOX + owner, []) : [];
}

function saveOutbox(items: OutboxItem[]): void {
  write(OUTBOX + owner, items.length ? items : null);
  changed();
}

export function removeFromOutbox(id: string): void {
  saveOutbox(outbox().filter((x) => x.id !== id));
}

function begin(s: OfflineSession): void {
  current = s;
  write(SESSION + owner, s);
  changed();
}

function end(): void {
  current = null;
  write(SESSION + owner, null);
  changed();
}

// ---- What is kept, what waits for the internet -------------------------------------------------------------

/** Paths of the app's own JSON routes that change the business (the rest — messages, clock in … — go online). */
const CALL_KEPT = [/^\/sales$/, /^\/sales\/[^/]+\/payment$/, /^\/stock\/buy$/, /^\/finance\/(income|expense)$/, /^\/trackers\/[^/]+(\/delete)?$/];
/** …and the ones anyone uses online as usual: signing in, messages, notifications, clock in, the session itself. */
const CALL_PERSONAL = [/^\/auth\//, /^\/keepalive$/, /^\/account\//, /^\/messages/, /^\/notifications/, /^\/punch/, /^\/offline\//];
/** Website forms that can't wait: they email someone, make a link, or are about sign-in and owners. */
const WEB_NEEDS_INTERNET = [
  /^employees\/new$/, /^employees\/[^/]+\/reset-password$/, /^settings\/owners/, /^settings\/offline/, /^surveys\//, /^ai\//,
  /^account\//, /^messages\//, /^notifications\//, /^documents\//, /^reports\/punch/,
];
/** Personal things anyone does online as usual (the website allows them during a session). */
const WEB_PERSONAL = [/^account\//, /^messages\//, /^notifications\//, /^documents\//, /^reports\/punch/];

/** For the app's own JSON routes: "keep" · "online" · "wait" (like webRoute). */
export function callRoute(path: string, method: string | undefined): "keep" | "online" | "wait" {
  const p = path.split("?")[0];
  if (current === null || method !== "POST" || CALL_PERSONAL.some((r) => r.test(p))) return "online";
  return CALL_KEPT.some((r) => r.test(p)) ? "keep" : "wait";
}

/** "keep": saved in the outbox · "online": goes to the website as usual · "wait": needs the internet */
export function webRoute(path: string, isFile: boolean): "keep" | "online" | "wait" {
  if (current === null) return "online";
  if (WEB_PERSONAL.some((r) => r.test(path))) return "online";
  if (isFile || WEB_NEEDS_INTERNET.some((r) => r.test(path))) return "wait";
  return "keep";
}

const words = (path: string) =>
  path
    .split("?")[0]
    .split("/")
    .filter((p) => p && !/^\d+$/.test(p) && !/^[A-Za-z0-9_-]{6,}$/.test(p) && !/[A-Z]-?\d/.test(p))
    .join(" ")
    .replace(/-/g, " ");

/** A line people understand in "Waiting to send". */
function describe(kind: "call" | "web", path: string, body: unknown): string {
  const b = (body ?? {}) as Record<string, unknown>;
  const p = path.split("?")[0];
  if (kind === "call") {
    if (p === "/sales") {
      const lines = (b.lines as { quantity: number; unit_price: number }[] | undefined) ?? [];
      const total = lines.reduce((sum, l) => sum + Number(l.quantity || 0) * Number(l.unit_price || 0), 0);
      return `Order · ${b.customer || "Walk-in customer"} · ${total.toLocaleString()}`;
    }
    if (/^\/sales\/[^/]+\/payment$/.test(p)) return `Payment received · ${Number(b.amount || 0).toLocaleString()}`;
    if (p === "/stock/buy") return `Stock bought · ${b.name || "product"} × ${b.quantity}`;
    if (p === "/finance/income") return `Income · ${b.category || ""} · ${Number(b.amount || 0).toLocaleString()}`;
    if (p === "/finance/expense") return `Expense · ${b.category || ""} · ${Number(b.amount || 0).toLocaleString()}`;
    if (p.startsWith("/trackers")) return "Tracker change";
  }
  const w = words(p);
  return w ? w.charAt(0).toUpperCase() + w.slice(1) : p;
}

const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

/** Keep a change in the outbox; returns its line. */
export function keep(kind: "call" | "web", path: string, body: unknown): OutboxItem {
  const item: OutboxItem = { id: newId(), at: new Date().toISOString(), kind, path, body, label: describe(kind, path, body) };
  saveOutbox([...outbox(), item]);
  return item;
}

export const KEPT_MESSAGE = "Saved on this computer. It is sent when you are back online.";
export const WAIT_MESSAGE = "This needs the internet. Do it when you are back online.";

// ---- Starting and ending ----------------------------------------------------------------------------------

/** Take the business offline (the pages were loaded first by the caller). */
export async function startOffline(by: string): Promise<void> {
  const res = await call<{ code: string; lock: { since: string | null } | null }>("/offline/start", { method: "POST", body: { device: navigator.platform || "" } });
  begin({ code: res.code, since: res.lock?.since ?? new Date().toISOString(), by });
}

export interface SyncResult {
  discarded: string | null; // the administrator who ended the session: nothing was sent
  sent: number;
  refused: { label: string; error: string }[];
  stopped: boolean; // the internet went away again: the rest is still waiting
}

/** Back online: ask first, send everything in order, end the session. */
export async function backOnline(onStep: (done: number, total: number) => void): Promise<SyncResult> {
  const s = current;
  const result: SyncResult = { discarded: null, sent: 0, refused: [], stopped: false };
  if (!s) return result;
  const status = await call<{ status: string; ended_by: string | null }>("/offline/status", { method: "POST", body: { code: s.code } });
  if (status.status === "discarded") {
    saveOutbox([]);
    end();
    result.discarded = status.ended_by || "An administrator";
    return result;
  }
  if (status.status === "active") {
    const items = outbox();
    for (let i = 0; i < items.length; i += 1) {
      onStep(i, items.length);
      const item = items[i];
      let ok = false;
      let error = "";
      if (item.kind === "web") {
        const res = await webAction(item.path, item.body as Record<string, string>, { offlineCode: s.code });
        if (res.status === 0) {
          result.stopped = true;
          break;
        }
        ok = res.ok;
        error = res.error ?? Object.values(res.errors)[0] ?? "";
      } else {
        try {
          await call(item.path, { method: "POST", body: item.body, offlineCode: s.code });
          ok = true;
        } catch (e) {
          if (e instanceof ApiError && e.status === 0) {
            result.stopped = true;
            break;
          }
          error = e instanceof ApiError ? e.message : String(e);
        }
      }
      if (ok) result.sent += 1;
      else result.refused.push({ label: item.label, error: error || "Refused" });
      removeFromOutbox(item.id); // sent or refused: never sent twice
    }
    onStep(items.length, items.length);
    if (result.stopped) return result;
    await call("/offline/finish", { method: "POST", body: { code: s.code, sent: result.sent } });
  }
  end();
  return result;
}

/** The website already ended this session (an administrator did, while this computer was away). */
export async function checkStillActive(): Promise<string | null> {
  const s = current;
  if (!s) return null;
  try {
    const status = await call<{ status: string; ended_by: string | null }>("/offline/status", { method: "POST", body: { code: s.code }, background: true });
    if (status.status === "discarded") {
      saveOutbox([]);
      end();
      return status.ended_by || "An administrator";
    }
    if (status.status === "synced") end();
  } catch {
    /* no internet, or signed out: ask again later */
  }
  return null;
}
