// The Dashboard: figures (money for administrators), money in vs out, where money went, salaries, stock, orders.
import { useEffect, useState } from "react";
import type { Dashboard as Data, Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, avatarColor, day, initials, shortAmount } from "../format";
import Dropdown from "../components/Dropdown";
import Icon from "../components/Icon";
import Kpi, { type Tone } from "../components/dashboard/Kpi";
import LineChart from "../components/dashboard/LineChart";
import Donut from "../components/dashboard/Donut";

const RANGE_KEY = "cw.dashRange";

function savedRange(): number {
  try {
    const v = localStorage.getItem(RANGE_KEY);
    return v === null ? 7 : Number(v);
  } catch {
    return 7;
  }
}

function tone(change: number | null | undefined, goodWhenUp = true): Tone {
  if (change === null || change === undefined || Math.abs(change) < 0.05) return "flat";
  return change > 0 === goodWhenUp ? "good" : "bad";
}

interface Props {
  me: Me;
  onCrumb: (text: string) => void;
  go: (page: string) => void;
}

export default function Dashboard({ me, onCrumb, go }: Props) {
  const { t } = useLang();
  const [days, setDays] = useState(savedRange);
  const owner = `${me.user.id}@${me.business.username}`;
  const { data, error, loading, reload } = useCached<Data>(owner, `/dashboard?days=${days}`);
  const load = () => reload();

  useEffect(() => onCrumb(data?.range_label ?? ""), [data?.range_label, onCrumb]);

  const pick = (value: number) => {
    setDays(value);
    try {
      localStorage.setItem(RANGE_KEY, String(value));
    } catch {
      /* not kept */
    }
  };

  const cur = data?.currency ?? me.business.currency;
  const k = data?.kpis;
  const vs = data ? (data.days ? t("vs previous {n} days", { n: data.days }) : data.compare_text) : "";
  const change = (c: number | null) =>
    c === null || c === undefined ? t("Nothing to compare yet") : `${c >= 0 ? "▲" : "▼"} ${Math.abs(c).toFixed(1)}% ${vs}`;
  const rangeName = (d: number, label: string) => (d ? t(label) : t("All time"));
  const per = data?.group === "week" ? "week" : data?.group === "month" ? "month" : "day";

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t("Dashboard")}</h1>
          <p className="muted">
            {me.business.name}
            {data ? ` · ${data.range_label} · ${t("amounts in {cur}", { cur })}` : ""}
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className={`btn btn-icon${loading ? " spinning" : ""}`}
            onClick={() => load()}
            disabled={loading}
            aria-label={t("Refresh")}
            data-tip={t("Refresh")}
          >
            <Icon name="refresh" size={17} />
          </button>
          <Dropdown
            buttonClass="btn"
            label={t("Date range")}
            panelClass="dd-narrow"
            button={() => (
              <>
                <Icon name="calendar" size={17} />
                {rangeName(days, data?.ranges.find((r) => r.days === days)?.label ?? `${days} days`)}
                <Icon name="chevron_down" size={14} className="chev" />
              </>
            )}
          >
            {(close) =>
              (data?.ranges ?? [{ days: 7, label: "7 days" }]).map((r) => (
                <button
                  key={r.days}
                  type="button"
                  role="menuitem"
                  className={`dd-item dd-between${r.days === days ? " dd-here" : ""}`}
                  onClick={() => {
                    pick(r.days);
                    close();
                  }}
                >
                  {rangeName(r.days, r.label)}
                  {r.days === days && <Icon name="check" size={16} />}
                </button>
              ))
            }
          </Dropdown>
        </div>
      </div>

      {error && (
        <div className="alert alert-bad" role="alert">
          <Icon name="warn" size={18} />
          <span>{error}</span>
          <button type="button" className="btn btn-sm" onClick={() => load()}>
            {t("Refresh")}
          </button>
        </div>
      )}

      {!data ? (
        loading && (
          <div className="kpis">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="kpi skeleton" />
            ))}
          </div>
        )
      ) : (
        k && (
          <div className="dash">
            <div className="kpis">
              <Kpi
                icon="cart"
                label={t("Orders")}
                value={shortAmount(k.sales)}
                unit={cur}
                note={change(k.sales_change)}
                tone={tone(k.sales_change)}
                tip={`${t(k.orders === 1 ? "{n} order" : "{n} orders", { n: k.orders })} · ${amount(k.sales, cur)}`}
              />
              {data.money ? (
                <>
                  <Kpi
                    icon="chart"
                    label={t("Profit")}
                    value={shortAmount(k.profit)}
                    unit={cur}
                    note={k.profit_margin !== null ? t("Margin {pct}%", { pct: k.profit_margin.toFixed(1) }) : t("No income yet")}
                    tone={(k.profit ?? 0) >= 0 ? "good" : "bad"}
                    tip={amount(k.profit, cur)}
                  />
                  <Kpi
                    icon="arrow_down"
                    label={t("Money in")}
                    value={shortAmount(k.income)}
                    unit={cur}
                    note={change(k.income_change)}
                    tone={tone(k.income_change)}
                    tip={amount(k.income, cur)}
                  />
                  <Kpi
                    icon="arrow_up"
                    label={t("Money out")}
                    value={shortAmount(k.money_out)}
                    unit={cur}
                    note={change(k.money_out_change)}
                    tone={tone(k.money_out_change, false)}
                    tip={amount(k.money_out, cur)}
                  />
                  <Kpi
                    icon="wallet"
                    label={t("Net cash flow")}
                    value={shortAmount(k.net)}
                    unit={cur}
                    note={(k.net ?? 0) >= 0 ? t("More in than out") : t("More out than in")}
                    tone={(k.net ?? 0) >= 0 ? "good" : "bad"}
                    tip={`${amount(k.net, cur)} · ${t("Before: {n}", { n: amount(k.net_last) })}`}
                  />
                </>
              ) : (
                <>
                  <Kpi icon="check" label={t("Number of orders")} value={String(k.orders)} note={t("Before: {n}", { n: k.orders_last })} tip={vs} />
                  <Kpi icon="people" label={t("Team")} value={String(k.employees)} note={t("Current staff")} />
                </>
              )}
              <Kpi
                icon="warn"
                label={t("Stock alerts")}
                value={String(data.low_stock.length)}
                unit={t("items")}
                note={data.low_stock.length ? t("Below minimum") : t("All good")}
                tone={data.low_stock.length ? "bad" : "good"}
                tip={data.low_stock.length ? data.low_stock.map((p) => p.name).join(", ") : t("Every item is at or above its minimum")}
              />
            </div>

            <div className="grid">
              <div className={data.money ? "span-8" : "span-12"}>
                <LineChart
                  title={t(data.money ? `Money in vs money out by ${per}` : `Sales by ${per}`)}
                  chart={data.chart}
                  currency={cur}
                  group={data.group}
                />
              </div>

              {data.money && (
                <section className="card span-4">
                  <div className="card-head">
                    <h2>{data.days ? t("Money out — last {n} days", { n: data.days }) : t("Money out — all time")}</h2>
                    <button type="button" className="link" onClick={() => go("finance")}>
                      {t("Finance →")}
                    </button>
                  </div>
                  {data.out_categories.length ? (
                    <Donut items={data.out_categories} currency={cur} />
                  ) : (
                    <p className="hint">{t("Nothing spent in this period.")}</p>
                  )}
                </section>
              )}

              {data.money && data.payroll && (
                <section className="card span-4">
                  <div className="card-head">
                    <h2>{t("Salaries — {month}", { month: data.month_label })}</h2>
                    <button type="button" className="link" onClick={() => go("employees")}>
                      {t("Pay →")}
                    </button>
                  </div>
                  <div className="big-number">
                    {data.payroll.paid_count}
                    <small>
                      {" "}
                      / {data.payroll.staff_count} {t("paid")}
                    </small>
                  </div>
                  <div className="split-bar">
                    {data.payroll.paid_count > 0 && (
                      <div
                        className="good"
                        style={{ flex: data.payroll.paid_count }}
                        data-tip={`${t("Paid")}: ${amount(data.payroll.paid, cur)}`}
                      />
                    )}
                    {data.payroll.staff_count - data.payroll.paid_count > 0 && (
                      <div
                        className="rest"
                        style={{ flex: data.payroll.staff_count - data.payroll.paid_count }}
                        data-tip={data.payroll.unpaid.join(", ")}
                      />
                    )}
                  </div>
                  <div className="stat-row">
                    <span>
                      <i className="dot-good" />
                      {t("Paid")}
                    </span>
                    <b>{amount(data.payroll.paid)}</b>
                  </div>
                  <div className="stat-row">
                    <span>
                      <i className="dot-rest" />
                      {t("Still to pay")}
                    </span>
                    <b>{amount(data.payroll.remaining)}</b>
                  </div>
                </section>
              )}

              <section className={`card ${data.money ? "span-4" : "span-6"}`}>
                <div className="card-head">
                  <h2>{t("Stock to watch")}</h2>
                  <button type="button" className="link" onClick={() => go("stock")}>
                    {t("Stock →")}
                  </button>
                </div>
                {data.watch.length ? (
                  <>
                    {data.watch.map((p) => {
                      const top = Math.max(p.min_level * 2, p.quantity, 1);
                      return (
                        <div
                          className="bar-row"
                          key={p.sku}
                          data-tip={`${p.name} · ${p.sku} · ${amount(p.quantity)} ${t("in stock")} · ${t("minimum")} ${amount(p.min_level)}`}
                        >
                          <span className="bar-name">{p.name}</span>
                          <div className="bar-track">
                            <div className={`bar-fill${p.low ? " low" : ""}`} style={{ width: `${Math.max(0, (p.quantity * 100) / top)}%` }} />
                            <div className="bar-marker" style={{ left: `${(p.min_level * 100) / top}%` }} />
                          </div>
                          <b>{amount(p.quantity)}</b>
                        </div>
                      );
                    })}
                    <p className="hint">{t("Line = minimum level")}</p>
                  </>
                ) : (
                  <p className="hint">{t("No products yet.")}</p>
                )}
              </section>

              <section className={`card ${data.money ? "span-4" : "span-6"}`}>
                <div className="card-head">
                  <h2>{t("Recent orders")}</h2>
                  <button type="button" className="link" onClick={() => go("sales")}>
                    {t("Orders →")}
                  </button>
                </div>
                {data.recent_sales.length ? (
                  data.recent_sales.map((s) => (
                    <div
                      className="list-item"
                      key={s.number}
                      data-tip={[s.number, s.items, s.notes].filter(Boolean).join(" · ")}
                    >
                      <span className="avatar" style={{ background: avatarColor(s.customer) }}>
                        {initials(s.customer)}
                      </span>
                      <div className="list-meta">
                        <div>{s.customer}</div>
                        <div>
                          {s.number} · {day(s.date)}
                        </div>
                      </div>
                      <div className="list-value">
                        {amount(s.total)}
                        {s.pending > 0 && <span className="pill pill-warn">{amount(s.pending)}</span>}
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="hint">{t("No orders yet.")}</p>
                )}
              </section>
            </div>
          </div>
        )
      )}
    </div>
  );
}
