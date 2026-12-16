// View full analysis: every number behind the suggestions, worked out when it opens and never saved, laid out as
// the website's full analysis page.
import { useEffect, useState } from "react";
import { call } from "../../api";
import { useLang } from "../../i18n";
import { day, monthYear } from "../../format";
import { Card, PageHead, toast } from "../../components/ui";

type Pair = [string, string | number];

interface Full {
    currency: string;
    dates: Record<string, string | number | null>;
    rules: { window: number; min_days: number; product_days: number; product_sales: number; dead_days: number };
    inputs: Pair[];
    sales: Pair[];
    window: Pair[];
    per_month: Pair[];
    net_negative: boolean;
    ahead: Pair[];
    products: { name: string; sku: string; sold: number; sales: string; cost: string; gross: string; margin: string; share: string; discount: string; returned: string | number; loss: boolean }[];
    stock: { name: string; sku: string; in_stock: number; minimum: number; value: string; since: string | null; days_in_stock: string | number; sold: number; per_day: string; days_left: string; last_sale: string | null; lead: string | number; enough: boolean; dead: boolean }[];
    months: { month: string; sales: string; cogs: string; gross: string; running: string; salaries: string; net: string; negative: boolean }[];
    running: [string, string][];
    team: { employees: number; payroll: string; owed_window: string; periods: [string, string, string, string][] };
    waste: { spoiled: number; cost: string };
    check: [string, string, string, boolean][];
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export default function FullAnalysis({ branch, onClose }: { branch: string; onClose: () => void }) {
    const { t } = useLang();
    const [f, setF] = useState<Full | null>(null);
    useEffect(() => {
        call<{ full: Full }>("/insights/full")
            .then((r) => setF(r.full))
            .catch((e) => {
                toast((e as Error).message, "bad");
                onClose();
            });
    }, []); // eslint-disable-line react-hooks/exhaustive-deps
    const d = (v: string | number | null | undefined) => (v ? day(String(v)) : "—");
    const list = (rows: Pair[], bad = "") => (
        <dl className="fa-list">
            {rows.map(([k, v]) => (
                <div key={k} style={{ display: "contents" }}>
                    <dt>{t(k)}</dt>
                    <dd className={k === bad ? "tone-bad" : undefined}>{v}</dd>
                </div>
            ))}
        </dl>
    );

    return (
        <div className="page">
            <PageHead title={t("Full analysis")} sub={t("Everything behind the AI suggests of {branch}", { branch })}>
                <button type="button" className="btn" onClick={onClose}>
                    {t("AI suggests")}
                </button>
            </PageHead>
            <p className="muted small fa-lead">{t("Worked out now, from the records as they are this minute. Open it again for the latest numbers.")}</p>
            {!f ? (
                <p className="muted">{t("Working it out…")}</p>
            ) : (
                <div className="fa">
                    <Card title={t("Dates")}>
                        <div className="fa-dates">
                            <p>
                                <span className="muted">{t("Today")}:</span> <b>{d(f.dates.today)}</b> <span className="faint">{t("(the business's time zone)")}</span>
                            </p>
                            <p>
                                <span className="muted">{t("First sale")}:</span> <b>{d(f.dates.first_sale)}</b>
                            </p>
                            <p>
                                <span className="muted">{t("First stock")}:</span> <b>{d(f.dates.first_stock)}</b>
                            </p>
                            <p>
                                <span className="muted">{t("First record of any kind")}:</span> <b>{d(f.dates.first_record)}</b>
                            </p>
                            <p>
                                <span className="muted">{t("Days of sales")}:</span> <b>{f.dates.days_of_sales ?? 0}</b>
                            </p>
                            <p>
                                <span className="muted">{t("Window")}:</span>{" "}
                                <b>
                                    {d(f.dates.window_start)} → {d(f.dates.today)}
                                </b>{" "}
                                ({t("{n} days", { n: f.dates.window_days ?? 0 })})
                            </p>
                        </div>
                        <p className="faint tiny fa-note">
                            {t("Rates (“a month”) are measured from the first sale, at most the last {window} days, and only after {min} days of sales. A month = 30.44 days.", { window: f.rules.window, min: f.rules.min_days })}
                        </p>
                    </Card>

                    <Card title={t("Records read")}>
                        <div className="fa-chips">
                            {f.inputs.map(([k, v]) => (
                                <span key={k}>
                                    {t(k)}: <b>{v}</b>
                                </span>
                            ))}
                        </div>
                    </Card>

                    <Card title={t("Check against the Finance page")}>
                        <p className="muted tiny fa-sub">{t("The same days, worked out twice: here, and by the Finance page's own functions. A difference would be a bug.")}</p>
                        <table className="fa-table">
                            <thead>
                                <tr>
                                    <th />
                                    <th className="num">{t("Here")}</th>
                                    <th className="num">{t("Finance page")}</th>
                                    <th />
                                </tr>
                            </thead>
                            <tbody>
                                {f.check.map(([what, mine, theirs, same]) => (
                                    <tr key={what}>
                                        <td>{t(cap(what))}</td>
                                        <td className="num">{mine}</td>
                                        <td className="num">{theirs}</td>
                                        <td className={`strong ${same ? "tone-good" : "tone-bad"}`}>{same ? `✓ ${t("Same")}` : `✗ ${t("Different")}`}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </Card>

                    <div className="fa-two">
                        <Card title={t("The window, in total")}>{list(f.window)}</Card>
                        <Card title={t("Per month")}>
                            {list([...f.per_month, ...f.ahead], f.net_negative ? f.per_month[f.per_month.length - 1]?.[0] : "")}
                            <p className="faint tiny fa-note">
                                {t("Per month = window total ÷ days of the window × 30.44. Break-even = (running costs + salaries a month from now − other income) ÷ gross margin.")}
                            </p>
                        </Card>
                    </div>

                    <Card title={t("Sales and customers (window)")}>
                        <dl className="fa-grid3">
                            {f.sales.map(([k, v]) => (
                                <div key={k}>
                                    <dt>{t(k)}</dt>
                                    <dd>{v}</dd>
                                </div>
                            ))}
                        </dl>
                    </Card>

                    <Card title={t("Products sold (window)")}>
                        <p className="muted tiny fa-sub">{t("Cost: the stock's average cost when each item was sold. Margin = (sales − cost) ÷ sales.")}</p>
                        {f.products.length ? (
                            <div className="table-wrap">
                                <table className="fa-table">
                                    <thead>
                                        <tr>
                                            <th>{t("Product")}</th>
                                            <th className="num">{t("Sold")}</th>
                                            <th className="num">{t("Sales")}</th>
                                            <th className="num">{t("Cost")}</th>
                                            <th className="num">{t("Gross profit")}</th>
                                            <th className="num">{t("Margin")}</th>
                                            <th className="num">{t("Share of sales")}</th>
                                            <th className="num">{t("Discounts")}</th>
                                            <th className="num">{t("Returned")}</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {f.products.map((r) => (
                                            <tr key={r.sku}>
                                                <td>
                                                    <b>{r.name}</b> <span className="faint">{r.sku}</span>
                                                </td>
                                                <td className="num">{r.sold.toLocaleString("en-US")}</td>
                                                <td className="num">{r.sales}</td>
                                                <td className="num">{r.cost}</td>
                                                <td className={`num${r.loss ? " tone-bad" : ""}`}>{r.gross}</td>
                                                <td className="num">{r.margin}</td>
                                                <td className="num">{r.share}</td>
                                                <td className="num">{r.discount}</td>
                                                <td className="num">{r.returned}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        ) : (
                            <p className="muted small">{t("Nothing sold in the window.")}</p>
                        )}
                    </Card>

                    <Card title={t("Stock")}>
                        <p className="muted tiny fa-sub">
                            {t(
                                "Days in stock: since it first came in. Sold a day = sold in the window ÷ its days in stock (never more than the window). Days left = in stock ÷ sold a day. A product is judged (too much stock, reorder) only after {days} days in stock and {sales} sales. A product in stock for {dead} days or more with no sale in that time is dead stock, whatever its pace.",
                                { days: f.rules.product_days, sales: f.rules.product_sales, dead: f.rules.dead_days },
                            )}
                        </p>
                        <div className="table-wrap">
                            <table className="fa-table">
                                <thead>
                                    <tr>
                                        <th>{t("Product")}</th>
                                        <th className="num">{t("In stock")}</th>
                                        <th className="num">{t("Minimum")}</th>
                                        <th className="num">{t("Value (cost)")}</th>
                                        <th>{t("In since")}</th>
                                        <th className="num">{t("Days in stock")}</th>
                                        <th className="num">{t("Sold")}</th>
                                        <th className="num">{t("Sold a day")}</th>
                                        <th className="num">{t("Days left")}</th>
                                        <th>{t("Last sale")}</th>
                                        <th className="num">{t("Delivery days")}</th>
                                        <th>{t("Judged")}</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {f.stock.map((r) => (
                                        <tr key={r.sku}>
                                            <td>
                                                <b>{r.name}</b> <span className="faint">{r.sku}</span>
                                            </td>
                                            <td className="num">{r.in_stock.toLocaleString("en-US")}</td>
                                            <td className="num">{r.minimum.toLocaleString("en-US")}</td>
                                            <td className="num">{r.value}</td>
                                            <td>{d(r.since)}</td>
                                            <td className="num">{r.days_in_stock}</td>
                                            <td className="num">{r.sold.toLocaleString("en-US")}</td>
                                            <td className="num">{r.per_day}</td>
                                            <td className="num">{r.days_left}</td>
                                            <td>{d(r.last_sale)}</td>
                                            <td className="num">{r.lead}</td>
                                            <td className={r.dead ? "strong tone-bad" : r.enough ? "tone-good" : "faint"}>{r.dead ? t("Dead stock") : r.enough ? t("Yes") : t("Not yet")}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </Card>

                    <div className="fa-two">
                        <Card title={t("Running costs (window)")}>
                            <p className="muted tiny fa-sub">{t("The Finance page's rules: equipment and expenses paid ahead count month by month; stock bought counts only when it sells.")}</p>
                            {f.running.length ? list(f.running) : <p className="muted small">{t("None in the window.")}</p>}
                        </Card>
                        <Card title={t("Team")}>
                            <p className="small fa-sub">
                                {t("{n} team members · {payroll} a month · owed over the window: {owed}", { n: f.team.employees, payroll: f.team.payroll, owed: f.team.owed_window })}{" "}
                                <span className="faint">{t("(for the days each person was employed)")}</span>
                            </p>
                            {f.team.periods.length ? (
                                <table className="fa-table">
                                    <thead>
                                        <tr>
                                            <th>{t("Finished month")}</th>
                                            <th className="num">{t("Owed")}</th>
                                            <th className="num">{t("Paid")}</th>
                                            <th className="num">{t("Not paid")}</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {f.team.periods.map(([period, owed, paid, left]) => (
                                            <tr key={period}>
                                                <td>{period}</td>
                                                <td className="num">{owed}</td>
                                                <td className="num">{paid}</td>
                                                <td className="num">{left}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            ) : (
                                <p className="faint tiny">{t("No finished month since the first sale yet: the month that is running isn't checked.")}</p>
                            )}
                            {f.waste.spoiled > 0 && <p className="small fa-note">{t("Spoiled in manufacturing: {n} items, {cost}.", { n: f.waste.spoiled, cost: f.waste.cost })}</p>}
                        </Card>
                    </div>

                    <Card title={t("Month by month")}>
                        <p className="muted tiny fa-sub">{t("Full months since the first sale (the running month isn't included). Salaries: as paid that month.")}</p>
                        {f.months.length ? (
                            <div className="table-wrap">
                                <table className="fa-table">
                                    <thead>
                                        <tr>
                                            <th>{t("Month")}</th>
                                            <th className="num">{t("Sales")}</th>
                                            <th className="num">{t("Cost of goods")}</th>
                                            <th className="num">{t("Gross profit")}</th>
                                            <th className="num">{t("Running costs")}</th>
                                            <th className="num">{t("Salaries paid")}</th>
                                            <th className="num">{t("Net")}</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {f.months.map((m) => (
                                            <tr key={m.month}>
                                                <td>{monthYear(m.month)}</td>
                                                <td className="num">{m.sales}</td>
                                                <td className="num">{m.cogs}</td>
                                                <td className="num">{m.gross}</td>
                                                <td className="num">{m.running}</td>
                                                <td className="num">{m.salaries}</td>
                                                <td className={`num strong${m.negative ? " tone-bad" : ""}`}>{m.net}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        ) : (
                            <p className="muted small">{t("No full month since the first sale yet.")}</p>
                        )}
                    </Card>

                    <p className="faint tiny">{t("Worked out by CountWell One from this branch's records each time this page opens. Nothing on this page is written or calculated by an AI.")}</p>
                </div>
            )}
        </div>
    );
}
