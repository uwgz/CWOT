// Hover labels for any data-tip="…" element (one label for the whole app).
import { useEffect, useState } from "react";

interface Shown {
  text: string;
  x: number;
  y: number;
  above: boolean;
}

export default function TipLayer() {
  const [tip, setTip] = useState<Shown | null>(null);

  useEffect(() => {
    let current: HTMLElement | null = null;
    const over = (e: PointerEvent) => {
      const el = (e.target as HTMLElement | null)?.closest?.("[data-tip]") as HTMLElement | null;
      if (el === current) return;
      current = el;
      const text = el?.dataset.tip;
      if (!el || !text) {
        setTip(null);
        return;
      }
      const r = el.getBoundingClientRect();
      const above = r.bottom + 60 > window.innerHeight;
      setTip({ text, x: r.left + r.width / 2, y: above ? r.top - 8 : r.bottom + 8, above });
    };
    const hide = () => {
      current = null;
      setTip(null);
    };
    document.addEventListener("pointerover", over);
    document.addEventListener("pointerdown", hide);
    window.addEventListener("blur", hide);
    window.addEventListener("scroll", hide, true);
    return () => {
      document.removeEventListener("pointerover", over);
      document.removeEventListener("pointerdown", hide);
      window.removeEventListener("blur", hide);
      window.removeEventListener("scroll", hide, true);
    };
  }, []);

  if (!tip) return null;
  const left = Math.max(8, Math.min(window.innerWidth - 168, tip.x));
  return (
    <div
      className="cw-tip"
      role="tooltip"
      style={{ left, top: tip.y, transform: `translate(-50%, ${tip.above ? "-100%" : "0"})` }}
    >
      {tip.text}
    </div>
  );
}
