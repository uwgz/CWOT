// Finance (administrators; managers see all but the cash and add expenses and rental money).
import { useEffect, useState } from "react";
import { type FinancePage, type FinanceRow, type Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, day, shortAmount } from "../format";
import Icon from "../components/Icon";
import Dropdown from "../components/Dropdown";
import Kpi from "../components/dashboard/Kpi";
import { BarList, Card, Chip, PageHead, SearchBox, SeenEye, Stale } from "../components/ui";
import RecordMoney from "./finance/RecordMoney";
import Proof from "../components/Proof";
import { takeFind } from "../shell/nav";
import { OwnersCard } from "./finance/Owners";
import { CashPosition, EditEntry, EditSalary, GuideModal, LossNumbers, PaySalary, RentalMoney } from "./finance/Actions";

interface Props {
  me: Me;
  onCrumb: (text: string) => void;
  go: (page: string) => void;
  refreshMe: () => void;
}

const months = (m: number | null | undefined, t: (s: string, v?: Record<string, string | number>) => string) =>
  m === null || m === undefined ? "—" : m >= 120 ? t("10+ years") : m < 1 ? t("less than a month") : t("{n} months", { n: m >= 10 ? Math.round(m) : m.toFixed(1) });

const pct = (v: number | null) => (v === null || v === undefined ? "" : `${v.toFixed(1)}%`);

export default function Finance({ me, onCrumb, go, refreshMe }: Props) {
  const { t } = useLang();
  const [period, setPeriod] = useState("7"); // as on the Dashboard: the last 7 days first
  const [kind, setKind] = useState("all");
  const [q, setQ] = useState(() => takeFind("finance"));
  const path = `/finance?${new URLSearchParams({ period, kind, q })}`;
  const { data, stale, error, loading, reload } = useCached<FinancePage>(`${me.user.id}@${me.business.username}`, path);
  const [recording, setRecording] = useState<"income" | "expense" | null>(null);
  const [doing, setDoing] = useState<"" | "salary" | "rental" | "loss" | "profit" | "cash">("");
  const [editing, setEditing] = useState<FinanceRow | null>(null);
  const [proof, setProof] = useState<FinanceRow | null>(null);
  const done = () => {
    setDoing("");
    setEditing(null);
    reload();
    refreshMe();
  };

  useEffect(() => onCrumb(data ? `${t("Income, expenses and salaries")} · ${data.period_text}` : ""), [data, onCrumb, t]);
  const cur = data?.currency ?? me.business.currency;
  const admin = data ? data.admin !== false : me.user.role === "admin";
  const shown = data?.period ?? period;
  const periods = data?.periods?.length
    ? data.periods
    : [["7", "7 days"], ["15", "15 days"], ["30", "30 days"], ["90", "90 days"], ["120", "120 days"], ["180", "180 days"], ["365", "365 days"], ["all", "All time"]].map(([key, label]) => ({ key, label }));
  const k = data?.kpis;
  const pl = data?.pl;

  return (
    <div className="page">
      <PageHead
        title={t("Finance")}
        sub={
          <>
            {t("Income, expenses and salary payments for {name}", { name: me.business.name })}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {/* managers: record expenses and rental money only */}
        {admin && (
          <button type="button" className="btn btn-big" onClick={() => setRecording("income")} disabled={!data}>
            <Icon name="arrow_down" size={16} />
            <span className="lbl-long">{t("Record income")}</span>
            <span className="lbl-short">{t("Income")}</span>
          </button>
        )}
        <button type="button" className="btn btn-big" onClick={() => setRecording("expense")} disabled={!data}>
          <Icon name="arrow_up" size={16} />
          <span className="lbl-long">{t("Record expense")}</span>
          <span className="lbl-short">{t("Expense")}</span>
        </button>
        <button type="button" className="btn btn-big" onClick={() => setDoing("rental")} disabled={!data}>
          <Icon name="key" size={16} />
          {t("Rental")}
        </button>
        {admin && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setDoing("salary")} disabled={!data}>
            <Icon name="wallet" size={16} />
            <span className="lbl-long">{t("Pay salary")}</span>
            <span className="lbl-short">{t("Salary")}</span>
          </button>
        )}
      </PageHead>

      {/* The date range: the same choices as the Dashboard (the last 7 … 365 days, or all time) */}
      <div className="range-row">
        <Dropdown
          buttonClass="btn"
          label={t("Date range")}
          panelClass="dd-narrow"
          align="left"
          button={() => (
            <>
              <Icon name="calendar" size={17} />
              {t(periods.find((p) => p.key === shown)?.label ?? "7 days")}
              <Icon name="chevron_down" size={14} className="chev" />
            </>
          )}
        >
          {(close) =>
            periods.map((p) => (
              <button
                key={p.key}
                type="button"
                role="menuitem"
                className={`dd-item dd-between${p.key === shown ? " dd-here" : ""}`}
                onClick={() => {
                  setPeriod(p.key);
                  close();
                }}
              >
                {t(p.label)}
                {p.key === shown && <Icon name="check" size={16} />}
              </button>
            ))
          }
        </Dropdown>
        {data && <span className="muted small">{data.period_text}</span>}
      </div>

      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data && k && pl && (
        <>
          <div className="kpis kpis-4">
            <Kpi icon="arrow_down" label={t("Income")} value={shortAmount(k.income)} unit={cur} note={t(k.income_count === 1 ? "{n} entry" : "{n} entries", { n: k.income_count })} tone="good" tip={amount(k.income, cur)} />
            <Kpi
              icon="arrow_up"
              label={t("Expenses")}
              value={shortAmount(k.expense)}
              unit={cur}
              note={t(k.expense_count === 1 ? "{n} entry" : "{n} entries", { n: k.expense_count })}
              tip={`${amount(k.expense, cur)} · ${t("rent, bills, transport… — stock and property bought are not expenses")}`}
            />
            <Kpi icon="wallet" label={t("Salaries paid")} value={shortAmount(k.salary)} unit={cur} note={t("{paid} of {staff} paid for {month}", { paid: k.paid_this_month, staff: k.staff, month: k.this_month_label })} tip={amount(k.salary, cur)} />
            <Kpi
              icon="chart"
              label={t("Net cash flow")}
              value={shortAmount(k.net)}
              unit={cur}
              note={k.net >= 0 ? t("More in than out") : t("More out than in")}
              tone={k.net >= 0 ? "good" : "bad"}
              tip={
                `${t("Money in")} ${amount(k.money_in)} − ${t("money out")} ${amount(k.money_out)} = ${amount(k.net, cur)} · ${t("Every kind counts here: stock, property, owner & loans and refunds are cash too, though none is income or an expense.")}`
              }
            />
          </div>

          {/* money with owners who linked their CountWell Personal (administrators) */}
          {admin && data.owners && <OwnersCard owners={data.owners} cur={cur} onDone={done} />}

          {/* how much loss we can afford needs the cash: administrators only */}
          {admin && (
          <Card
            title={t("How much loss can we afford?")}
            extra={
              <>
                <button type="button" className="link" onClick={() => setDoing("loss")}>
                  {t("See how it's calculated")}
                </button>
                <button type="button" className="btn btn-sm" onClick={() => setDoing("cash")}>
                  <Icon name="wallet" size={15} />
                  {data.capacity.configured ? t("Update cash") : t("Enter cash")}
                </button>
              </>
            }
          >
            {data.capacity.configured ? (
              (() => {
                const c = data.capacity;
                const over = c.status === "over" || c.status === "critical";
                return (
                  <>
                    <div className="capacity">
                      <div className="cap-box" data-tip={`${amount(c.capacity ?? 0, cur)} ÷ ${c.target_months} ${t("months")}`}>
                        <span className="muted small">{t("Can afford to lose")}</span>
                        <b>
                          {shortAmount(c.affordable ?? 0)}
                          <small>
                            {cur} {t("/ month")}
                          </small>
                        </b>
                        <span className="muted small">{t("for {n} months", { n: c.target_months ?? 0 })}</span>
                      </div>
                      <div className="cap-box" data-tip={`${t("Cash out − cash in")}, ${c.window_label}`}>
                        <span className="muted small">{c.burn > 0 ? t("Losing now") : t("Gaining now")}</span>
                        <b className={c.burn > 0 ? "tone-bad" : "tone-good"}>
                          {shortAmount(Math.abs(c.burn))}
                          <small>
                            {cur} {t("/ month")}
                          </small>
                        </b>
                        <span className="muted small">
                          {c.months_measured === 1 ? t("average of last month") : c.months_measured > 1 ? t("average of the last {n} months", { n: c.months_measured }) : t("average of this month")}
                        </span>
                      </div>
                      <div className={`cap-box cap-status ${over ? "bad" : "good"}`}>
                        <span className="small">
                          {c.status === "positive" ? t("No loss") : c.status === "critical" ? t("Below the safety reserve") : c.status === "over" ? t("Over the limit") : t("Within the limit")}
                        </span>
                        <b>
                          {c.status === "positive" ? (
                            t("Safe")
                          ) : c.status === "critical" ? (
                            <>
                              {shortAmount(Math.abs(c.capacity ?? 0))}
                              <small>
                                {cur} {t("short")}
                              </small>
                            </>
                          ) : (
                            <>
                              {shortAmount(Math.abs(c.headroom ?? 0))}
                              <small>
                                {cur} {(c.headroom ?? 0) < 0 ? t("/ month over") : t("/ month to spare")}
                              </small>
                            </>
                          )}
                        </b>
                        <span className="small">
                          {c.runway_months === null
                            ? t("More cash comes in than goes out")
                            : c.runway_months >= 120
                              ? t("Cash lasts 10+ years at this rate")
                              : c.runway_months < 1
                                ? t("Cash lasts less than a month")
                                : t("Cash lasts about {time}", { time: months(c.runway_months, t) })}
                        </span>
                      </div>
                    </div>
                    {c.cash_set_at && <p className="hint">{t("Cash counted on {date} · update it every month", { date: day(c.cash_set_at) })}</p>}
                  </>
                );
              })()
            ) : (
              <div className="callout">
                <span>{t("Enter the cash the business has today to see how much loss it can afford.")}</span>
                <button type="button" className="btn btn-pri" onClick={() => setDoing("cash")}>
                  <Icon name="wallet" size={15} />
                  {t("Enter cash position")}
                </button>
              </div>
            )}
          </Card>
          )}

          <div className="grid">
            <Card
              className="span-6"
              title={t("Profit & loss")}
              extra={
                <span className="muted small">
                  {data.period_text} ·{" "}
                  <button type="button" className="link" onClick={() => setDoing("profit")}>
                    {t("How this works")}
                  </button>
                </span>
              }
            >
              <div className="pl">
                {!!pl.returns && (
                  <>
                    <div className="pl-row muted">
                      <span>{t("Sales before returns")}</span>
                      <span>{amount(pl.sales + pl.returns)}</span>
                    </div>
                    <div className="pl-row muted">
                      <span>− {t("Returned by customers")}</span>
                      <span>{amount(pl.returns)}</span>
                    </div>
                  </>
                )}
                <div className="pl-row">
                  <span>
                    {t("Sales")}
                    {!!pl.tax_inside && (
                      <span className="faint" data-tip={t("Every price includes its tax: this part of the sales is collected for the tax office. Record it as an expense (Taxes & fees) when you pay it.")}>
                        {" "}· {t("of which tax")} {amount(pl.tax_inside)}
                      </span>
                    )}
                  </span>
                  <b>{amount(pl.sales)}</b>
                </div>
                <div className="pl-row muted">
                  <span>− {t("Cost of goods sold")}</span>
                  <span>{amount(pl.cogs)}</span>
                </div>
                <div className="pl-row pl-sum">
                  <span>
                    <b>{t("Gross profit")}</b> {pl.gross_margin !== null && <span className="muted">· {pct(pl.gross_margin)}</span>}
                  </span>
                  <b className={pl.gross >= 0 ? "tone-good" : "tone-bad"}>{amount(pl.gross)}</b>
                </div>
                <div className="pl-row muted">
                  <span>+ {t("Other income")}</span>
                  <span>{amount(pl.other_income_total)}</span>
                </div>
                <div className="pl-row muted">
                  <span>− {t("Running costs")} <span className="faint">{t("(rent, bills, transport…)")}</span></span>
                  <span>{amount(pl.running_total)}</span>
                </div>
                <div className="pl-row muted">
                  <span>− {t("Salaries")}</span>
                  <span>{amount(pl.salaries)}</span>
                </div>
                <div className={`pl-net ${pl.net >= 0 ? "good" : "bad"}`}>
                  <span>
                    <b>{pl.net >= 0 ? t("Net profit") : t("Net loss")}</b> {pl.net_margin !== null && `· ${pct(pl.net_margin)}`}
                  </span>
                  <b>{amount(pl.net, cur)}</b>
                </div>
              </div>
            </Card>

            <Card className="span-6" title={t("Profit by product")} extra={<span className="muted small">{data.period_text}</span>}>
              {data.product_profit.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{t("Product")}</th>
                        <th className="num">{t("Sold")}</th>
                        <th className="num">{t("Sales")}</th>
                        <th className="num">{t("Profit")}</th>
                        <th className="num">{t("Margin")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.product_profit.map((r) => (
                        <tr key={r.name}>
                          <td className="strong">{r.name}</td>
                          <td className="num">{amount(r.quantity)}</td>
                          <td className="num">{shortAmount(r.revenue)}</td>
                          <td className={`num strong ${r.profit >= 0 ? "tone-good" : "tone-bad"}`}>{shortAmount(r.profit)}</td>
                          <td className="num">{r.margin === null ? "—" : `${Math.round(r.margin)}%`}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="hint">{t("No sales in this period.")}</p>
              )}
            </Card>

            <Card className="span-6" title={t("Money out by category")} extra={<span className="muted small">{data.period_text}</span>}>
              {data.money_out.length ? <BarList rows={data.money_out.map((r) => ({ ...r, name: t(r.name) }))} color={(i) => ["#ef4444", "#f97316", "#a855f7", "#eab308", "#ec4899", "#64748b", "#0ea5e9"][i % 7]} currency={cur} /> : <p className="hint">{t("Nothing spent in this period.")}</p>}
            </Card>
            <Card className="span-6" title={t("Money in by category")} extra={<span className="muted small">{data.period_text}</span>}>
              {data.money_in.length ? <BarList rows={data.money_in.map((r) => ({ ...r, name: t(r.name) }))} color={(i) => ["#10b981", "#14b8a6", "#3b82f6", "#0ea5e9", "#6366f1"][i % 5]} currency={cur} /> : <p className="hint">{t("Nothing came in during this period.")}</p>}
            </Card>

            <Card
              className="span-12"
              title={t("Transactions")}
              extra={
                <>
                  <div className="chips chips-inline">
                    {data.kinds.map((kd) => (
                      <Chip key={kd.key} look="soft" on={kind === kd.key} onClick={() => setKind(kd.key)}>
                        {t(kd.label)} <span className="chip-count">{kd.count}</span>
                      </Chip>
                    ))}
                  </div>
                  <SearchBox value={q} onSearch={setQ} placeholder={t("Search no., description, name…")} />
                </>
              }
            >
              {data.transactions.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{t("Date")}</th>
                        <th>{t("No.")}</th>
                        <th>{t("Type")}</th>
                        <th>{t("Category")}</th>
                        <th>{t("Description")}</th>
                        <th>{t("Paid to / from")}</th>
                        <th className="num">
                          {t("Amount")} ({cur})
                        </th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {data.transactions.map((x) => {
                        const income = x.kind === "income";
                        const cameIn = income || x.kind === "fin_in" || x.kind === "refund_in";
                        const cost = x.kind === "expense" || x.kind === "salary";      // red; stock, owner & loans …: ink
                        const tone = income ? "good" : x.kind === "expense" ? "bad" : x.kind.replace(/_(in|out)$/, "");
                        const type = t(x.kind_label);
                        return (
                          <tr key={x.id}>
                            <td className="nowrap">{day(x.date)}</td>
                            <td className="mono">{x.number}</td>
                            <td>
                              <span className={`status status-${tone}`}>
                                <i />
                                {type}
                              </span>
                            </td>
                            <td>{t(x.category)}</td>
                            <td className="ellipsis">
                              <b>{x.description}</b> {x.source && <span className="muted small">{t(x.source)}</span>}
                            </td>
                            <td>{x.party || "—"}</td>
                            <td className={`num strong ${income ? "tone-good" : cost ? "tone-bad" : ""}`}>
                              {cameIn ? "+" : "−"}
                              {amount(Math.abs(x.amount))}
                            </td>
                            <td
                              className="row-actions"
                              data-chat-find={x.number || x.description}
                              data-chat-q="1"
                              data-chat-about={`${type} ${x.number || ""} — ${x.description} — ${amount(Math.abs(x.amount))} ${cur}`}
                            >
                              <SeenEye kind={x.seen_kind} id={x.seen_id} seen={x.seen} canTick={admin} onChange={refreshMe} />
                              <button type="button" className="icon-btn" onClick={() => setProof(x)} aria-label={t("Proof")}>
                                <Icon name="proof" size={17} />
                              </button>
                              {x.edit ? (
                                <button type="button" className="icon-btn" onClick={() => setEditing(x)} data-tip={t("Edit")} aria-label={t("Edit")}>
                                  <Icon name="edit" size={17} />
                                </button>
                              ) : x.salary ? (
                                <button type="button" className="icon-btn" onClick={() => setEditing(x)} data-tip={t("Edit or undo the payment")} aria-label={t("Edit")}>
                                  <Icon name="edit" size={17} />
                                </button>
                              ) : x.page ? (
                                <button
                                  type="button"
                                  className="icon-btn brand"
                                  onClick={() => go(x.page as string)}
                                  data-tip={x.page === "sales" ? t("Change it on the Orders page") : x.page === "manufacture" ? t("Change it on the Manufacture page") : t("Change it on the Stock page")}
                                  aria-label={t("Open")}
                                >
                                  <Icon name="arrow" size={17} />
                                </button>
                              ) : x.locked ? (
                                <span className="icon-btn muted" data-tip={t("Recorded by the owner: it can't be changed here")}>
                                  <Icon name="lock" size={16} />
                                </span>
                              ) : null}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="empty">{q || kind !== "all" ? t("No entries match.") : t("Nothing recorded in this period.")}</p>
              )}
            </Card>
          </div>
        </>
      )}

      {recording && data && (
        <RecordMoney
          kind={recording}
          categories={data.categories[recording]}
          onClose={() => setRecording(null)}
          onSaved={() => {
            setRecording(null);
            reload();
            refreshMe();
          }}
        />
      )}
      {data && doing === "salary" && <PaySalary page={data} onClose={() => setDoing("")} onSaved={done} />}
      {data && doing === "rental" && <RentalMoney page={data} onClose={() => setDoing("")} onSaved={done} />}
      {data && doing === "loss" && (
        <GuideModal section="loss-capacity" onClose={() => setDoing("")}>
          <LossNumbers page={data} />
        </GuideModal>
      )}
      {data && doing === "cash" && <CashPosition page={data} onClose={() => setDoing("")} onSaved={done} />}
      {doing === "profit" && <GuideModal section="profit" onClose={() => setDoing("")} />}
      {data && editing?.edit && <EditEntry page={data} row={editing} onClose={() => setEditing(null)} onSaved={done} />}
      {data && editing && !editing.edit && editing.salary && <EditSalary page={data} row={editing} onClose={() => setEditing(null)} onSaved={done} />}
      {proof && <Proof kind="transaction" id={proof.id} title={proof.number || proof.description} onClose={() => setProof(null)} />}
    </div>
  );
}
