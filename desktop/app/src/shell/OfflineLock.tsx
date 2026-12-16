// Someone works offline: everyone else's changing buttons are greyed out (personal pages stay) and say why.
import { useEffect, useState, type RefObject } from "react";
import type { Me } from "../api";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import { Modal } from "../components/ui";

export type Lock = NonNullable<NonNullable<Me["offline"]>["lock"]>;

// What changes something: save / record / delete buttons and the seen eye
const CHANGERS = ".btn-pri, .btn-danger, .btn-danger-ghost, .icon-btn.danger, .seen-eye, [data-change]";
// …but not these: they only show, close, copy, print or download
const VIEW_ONLY = ["Close", "Done", "Cancel", "Copy link", "Link copied", "Print", "Generate report", "Generate", "Download", "Download PDF", "Clock in", "Clock in now", "Making the file…", "Making the PDF…"];

/** Grey out and stop the buttons that change something in this part of the window, while `on`. */
export function useOfflineLock(box: RefObject<HTMLElement | null>, on: boolean, onBlocked: () => void, where = "") {
  const { t } = useLang();
  useEffect(() => {
    const root = box.current;
    if (!root) return;
    const viewOnly = new Set(VIEW_ONLY.map((s) => t(s)));
    const changes = (el: Element | null): HTMLElement | null => {
      const hit = el?.closest(CHANGERS) as HTMLElement | null;
      if (!hit || !root.contains(hit) || hit.closest("[data-offline-open]")) return null;
      if (viewOnly.has((hit.textContent ?? "").trim())) return null;
      return hit;
    };
    const mark = () =>
      root.querySelectorAll(CHANGERS).forEach((el) => {
        const hit = on && changes(el) === el;
        el.classList.toggle("offline-off", hit);
        if (hit) el.setAttribute("aria-disabled", "true");
        else if (el.getAttribute("aria-disabled") === "true") el.removeAttribute("aria-disabled");
      });
    mark();
    if (!on) return;
    let timer = 0;
    const watch = new MutationObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(mark, 40);
    });
    watch.observe(root, { childList: true, subtree: true, characterData: true });
    const stop = (e: Event) => {
      if (!changes(e.target as Element)) return;
      e.preventDefault();
      e.stopPropagation();
      onBlocked();
    };
    root.addEventListener("click", stop, true);
    return () => {
      watch.disconnect();
      window.clearTimeout(timer);
      root.removeEventListener("click", stop, true);
      root.querySelectorAll(".offline-off").forEach((el) => {
        el.classList.remove("offline-off");
        el.removeAttribute("aria-disabled");
      });
    };
  }, [box, on, onBlocked, t, where]); // where: the page (its main box is a new one)
}

/** "Mia is working offline since …" */
export function lockText(lock: Lock, t: (s: string, v?: Record<string, string | number>) => string, lang: string): string {
  const when = lock.since ? new Date(lock.since).toLocaleString(lang, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  return lock.mine
    ? t("You are working offline (since {when}). Changes are made in the desktop app and sent when you come back online.", { when })
    : t("{name} is working offline since {when}. Nothing can be changed until they are back online. You can still view everything, send messages and clock in.", { name: lock.by, when });
}

export function LockBanner({ lock, admin, onSettings }: { lock: Lock; admin: boolean; onSettings: () => void }) {
  const { t, lang } = useLang();
  return (
    <div className="offline-banner" role="status">
      <Icon name="globe" size={18} />
      <span className="grow">{lockText(lock, t, lang)}</span>
      {admin && !lock.mine && (
        <button type="button" className="link-btn" onClick={onSettings} data-offline-open>
          {t("Working offline")} →
        </button>
      )}
    </div>
  );
}

export function LockedModal({ lock, onClose }: { lock: Lock; onClose: () => void }) {
  const { t, lang } = useLang();
  return (
    <Modal
      title={t("You can only view for now")}
      icon="info"
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose} data-offline-open>
          OK
        </button>
      }
    >
      <p className="confirm-text">{lockText(lock, t, lang)}</p>
    </Modal>
  );
}

export function useLockedModal() {
  return useState(false);
}
