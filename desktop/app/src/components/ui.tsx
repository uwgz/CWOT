// Small building blocks shared by the pages: page title, cards, search box, chips, bars, modal and toasts.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLang } from "../i18n";
import { avatarColor, initials, shortAmount } from "../format";
import Icon from "./Icon";
import { webAction } from "../api";

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p className="muted">{sub}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  );
}

export function Card({ title, extra, className = "", children }: { title?: ReactNode; extra?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={`card ${className}`}>
      {(title || extra) && (
        <div className="card-head">
          {title ? <h2>{title}</h2> : <span />}
          {extra && <div className="card-extra">{extra}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/** A search box that waits until typing pauses before searching. */
export function SearchBox({ value, onSearch, placeholder }: { value: string; onSearch: (q: string) => void; placeholder: string }) {
  const [text, setText] = useState(value);
  const first = useRef(true);
  useEffect(() => setText(value), [value]);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const timer = window.setTimeout(() => text !== value && onSearch(text.trim()), 350);
    return () => window.clearTimeout(timer);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <label className="search">
      <Icon name="search" size={17} />
      <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} spellCheck={false} />
      {text && (
        <button type="button" onClick={() => { setText(""); onSearch(""); }} aria-label="Clear">
          <Icon name="x" size={15} />
        </button>
      )}
    </label>
  );
}

// look: "ink" (Orders, Partners), "soft" (small, Finance and Work reports), "solid" (Documents), as on the website
export function Chip({ on, onClick, children, tone, look = "ink" }: { on: boolean; onClick: () => void; children: ReactNode; tone?: "bad" | "info" | "brand" | "good" | "warn"; look?: "ink" | "soft" | "solid" }) {
  return (
    <button type="button" className={`chip chip-look-${look}${on ? " on" : ""}${tone ? ` chip-${tone}` : ""}`} onClick={onClick}>
      {children}
    </button>
  );
}

export function Avatar({ name, size = 36 }: { name: string; size?: number }) {
  return (
    <span className="avatar" style={{ width: size, height: size, background: avatarColor(name), fontSize: size * 0.36 }}>
      {initials(name)}
    </span>
  );
}

/** Ranked bars: top customers, top products, money by category. */
export function BarList({ rows, color, currency }: { rows: { name: string; amount: number }[]; color: string | ((i: number) => string); currency?: string }) {
  const top = Math.max(1, ...rows.map((r) => r.amount));
  return (
    <div>
      {rows.map((r, i) => (
        <div className="bar-row" key={r.name} data-tip={`${r.name}: ${r.amount.toLocaleString("en-US")}${currency ? ` ${currency}` : ""}`}>
          <span className="bar-name">{r.name}</span>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(r.amount * 100) / top}%`, background: typeof color === "string" ? color : color(i) }} />
          </div>
          <b>{shortAmount(r.amount)}</b>
        </div>
      ))}
    </div>
  );
}

export function Stale({ stale, loading }: { stale: boolean; loading: boolean }) {
  const { t } = useLang();
  if (!stale || !loading) return null;
  return (
    <span className="stale">
      <Icon name="refresh" size={13} />
      {t("Updating…")}
    </span>
  );
}

// ---- Modal ----------------------------------------------------------------------------------------

export function Modal({ title, sub, icon, color = "#3b82f6", onClose, children, foot, wide }: {
  title: string;
  sub?: string;
  icon: string;
  color?: string;
  onClose: () => void;
  children: ReactNode;
  foot: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? " modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <span className="modal-icon" style={{ background: `${color}22`, color }}>
            <Icon name={icon} size={20} />
          </span>
          <div>
            <h3>{title}</h3>
            {sub && <p>{sub}</p>}
          </div>
          <button type="button" className="modal-x" onClick={onClose} aria-label="Close">
            <Icon name="x" size={18} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        <div className="modal-foot">{foot}</div>
      </div>
    </div>
  );
}

export function Field({ label, error, children, hint }: { label: string; error?: string | null; children: ReactNode; hint?: string }) {
  return (
    <label className={`field${error ? " field-bad" : ""}`}>
      <span className="field-label">{label}</span>
      {children}
      {error ? <span className="field-err">{error}</span> : hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

// ---- Toasts -------------------------------------------------------------------------------------

type Toast = { id: number; text: string; tone: "good" | "info" | "bad" };
const listeners = new Set<(t: Toast) => void>();
let next = 1;

/** A short message in the corner, like the website's flashes. */
export function toast(text: string, tone: Toast["tone"] = "good"): void {
  const item = { id: next++, text, tone };
  listeners.forEach((fn) => fn(item));
}

export function ToastLayer() {
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => {
    const add = (item: Toast) => {
      setItems((list) => [...list.slice(-3), item]);
      window.setTimeout(() => setItems((list) => list.filter((x) => x.id !== item.id)), item.tone === "bad" ? 9000 : 6000);
    };
    listeners.add(add);
    return () => {
      listeners.delete(add);
    };
  }, []);
  return (
    <div className="toasts" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast toast-${t.tone}`}>
          <Icon name={t.tone === "bad" ? "warn" : t.tone === "info" ? "info" : "check"} size={18} />
          <span>{t.text}</span>
          <button type="button" onClick={() => setItems((list) => list.filter((x) => x.id !== t.id))} aria-label="Close">
            <Icon name="x" size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

// ---- Actions through the website's forms --------------------------------------------------------

/** Run a website form; its messages become toasts. Returns the result (errors per field when refused). */
export async function act(path: string, fields: Parameters<typeof webAction>[1] = {}, opts?: { quiet?: boolean; fetchHeader?: boolean }) {
  const res = await webAction(path, fields, { fetchHeader: opts?.fetchHeader });
  if (!opts?.quiet) {
    res.messages.forEach((m) => toast(m.text, m.tone));
    if (!res.ok && !Object.keys(res.errors).length && res.error) toast(res.error, "bad");
  }
  return res;
}

/** "Are you sure?" before deleting. */
export function Confirm({ title, text, action, danger = true, onYes, onClose }: {
  title: string;
  text: ReactNode;
  action: string;
  danger?: boolean;
  onYes: () => Promise<unknown> | void;
  onClose: () => void;
}) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      title={title}
      icon={danger ? "trash" : "info"}
      color={danger ? "#ef4444" : "#3b82f6"}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-danger" : "btn-pri"}`}
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onYes();
              } finally {
                setBusy(false);
              }
            }}
          >
            {action}
          </button>
        </>
      }
    >
      <p className="confirm-text">{text}</p>
    </Modal>
  );
}

/** The administrators' "seen" eye on a sale, purchase or entry (the sidebar counts go down). */
export function SeenEye({ kind, id, seen, canTick, onChange }: {
  kind: string;
  id: number;
  seen: { on: boolean; tip: string };
  canTick: boolean;
  onChange?: () => void;
}) {
  const [state, setState] = useState(seen ?? { on: false, tip: "" });
  useEffect(() => setState(seen ?? { on: false, tip: "" }), [seen]);
  if (!canTick) {
    return (
      <span className={`seen-eye${state.on ? " on" : ""}`} data-tip={state.tip}>
        <Icon name={state.on ? "eye" : "eye_off"} size={18} />
      </span>
    );
  }
  return (
    <button
      type="button"
      className={`seen-eye${state.on ? " on" : ""}`}
      data-tip={state.tip}
      aria-pressed={state.on}
      aria-label="Seen"
      onClick={async (e) => {
        e.stopPropagation();
        const res = await act(`seen/${kind}/${id}`, { seen: state.on ? "0" : "1" }, { quiet: true, fetchHeader: true });
        const j = res.json as { seen?: boolean; tip?: string } | null;
        if (res.ok && j) {
          setState({ on: Boolean(j.seen), tip: j.tip ?? "" });
          onChange?.();
        } else if (res.error) toast(res.error, "bad");
      }}
    >
      <Icon name={state.on ? "eye" : "eye_off"} size={18} />
    </button>
  );
}

/** Today in the computer's own time zone, as the date boxes want it (2026-12-05). */
export const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

/** Save a file the app received (labels PDF …) to the computer: Windows asks where, like any download. */
export function download(url: string, name: string): void {
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
