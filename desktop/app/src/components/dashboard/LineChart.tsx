// "Money in vs money out by day": smooth lines, a tooltip, quiet stretches in grey, drag to zoom (as dashboard.js).
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { useLang } from "../../i18n";
import { amount, axis } from "../../format";
import Icon from "../Icon";

export interface ChartData {
  labels: string[];
  span?: number[] | null;
  sales: number[];
  orders: number[];
  income: number[] | null;
  out: number[] | null;
  profit: number[] | null;
}

interface Props {
  title: string;
  chart: ChartData;
  currency: string;
  group: string; // day | week | month
}

interface View {
  from: number;
  to: number;
  lo?: number;
  hi?: number;
}

const H = 290;
const PAD = { l: 52, r: 24, t: 16, b: 32 };
const SERIES = [
  { key: "income", name: "Money in", color: "#10b981", width: 2.5 },
  { key: "out", name: "Money out", color: "#ef4444", width: 2.5 },
  { key: "sales", name: "Orders", color: "#2563eb", width: 3 },
] as const;

function niceMax(v: number): number {
  if (v <= 0) return 4000;
  const raw = v / 4;
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const n = raw / p;
  return 4 * (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

/** Monotone cubic curve: rounded, but never overshoots (no dip below zero, no bulge above a peak). */
function smoothPath(pts: [number, number][]): string {
  const n = pts.length;
  if (n === 0) return "";
  if (n < 3) return "M" + pts.map((p) => p.join(",")).join("L");
  const dx: number[] = [];
  const m: number[] = [];
  const t: number[] = [];
  for (let i = 0; i < n - 1; i++) {
    dx[i] = pts[i + 1][0] - pts[i][0];
    m[i] = (pts[i + 1][1] - pts[i][1]) / dx[i];
  }
  t[0] = m[0];
  t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) {
    t[i] =
      m[i - 1] * m[i] <= 0
        ? 0
        : (3 * (dx[i - 1] + dx[i])) / ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
  }
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += `C${pts[i][0] + h},${pts[i][1] + h * t[i]} ${pts[i + 1][0] - h},${pts[i + 1][1] - h * t[i + 1]} ${pts[i + 1][0]},${pts[i + 1][1]}`;
  }
  return d;
}

export default function LineChart({ title, chart, currency, group }: Props) {
  const { t } = useLang();
  const wrap = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(760);
  const [view, setView] = useState<View | null>(null);
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);

  useEffect(() => setView(null), [chart]);

  // as wide as the card, so text is never stretched
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(420, Math.round(el.clientWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const all = chart.labels.length;
  const from = view ? view.from : 0;
  const to = view ? view.to : all - 1;
  const labels = chart.labels.slice(from, to + 1);
  const n = labels.length;
  const series = SERIES.filter((s) => chart[s.key] && !hidden.has(s.key)).map((s) => ({
    ...s,
    v: (chart[s.key] as number[]).slice(from, to + 1),
  }));
  const legend = SERIES.filter((s) => chart[s.key]);

  const geo = useMemo(() => {
    let lo = 0;
    let max = niceMax(Math.max(1, ...series.flatMap((s) => s.v)));
    if (view && view.lo !== undefined && view.hi !== undefined) {
      lo = Math.max(0, view.lo);
      max = Math.max(lo + 1, view.hi);
    }
    const step = n > 1 ? (W - PAD.l - PAD.r) / (n - 1) : W - PAD.l - PAD.r;
    const x = (i: number) => (n > 1 ? PAD.l + i * step : (PAD.l + W - PAD.r) / 2);
    const y = (v: number) => PAD.t + (1 - (v - lo) / (max - lo)) * (H - PAD.t - PAD.b);
    return { lo, max, step, x, y };
  }, [series, view, W, n]);

  if (all === 0) return null;
  const { lo, max, step, x, y } = geo;
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((W - PAD.l - PAD.r) / 64))));
  const span = (chart.span ?? []).slice(from, to + 1);
  const sales = series.find((s) => s.key === "sales");
  const quiet = group === "week" ? "{n} quiet weeks in a row" : group === "month" ? "{n} quiet months in a row" : "{n} quiet days in a row";

  // ---- pointer: hover guide, drag to zoom ----
  const toSvg = (e: ReactPointerEvent) => {
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    return { sx: ((e.clientX - r.left) * W) / r.width, sy: ((e.clientY - r.top) * H) / r.height, r };
  };
  const indexAt = (sx: number) => Math.max(0, Math.min(n - 1, Math.round((sx - PAD.l) / (step || 1))));
  const clampY = (sy: number) => Math.max(PAD.t, Math.min(H - PAD.b, sy));
  const valueAt = (sy: number) => lo + (1 - (sy - PAD.t) / (H - PAD.t - PAD.b)) * (max - lo);

  const down = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0 || n < 2) return;
    const { sx, sy } = toSvg(e);
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ x0: sx, y0: sy, x1: sx, y1: sy });
  };
  const move = (e: ReactPointerEvent<SVGSVGElement>) => {
    const { sx, sy, r } = toSvg(e);
    if (drag) {
      setDrag({ ...drag, x1: sx, y1: sy });
      setHover(null);
      return;
    }
    if (sx < PAD.l - step / 2 || sx > W - PAD.r + step / 2) {
      setHover(null);
      return;
    }
    setHover({ i: indexAt(sx), x: e.clientX - r.left, y: e.clientY - r.top });
  };
  const up = () => {
    if (!drag) return;
    const a = Math.min(drag.x0, drag.x1);
    const b = Math.max(drag.x0, drag.x1);
    const i0 = indexAt(a);
    const i1 = indexAt(b);
    if (i1 - i0 >= 1 && b - a >= 12) {
      const next: View = { from: from + i0, to: from + i1 };
      const y0 = clampY(Math.min(drag.y0, drag.y1));
      const y1 = clampY(Math.max(drag.y0, drag.y1));
      if (y1 - y0 >= 12) {
        next.lo = valueAt(y1);
        next.hi = valueAt(y0);
      }
      setView(next);
    }
    setDrag(null);
  };

  const sel = drag
    ? (() => {
        const a = Math.max(PAD.l, Math.min(drag.x0, drag.x1));
        const b = Math.min(W - PAD.r, Math.max(drag.x0, drag.x1));
        const y0 = clampY(Math.min(drag.y0, drag.y1));
        const y1 = clampY(Math.max(drag.y0, drag.y1));
        const tall = y1 - y0 >= 12;
        return b - a < 6 ? null : { x: a, w: b - a, y: tall ? y0 : PAD.t, h: tall ? y1 - y0 : H - PAD.t - PAD.b };
      })()
    : null;

  // ---- the tooltip ----
  const hi = hover ? hover.i : null;
  let tip: ReactNode = null;
  if (hi !== null && hover) {
    const g = from + hi;
    const k = (chart.span ?? [])[g] ?? 1;
    const empty = SERIES.every((s) => !(chart[s.key]?.[g])) && !chart.profit?.[g] && !chart.orders[g];
    const room = wrap.current?.clientWidth ?? W;
    const left = hover.x + 16 + 240 > room ? hover.x - 256 : hover.x + 16;
    tip = (
      <div className="chart-tip" style={{ left: Math.max(4, left), top: Math.max(4, hover.y - 20) }}>
        <div className="chart-tip-head">{labels[hi]}</div>
        {k > 1 ? (
          <>
            <div className="chart-tip-dim">{t(quiet, { n: k })}</div>
            <div className="chart-tip-faint">{t("No orders and no money in or out.")}</div>
          </>
        ) : empty ? (
          <div className="chart-tip-faint">{t("No orders and no money in or out.")}</div>
        ) : (
          <>
            {legend.map((s) => (
              <div className="chart-tip-row" key={s.key}>
                <span>
                  <i style={{ background: s.color }} />
                  {t(s.name)}
                </span>
                <b>{amount((chart[s.key] as number[])[g], currency)}</b>
              </div>
            ))}
            {chart.income && chart.out && (
              <div className="chart-tip-row">
                <span>{t("Net cash")}</span>
                <b>{amount(chart.income[g] - chart.out[g], currency)}</b>
              </div>
            )}
            {chart.profit && (
              <div className="chart-tip-row">
                <span>
                  <i style={{ background: "#a855f7" }} />
                  {t("Profit")}
                </span>
                <b>{amount(chart.profit[g], currency)}</b>
              </div>
            )}
            <div className="chart-tip-faint chart-tip-foot">
              {t(chart.orders[g] === 1 ? "{n} order" : "{n} orders", { n: chart.orders[g] })}
            </div>
          </>
        )}
      </div>
    );
  }

  const ticks = [0, 1, 2, 3, 4].map((k) => lo + ((max - lo) * k) / 4);

  return (
    <section className="card card-chart">
      <div className="card-head">
        <h2>{title}</h2>
        <div className="legend">
          {legend.map((s) => (
            <button
              type="button"
              key={s.key}
              className={`legend-item${hidden.has(s.key) ? " off" : ""}`}
              onClick={() => {
                const next = new Set(hidden);
                if (next.has(s.key)) next.delete(s.key);
                else if (legend.length - next.size > 1) next.add(s.key); // keep at least one line
                setHidden(next);
              }}
            >
              <i style={{ background: s.color }} />
              {t(s.name)}
            </button>
          ))}
          {view && (
            <button type="button" className="btn btn-sm" onClick={() => setView(null)}>
              <Icon name="back" size={14} />
              {t("Reset zoom")}
            </button>
          )}
        </div>
      </div>
      <div className="chart-wrap" ref={wrap}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          role="img"
          aria-label={title}
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={() => setDrag(null)}
          onPointerLeave={() => !drag && setHover(null)}
        >
          <defs>
            <linearGradient id="gArea" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#2563eb" stopOpacity="0.22" />
              <stop offset="1" stopColor="#2563eb" stopOpacity="0" />
            </linearGradient>
            <clipPath id="gClip">
              <rect x={PAD.l - 6} y={PAD.t - 6} width={W - PAD.l - PAD.r + 12} height={H - PAD.t - PAD.b + 12} />
            </clipPath>
          </defs>
          {ticks.map((v, k) => (
            <g key={k}>
              <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} className="grid-line" strokeDasharray={k ? "3 4" : undefined} />
              <text x={PAD.l - 8} y={y(v) + 4} textAnchor="end" className="axis-text">
                {axis(v)}
              </text>
            </g>
          ))}
          {labels.map((l, i) =>
            i % every === 0 ? (
              <text key={`l${i}`} x={x(i)} y={H - 8} textAnchor="middle" className="axis-text">
                {l}
              </text>
            ) : null,
          )}
          {span.map((k, i) => {
            if (k < 2) return null;
            const half = n > 1 ? step / 2 : (W - PAD.l - PAD.r) / 2;
            const a = Math.max(PAD.l, x(i) - half);
            const b = Math.min(W - PAD.r, x(i) + half);
            return <rect key={`q${i}`} x={a} y={PAD.t} width={b - a} height={H - PAD.t - PAD.b} rx={4} className="quiet-band" />;
          })}
          <g clipPath="url(#gClip)">
            {sales && (
              <path
                d={`${smoothPath(sales.v.map((v, i) => [x(i), y(v)]))}L${x(n - 1)},${y(lo)}L${x(0)},${y(lo)}Z`}
                fill="url(#gArea)"
              />
            )}
            {series.map((s) => (
              <path
                key={s.key}
                d={smoothPath(s.v.map((v, i) => [x(i), y(v)]))}
                fill="none"
                stroke={s.color}
                strokeWidth={s.width}
                strokeLinejoin="round"
                strokeLinecap="round"
                className="series-line"
              />
            ))}
            {series.map((s) =>
              s.v.map((v, i) => (
                <circle key={`${s.key}${i}`} cx={x(i)} cy={y(v)} r={3.5} fill={s.color} className="dot" strokeWidth={1.5} />
              )),
            )}
          </g>
          {hi !== null && (
            <>
              <line x1={x(hi)} x2={x(hi)} y1={PAD.t} y2={H - PAD.b} className="guide" strokeDasharray="3 3" />
              {series.map((s) => (
                <circle key={`h${s.key}`} cx={x(hi)} cy={y(s.v[hi])} r={5.5} stroke={s.color} strokeWidth={2.5} className="dot-on" />
              ))}
            </>
          )}
          {sel && <rect x={sel.x} y={sel.y} width={sel.w} height={sel.h} className="zoom-box" />}
        </svg>
        {tip}
      </div>
      <p className="hint">{t("Drag a box over the chart to zoom in on those days and amounts.")}</p>
    </section>
  );
}
