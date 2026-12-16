// A button opening a small panel; closes on an outside click, Escape, or a choice.
import { useEffect, useRef, useState, type ReactNode } from "react";

interface Props {
  button: (open: boolean) => ReactNode;
  buttonClass: string;
  label: string;
  tip?: string;
  panelClass?: string;
  align?: "left" | "right";
  children: (close: () => void) => ReactNode;
}

export default function Dropdown({ button, buttonClass, label, tip, panelClass = "", align = "right", children }: Props) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  return (
    <div className="dd no-drag" ref={box}>
      <button
        type="button"
        className={buttonClass}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        data-tip={open ? undefined : tip}
        onClick={() => setOpen(!open)}
      >
        {button(open)}
      </button>
      {open && (
        <div className={`dd-panel dd-${align} ${panelClass}`} role="menu">
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}
