// The Windows host (desktop/host, WebView2): where CountWell One is, and opening links in the browser. Works in a
// plain browser too (`npm run dev`).

interface HostInfo {
  apiBase?: string;
  version?: string;
  host?: string;
}

interface WebViewBridge {
  postMessage(message: unknown): void;
  addEventListener(type: "message", listener: (e: { data: unknown }) => void): void;
  removeEventListener(type: "message", listener: (e: { data: unknown }) => void): void;
}

declare global {
  interface Window {
    COUNTWELL?: HostInfo;
    chrome?: { webview?: WebViewBridge };
  }
}

const info: HostInfo = window.COUNTWELL ?? {};

export const API_BASE: string = (info.apiBase || import.meta.env.VITE_API_BASE || "http://127.0.0.1:5000").replace(
  /\/+$/,
  "",
);
export const APP_VERSION: string = info.version ?? "dev";
export const IN_WINDOWS_APP = Boolean(window.chrome?.webview);

/** Open a web page in the person's own browser (never inside the app). */
export function openExternal(url: string): void {
  if (window.chrome?.webview) {
    window.chrome.webview.postMessage({ type: "openExternal", url });
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

// ---- The window (no Windows title bar: the app draws its own top and buttons) ----------------------------

/** Minimize, maximize (or restore) or close the window. */
export function windowAction(action: "minimize" | "maximize" | "close"): void {
  window.chrome?.webview?.postMessage({ type: "window", action });
}

/** The thin strip above the page (to grab the top edge) takes this colour. */
export function setChromeColor(color: string): void {
  window.chrome?.webview?.postMessage({ type: "chrome", color });
}

/** Called with true / false whenever the window is maximized or restored. */
export function onWindowState(fn: (maximized: boolean) => void): () => void {
  const bridge = window.chrome?.webview;
  if (!bridge) return () => undefined;
  const listener = (e: { data: unknown }) => {
    const d = e.data as { type?: string; maximized?: boolean } | null;
    if (d && d.type === "windowState") fn(Boolean(d.maximized));
  };
  bridge.addEventListener("message", listener);
  return () => bridge.removeEventListener("message", listener);
}

// ---- Automatic updates (desktop/host/Updater.cs) ---------------------------------------------------------

/** Called with the new version once it is downloaded and waiting for a restart. */
export function onUpdateReady(fn: (version: string) => void): () => void {
  const bridge = window.chrome?.webview;
  if (!bridge) return () => undefined;
  const listener = (e: { data: unknown }) => {
    const d = e.data as { type?: string; version?: string } | null;
    if (d && d.type === "updateReady" && d.version) fn(d.version);
  };
  bridge.addEventListener("message", listener);
  return () => bridge.removeEventListener("message", listener);
}

/** Close, put the new version in place and open again. */
export function applyUpdate(): void {
  window.chrome?.webview?.postMessage({ type: "applyUpdate" });
}

// ---- The sign-in this computer remembers (desktop/host/SavedSignIn.cs, encrypted by Windows) ---------------

export interface SavedSignIn {
  username: string;
  password: string;
}

/** The remembered username and password for a business, or null (outside the Windows app: the username only). */
export function savedSignIn(business: string): Promise<SavedSignIn | null> {
  const key = "cw.user." + business.toLowerCase();
  const fallback = (): SavedSignIn | null => {
    try {
      const username = localStorage.getItem(key);
      return username ? { username, password: "" } : null;
    } catch {
      return null;
    }
  };
  const bridge = window.chrome?.webview;
  if (!bridge) return Promise.resolve(fallback());
  return new Promise((resolve) => {
    const done = (value: SavedSignIn | null) => {
      bridge.removeEventListener("message", listener);
      clearTimeout(timer);
      resolve(value);
    };
    const listener = (e: { data: unknown }) => {
      const d = e.data as { type?: string; business?: string; username?: string | null; password?: string | null } | null;
      if (!d || d.type !== "signIn" || (d.business ?? "").toLowerCase() !== business.toLowerCase()) return;
      done(d.username ? { username: d.username, password: d.password ?? "" } : fallback());
    };
    const timer = setTimeout(() => done(fallback()), 1500);   // no answer from the host
    bridge.addEventListener("message", listener);
    bridge.postMessage({ type: "signIn.get", business });
  });
}

/** After a correct password: remember the username (and the password when `withPassword`) for next time. */
export function rememberSignIn(business: string, username: string, password: string, withPassword: boolean): void {
  try {
    localStorage.setItem("cw.user." + business.toLowerCase(), username.trim());
  } catch {
    /* not remembered */
  }
  const bridge = window.chrome?.webview;
  if (!bridge) return;
  if (withPassword) bridge.postMessage({ type: "signIn.remember", business, username: username.trim(), password });
  else bridge.postMessage({ type: "signIn.forget", business });
}

/** Whether this app runs inside the Windows app (which can keep a password safely). */
export function canKeepPassword(): boolean {
  return Boolean(window.chrome?.webview);
}

/** The password was changed in the app: keep the remembered one in step (only if this computer remembers it). */
export function passwordChanged(business: string, username: string, password: string): void {
  let keep = true;
  try {
    keep = localStorage.getItem("cw.keepSignIn") !== "0";
  } catch {
    /* default: remembered */
  }
  if (keep && canKeepPassword()) rememberSignIn(business, username, password, true);
}
