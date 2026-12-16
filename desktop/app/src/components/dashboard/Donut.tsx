// "Money out — last 7 days": a ring by category, the total in the middle, and each category's share.
import { useState } from "react";
import { useLang } from "../../i18n";
import { amount, shortAmount } from "../../format";

const COLORS = ["#ef4444", "#f97316", "#a855f7", "#eab308", "#ec4899", "#0ea5e9", "#64748b", "#14b8a6"];

export default function Donut({ items, currency }: { items: { name: string; amount: number }[]; currency: string }) {
  const { t } = useLang();
  const [on, setOn] = useState<number | null>(null);
  const total = items.reduce((a, c) => a + c.amount, 0) || 1;
  const r = 52;
  const C = 2 * Math.PI * r;
  let offset = 0;
  const focus = on !== null ? items[on] : null;
  // Whole-number shares that add up to exactly 100% (largest remainder); a small share that isn't 0 shows as "<1%"
  const raw = items.map((c) => (c.amount * 100) / total);
  const whole = raw.map(Math.floor);
  raw
    .map((v, i) => [v - whole[i], i] as const)
    .sort((a, b) => b[0] - a[0])
    .slice(0, Math.max(0, 100 - whole.reduce((a, b) => a + b, 0)))
    .forEach(([, i]) => {
      whole[i] += 1;
    });
  const share = (i: number) => (whole[i] === 0 && items[i].amount > 0 ? "<1%" : `${whole[i]}%`);

  return (
    <div className="donut">
      <svg viewBox="0 0 150 150" className="donut-ring" role="img" aria-label={t("Money out")}>
        <circle r={r} cx={75} cy={75} fill="none" className="donut-track" strokeWidth={18} />
        {items.map((c, i) => {
          const len = (c.amount / total) * C;
          const dash = Math.max(len - (items.length > 1 ? 2 : 0), 0.5);
          const el = (
            <circle
              key={c.name}
              r={r}
              cx={75}
              cy={75}
              fill="none"
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={on === i ? 22 : 18}
              strokeDasharray={`${dash} ${C - dash}`}
              strokeDashoffset={-offset}
              transform="rotate(-90 75 75)"
              className="donut-arc"
              onMouseEnter={() => setOn(i)}
              onMouseLeave={() => setOn(null)}
            />
          );
          offset += len;
          return el;
        })}
        <text x={75} y={focus ? 68 : 72} textAnchor="middle" className="donut-total">
          {shortAmount(focus ? focus.amount : total)}
        </text>
        <text x={75} y={focus ? 86 : 91} textAnchor="middle" className="donut-cur">
          {focus ? `${((focus.amount * 100) / total).toFixed(1)}%` : currency}
        </text>
      </svg>
      <div className="donut-legend">
        {items.map((c, i) => (
          <div
            key={c.name}
            className={`donut-row${on === i ? " on" : ""}`}
            onMouseEnter={() => setOn(i)}
            onMouseLeave={() => setOn(null)}
            data-tip={`${t(c.name)}: ${amount(c.amount, currency)}`}
          >
            <span>
              <i style={{ background: COLORS[i % COLORS.length] }} />
              {t(c.name)}
            </span>
            <b>{share(i)}</b>
          </div>
        ))}
      </div>
    </div>
  );
}
