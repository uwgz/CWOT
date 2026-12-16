// Right-click menus: right-click a line (or "⋮", or long press) to open its actions, made from the buttons in its
// last cell (td.row-actions, hidden in app.css; the "seen" eye too), so each page keeps its rules. Submenus (▸)
// nest. A page can also call openMenu(x, y, items).
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import Icon from "./Icon";
import { useLang } from "../i18n";
import { chatLink } from "../shell/nav";
import { chatAbout } from "./ChatAbout";

export interface MenuItem {
  label: string;
  icon?: ReactNode;
  /** red, and kept at the bottom after a line */
  danger?: boolean;
  disabled?: boolean;
  /** bold: what a double-click does */
  main?: boolean;
  hint?: string;
  onSelect?: () => void;
  /** a menu of its own, opened with ▸ */
  items?: MenuItem[];
  /** what the line is (data-menu-state): shown first, not chosen */
  state?: boolean;
}
/** a line between groups */
export const SEPARATOR: MenuItem = { label: "-" };

type Open = { x: number; y: number; items: MenuItem[] };
let show: ((m: Open | null) => void) | null = null;

/** Open a menu at a point of the window (a page's own menu). */
export function openMenu(x: number, y: number, items: MenuItem[]): void {
  show?.({ x, y, items });
}

// ------------------------------------------------------------------ menus made from a table line's buttons
const ACTIONS = ".row-actions";

function iconOf(el: Element): ReactNode {
  const svg = el.querySelector("svg");
  return svg ? <span className="cm-svg" dangerouslySetInnerHTML={{ __html: svg.outerHTML }} /> : null;
}

function labelOf(el: HTMLElement, t: (s: string) => string): string {
  if (el.classList.contains("seen-eye")) return el.getAttribute("aria-pressed") === "true" ? t("Mark as not seen") : t("Mark as seen");
  return (el.dataset.menuLabel || el.getAttribute("aria-label") || el.textContent || el.dataset.tip || "").trim();
}

function itemOf(el: HTMLElement, t: (s: string) => string): MenuItem | null {
  const label = labelOf(el, t);
  if (!label) return null;
  return {
    label,
    icon: iconOf(el),
    danger: el.classList.contains("danger"),
    // the step the order is at (aria-current): shown, not chosen again
    disabled: (el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true" || el.getAttribute("aria-current") === "true",
    hint: el.getAttribute("aria-current") === "true" ? "✓" : undefined,
    onSelect: () => el.click(),
  };
}

/** The buttons of a line's last cell, in order; <div data-submenu="Change status"> becomes a submenu. */
function itemsIn(box: Element, t: (s: string) => string, actions: MenuItem[], dangers: MenuItem[]): void {
  Array.from(box.children).forEach((child) => {
    const el = child as HTMLElement;
    if (el.matches("[data-submenu]")) {
      const sub: MenuItem[] = [];
      el.querySelectorAll<HTMLElement>("button, a[href]").forEach((b) => {
        const item = itemOf(b, t);
        if (item) sub.push(item);
      });
      if (sub.length) actions.push({ label: el.dataset.submenu ?? "", icon: iconOf(el), items: sub });
      return;
    }
    if (!el.matches("button, a[href]")) {
      itemsIn(el, t, actions, dangers);
      return;
    }
    const item = itemOf(el, t);
    if (!item) return;
    if (el.hasAttribute("data-menu-state")) item.state = true;  // what the line is (Status: Low): first, greyed
    (item.danger ? dangers : actions).push(item);
  });
}

/** The line's own buttons, then Chat (a message about this line) and Copy ▸ (the line, or one of its cells). */
function menuForRow(tr: HTMLElement, t: (s: string) => string): MenuItem[] {
  const cell = tr.querySelector<HTMLElement>(`:scope > ${ACTIONS}`);
  const actions: MenuItem[] = [];
  const dangers: MenuItem[] = [];
  if (cell) itemsIn(cell, t, actions, dangers);
  const states = actions.filter((a) => a.state);
  actions.splice(0, actions.length, ...actions.filter((a) => !a.state));
  // "Open" first and bold, like a double-click
  const open = actions.findIndex((a) => a.label === t("Open"));
  if (open > 0) actions.unshift(...actions.splice(open, 1));
  if (open >= 0) actions[0].main = true;

  // Copy ▸ the whole line, or one of its cells (named by the table's column titles)
  const heads = Array.from(tr.closest("table")?.querySelectorAll("thead th") ?? []).map((th) => th.textContent?.trim() ?? "");
  const text = (el: HTMLElement) => (el.innerText || "").replace(/\s+/g, " ").trim();
  // a table line: its cells; anything else (a list): its parts
  const cells = Array.from(tr.children) as HTMLElement[];
  const parts = cells
    .map((td, i) => ({ name: heads[i] || "", value: td.matches(ACTIONS) ? "" : text(td) }))
    .filter((p) => p.value);
  const copy = (s: string) => () => void navigator.clipboard?.writeText(s);
  const copies: MenuItem[] = [];
  if (parts.length) {
    copies.push({ label: t("Copy line"), onSelect: copy(parts.map((p) => p.value).join("\t")) }, SEPARATOR);
    parts.forEach((p) => p.name && copies.push({ label: p.name, hint: p.value, onSelect: copy(p.value) }));
  }

  // Chat: from the cell's data-chat-about / data-chat-find / data-chat-q
  const d = cell?.dataset ?? {};
  const mono = tr.querySelector<HTMLElement>(".mono");
  const find = (d.chatFind || (mono && mono.innerText.trim()) || parts[0]?.value || "").slice(0, 80);
  const link = parts.length ? chatLink(find, Boolean(d.chatQ)) : "";
  const about = (d.chatAbout || parts.slice(0, 3).map((p) => p.value).join(" — ")).slice(0, 180);

  const all: MenuItem[] = states.length ? [...states, SEPARATOR, ...actions] : [...actions];
  if (link || copies.length) {
    if (all.length) all.push(SEPARATOR);
    if (link) all.push({ label: t("Chat"), icon: <Icon name="chat" size={16} />, onSelect: () => chatAbout(about, link) });
    if (copies.length) all.push({ label: t("Copy"), icon: <Icon name="copy" size={16} />, items: copies });
  }
  if (dangers.length) all.push(SEPARATOR, ...dangers);
  return all;
}

/** The line under the pointer: a table line, or any element whose own child is a .row-actions (Notes' quotes). */
function rowAt(target: EventTarget | null): HTMLElement | null {
  for (let el = target as HTMLElement | null; el && el !== document.body; el = el.parentElement) {
    if (el.matches?.("thead tr")) return null;
    if (el.querySelector?.(`:scope > ${ACTIONS}`)) return el;
  }
  return null;
}

// ------------------------------------------------------------------ the menu on screen
export default function ContextMenuLayer() {
  const { t } = useLang();
  const [menu, setMenu] = useState<Open | null>(null);
  const marked = useRef<HTMLElement | null>(null);

  const close = useCallback(() => {
    marked.current?.classList.remove("cm-row");
    marked.current = null;
    setMenu(null);
  }, []);

  useEffect(() => {
    show = (m) => (m ? setMenu(m) : close());
    const forRow = (tr: HTMLElement, x: number, y: number) => {
      const items = menuForRow(tr, t);
      if (!items.length) return false;
      marked.current?.classList.remove("cm-row");
      tr.classList.add("cm-row");                                  // the line stays marked while its menu is open
      marked.current = tr;
      setMenu({ x, y, items });
      return true;
    };
    const onContext = (e: MouseEvent) => {
      const field = (e.target as HTMLElement).closest("input, textarea, [contenteditable]");
      const tr = field ? null : rowAt(e.target);
      if (tr && forRow(tr, e.clientX, e.clientY)) e.preventDefault();
    };
    const onClick = (e: MouseEvent) => {                          // the "⋮" in the line's last cell
      if (!e.isTrusted) return;                                    // (a menu item pressing the hidden button)
      const td = (e.target as HTMLElement).closest(ACTIONS) as HTMLElement | null;
      if (!td) return;
      const tr = rowAt(td);
      const r = td.getBoundingClientRect();
      if (tr && forRow(tr, r.right - 8, r.bottom - 4)) e.stopPropagation();
    };
    let hold: number | undefined;                                  // a finger held on a line (touch screens)
    const onDown = (e: PointerEvent) => {
      if (e.pointerType !== "touch") return;
      const tr = rowAt(e.target);
      if (!tr) return;
      hold = window.setTimeout(() => forRow(tr, e.clientX, e.clientY), 550);
    };
    const cancel = () => window.clearTimeout(hold);
    document.addEventListener("contextmenu", onContext);
    document.addEventListener("click", onClick, true);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("pointerup", cancel);
    document.addEventListener("pointermove", cancel);
    return () => {
      show = null;
      document.removeEventListener("contextmenu", onContext);
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("pointerup", cancel);
      document.removeEventListener("pointermove", cancel);
    };
  }, [t, close]);

  useEffect(() => {
    if (!menu) return;
    const away = (e: Event) => {
      if (!(e.target as HTMLElement)?.closest?.(".cm")) close();
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("keydown", key);
    window.addEventListener("blur", close);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("keydown", key);
      window.removeEventListener("blur", close);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [menu, close]);

  if (!menu) return null;
  return <MenuList items={menu.items} x={menu.x} y={menu.y} onDone={close} first />;
}

function MenuList({ items, x, y, onDone, first, side }: {
  items: MenuItem[];
  x: number;
  y: number;
  onDone: () => void;
  first?: boolean;
  /** a menu opened from an item: x is that item's left edge, side its right edge */
  side?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y, ready: false });
  const [sub, setSub] = useState<number | null>(null);
  const [active, setActive] = useState(-1);
  const timer = useRef<number | undefined>(undefined);

  // keep it on screen: flip left or up when there's no room
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    const right = side ?? x;
    let left = right + w + 4 > window.innerWidth ? (side !== undefined ? x - w + 4 : x - w) : side !== undefined ? side - 4 : x;
    let top = y + h + 4 > window.innerHeight ? Math.max(4, (side !== undefined ? y + 34 : y) - h) : y;
    left = Math.max(4, Math.min(left, window.innerWidth - w - 4));
    top = Math.max(4, Math.min(top, window.innerHeight - h - 4));
    setPos({ left, top, ready: true });
  }, [x, y, side]);
  useEffect(() => {                                              // (a hidden menu can't take the keys: once shown)
    if (pos.ready && first) ref.current?.focus();
  }, [pos.ready, first]);

  const usable = items.map((it, i) => (it.label !== "-" && !it.disabled ? i : -1)).filter((i) => i >= 0);
  const choose = (it: MenuItem, i: number) => {
    if (it.disabled) return;
    if (it.items) {
      setSub(i);
      return;
    }
    onDone();
    it.onSelect?.();
  };

  const onKey = (e: ReactKeyboardEvent) => {
    if (sub !== null) return;                                   // the open sub-menu has the keys
    const at = usable.indexOf(active);
    if (e.key === "ArrowDown") setActive(usable[(at + 1) % usable.length]);
    else if (e.key === "ArrowUp") setActive(usable[(at - 1 + usable.length) % usable.length]);
    else if ((e.key === "Enter" || e.key === " ") && active >= 0) choose(items[active], active);
    else if (e.key === "ArrowRight" && active >= 0 && items[active].items) setSub(active);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  const subBox = sub !== null ? ref.current?.querySelector<HTMLElement>(`[data-i="${sub}"]`)?.getBoundingClientRect() : null;

  return (
    <>
      <div
        ref={ref}
        className="cm"
        role="menu"
        tabIndex={-1}
        style={{ left: pos.left, top: pos.top, visibility: pos.ready ? "visible" : "hidden" }}
        onKeyDown={onKey}
        onContextMenu={(e) => e.preventDefault()}
      >
        {items.map((it, i) =>
          it.label === "-" ? (
            i > 0 && i < items.length - 1 && items[i - 1].label !== "-" ? <div key={i} className="cm-line" role="separator" /> : null
          ) : (
            <button
              key={i}
              data-i={i}
              type="button"
              role="menuitem"
              aria-haspopup={it.items ? "menu" : undefined}
              aria-expanded={it.items ? sub === i : undefined}
              className={`cm-item${it.danger ? " danger" : ""}${it.main ? " main" : ""}${active === i || sub === i ? " on" : ""}`}
              disabled={it.disabled}
              onPointerEnter={() => {
                setActive(i);
                window.clearTimeout(timer.current);
                timer.current = window.setTimeout(() => setSub(it.items ? i : null), it.items ? 120 : 250);
              }}
              onClick={() => choose(it, i)}
            >
              <span className="cm-icon">{it.icon}</span>
              <span className="cm-label">{it.label}</span>
              {it.hint && !it.items && <span className="cm-hint">{it.hint}</span>}
              {it.items && <span className="cm-more">›</span>}
            </button>
          ),
        )}
      </div>
      {sub !== null && items[sub]?.items && subBox && (
        <SubMenu
          items={items[sub].items!}
          box={subBox}
          onDone={onDone}
          onBack={() => {
            setSub(null);
            ref.current?.focus();
          }}
        />
      )}
    </>
  );
}

function SubMenu({ items, box, onDone, onBack }: { items: MenuItem[]; box: DOMRect; onDone: () => void; onBack: () => void }) {
  return (
    <div
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          onBack();
        }
      }}
    >
      <MenuList items={items} x={box.left} y={box.top - 5} side={box.right} onDone={onDone} first />
    </div>
  );
}
