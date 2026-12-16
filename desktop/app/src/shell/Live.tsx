// Live: the business's "last change" stamp (GET /api/v1/changed) is checked every 10 seconds while in sight. When
// someone else changed something the page reloads, or shows "Something changed" with Refresh while you're busy.
// Our own saves don't count.
import { useEffect, useRef, useState } from "react";
import { call } from "../api";
import { refreshPages } from "../cache";
import { useLang } from "../i18n";
import { workingOffline } from "../offline";

const ASK_EVERY_MS = 10_000;
const CATCH_UP_EVERY_MS = 2_000;
const QUIET_AFTER_TOUCH_MS = 1_500;     // done typing or clicking for this long: safe to load the page again
const OWN_SAVE_MS = 15_000;             // a change within this time after our own save is our own

/** A pop-up is open, or something is being typed into: loading the page again now would lose it. */
function busy(lastTouch: number): boolean {
    if (document.querySelector('[role="dialog"][aria-modal="true"]')) return true;
    const el = document.activeElement as HTMLElement | null;
    const typing = Boolean(el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)));
    return typing || Date.now() - lastTouch < QUIET_AFTER_TOUCH_MS;
}

export default function Live({ onRefresh, paused = false }: { onRefresh: () => void; paused?: boolean }) {
    const { t } = useLang();
    const [bar, setBar] = useState(false);
    const state = useRef({ v: null as string | null, behind: false, asking: false, lastTouch: 0, savedAt: 0 });
    const refresh = useRef(onRefresh);
    refresh.current = onRefresh;

    useEffect(() => {
        if (paused) return;
        const s = state.current;
        const load = () => {
            s.behind = false;
            setBar(false);
            refreshPages(0);
            refresh.current();
        };
        const catchUp = () => {
            if (!s.behind) return;
            if (busy(s.lastTouch)) setBar(true);
            else load();
        };
        const ask = async () => {
            if (s.asking || document.visibilityState !== "visible" || navigator.onLine === false || workingOffline()) return;
            s.asking = true;
            try {
                const { v } = await call<{ v: number | string }>("/changed", { background: true });
                const now = String(v);
                if (s.v === null || Date.now() - s.savedAt < OWN_SAVE_MS) s.v = now;   // first look, or our own save
                else if (now !== s.v) {
                    s.v = now;
                    s.behind = true;
                }
            } catch {
                /* offline or signed out: try again later */
            }
            s.asking = false;
            catchUp();
        };
        const touched = () => {
            s.lastTouch = Date.now();
        };
        const saved = () => {
            s.savedAt = Date.now();
        };
        const visible = () => document.visibilityState === "visible" && ask();
        ask();
        const asking = window.setInterval(ask, ASK_EVERY_MS);
        const catching = window.setInterval(catchUp, CATCH_UP_EVERY_MS);
        document.addEventListener("keydown", touched, true);
        document.addEventListener("pointerdown", touched, true);
        document.addEventListener("visibilitychange", visible);
        window.addEventListener("focus", ask);
        window.addEventListener("online", ask);
        window.addEventListener("cw-saved", saved);
        return () => {
            window.clearInterval(asking);
            window.clearInterval(catching);
            document.removeEventListener("keydown", touched, true);
            document.removeEventListener("pointerdown", touched, true);
            document.removeEventListener("visibilitychange", visible);
            window.removeEventListener("focus", ask);
            window.removeEventListener("online", ask);
            window.removeEventListener("cw-saved", saved);
        };
    }, [paused]);

    if (!bar) return null;
    return (
        <div className="live-bar" role="status">
            <span>{t("Something changed.")}</span>
            <button
                type="button"
                onClick={() => {
                    state.current.behind = false;
                    setBar(false);
                    refreshPages(0);
                    refresh.current();
                }}
            >
                {t("Refresh")}
            </button>
        </div>
    );
}
