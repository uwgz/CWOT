// Each page's last answer, kept on this computer: shown at once, then replaced by the fresh one. Cleared on sign-out.
// After sign-in every allowed page is loaded in the background (warm), and again every few minutes.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, call } from "./api";

// The version is part of the name: when the app's pages change shape, what an older app kept is not shown.
const ALL = "cw.cache.";
const PREFIX = `${ALL}3.`;
const MAX_BYTES = 400_000; // one page's answer; bigger ones aren't kept

function read<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function write(key: string, value: unknown): void {
  try {
    const raw = JSON.stringify(value);
    if (raw.length <= MAX_BYTES) localStorage.setItem(PREFIX + key, raw);
  } catch {
    /* full: not kept */
  }
}

// Pages on screen hear about a fresh answer loaded in the background for them
const listeners = new Map<string, Set<(value: unknown) => void>>();

function publish(key: string, value: unknown): void {
  listeners.get(key)?.forEach((fn) => fn(value));
}

/** Load and keep these pages in the background, a few at a time (pages the person may not open are skipped). */
export async function warm(owner: string, paths: string[], alive: () => boolean = () => true): Promise<void> {
  let next = 0;
  const worker = async () => {
    while (next < paths.length && alive()) {
      const path = paths[next++];
      try {
        const fresh = await call<unknown>(path, { background: true });
        if (!alive()) return;
        write(`${owner}:${path}`, fresh);
        publish(`${owner}:${path}`, fresh);
      } catch {
        /* skipped: the page loads it itself when it opens */
      }
    }
  };
  await Promise.all([worker(), worker(), worker()]);
}

// ---- Never stale on screen: pages reload quietly after a save, when the window comes back, and every minute ----
const REFRESH_EVENT = "cw-refresh-pages";
let refreshTimer = 0;

/** Ask every page on screen to load again (a few at once are merged into one). */
export function refreshPages(delay = 400): void {
  window.clearTimeout(refreshTimer);
  refreshTimer = window.setTimeout(() => window.dispatchEvent(new Event(REFRESH_EVENT)), delay);
}

export function clearCache(): void {
  try {
    Object.keys(localStorage)
      .filter((k) => k.startsWith(ALL))
      .forEach((k) => localStorage.removeItem(k));
  } catch {
    /* nothing kept */
  }
}

// what an older app version kept: gone
try {
  Object.keys(localStorage)
    .filter((k) => k.startsWith(ALL) && !k.startsWith(PREFIX))
    .forEach((k) => localStorage.removeItem(k));
} catch {
  /* nothing kept */
}

/** data: the fresh answer, or the one kept from last time until it arrives (stale = true). */
export function useCached<T>(owner: string, path: string) {
  const key = `${owner}:${path}`;
  const [data, setData] = useState<T | null>(() => read<T>(key));
  const [stale, setStale] = useState(() => read<T>(key) !== null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const ticket = useRef(0);

  const load = useCallback(() => {
    const mine = ++ticket.current;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    call<T>(path, { signal: ctrl.signal })
      .then((fresh) => {
        if (mine !== ticket.current) return;
        setData(fresh);
        setStale(false);
        write(key, fresh);
      })
      .catch((e) => {
        if ((e as Error).name === "AbortError" || mine !== ticket.current) return;
        setError(
          e instanceof ApiError && e.status === 404
            ? "The website doesn't have this page yet: deploy the latest CountWell One to the website, then refresh."
            : e instanceof ApiError
              ? e.message
              : "This page couldn't load.",
        );
      })
      .finally(() => mine === ticket.current && setLoading(false));
    return () => ctrl.abort();
  }, [key, path]);

  // loaded again in the background (every few minutes): shown at once
  useEffect(() => {
    const hear = (value: unknown) => {
      setData(value as T);
      setStale(false);
    };
    const set = listeners.get(key) ?? new Set();
    set.add(hear);
    listeners.set(key, set);
    return () => {
      set.delete(hear);
      if (!set.size) listeners.delete(key);
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  // refreshed quietly: no spinner, no error; what is on screen stays if the website can't be reached
  useEffect(() => {
    const again = () => {
      const mine = ticket.current;
      call<T>(path, { background: true })
        .then((fresh) => {
          if (mine !== ticket.current) return; // the page loaded something else meanwhile
          setData(fresh);
          setStale(false);
          setError(null);
          write(key, fresh);
        })
        .catch(() => undefined);
    };
    window.addEventListener(REFRESH_EVENT, again);
    return () => window.removeEventListener(REFRESH_EVENT, again);
  }, [key, path]); // eslint-disable-line react-hooks/exhaustive-deps

  // another address (a filter, a search …): what was kept for it, then the fresh one
  useEffect(() => {
    const kept = read<T>(key);
    if (kept) {
      setData(kept);
      setStale(true);
    }
    return load();
  }, [key, load]);

  return { data, stale, error, loading, reload: load };
}
