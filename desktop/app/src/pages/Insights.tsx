// AI suggests: off, terms to agree, or this branch's suggestions, figures and "View full analysis".
import { useEffect, useState } from "react";
import { type InsightsPage, type Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { day } from "../format";
import Icon from "../components/Icon";
import { API_BASE, openExternal } from "../host";
import FullAnalysis from "./insights/FullAnalysis";
import { act, Card, PageHead, Stale } from "../components/ui";

const LEVELS: Record<string, { tag: string; icon: string; tone: string }> = {
    urgent: { tag: "Do first", icon: "warn", tone: "bad" },
    goal: { tag: "More profit", icon: "chart", tone: "good" },
    tip: { tag: "Worth a look", icon: "sparkle", tone: "warn" },
    info: { tag: "Good to know", icon: "note", tone: "muted" },
};

/** The cards' words come as HTML with only <b> inside: show those, and everything else as plain text. */
function bold(html: string) {
    const safe = html.replace(/&(?![a-z#0-9]+;)/gi, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return { __html: safe.replace(/&lt;(\/?)b&gt;/g, "<$1b>") };
}

export default function Insights({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void; go?: (page: string) => void }) {
    const { t } = useLang();
    const { data, stale, error, loading, reload } = useCached<InsightsPage>(`${me.user.id}@${me.business.username}`, "/insights");
    const [agree, setAgree] = useState(false);
    const [busy, setBusy] = useState(false);
    const [full, setFull] = useState(false);
    const [leads, setLeads] = useState<Record<string, string>>({});
    const p = data?.page;
    useEffect(() => onCrumb(p ? t(p.cards.length === 1 ? "{n} suggestion" : "{n} suggestions", { n: p.cards.length }) : ""), [p, onCrumb, t]);
    useEffect(() => {
        if (p) setLeads(Object.fromEntries(p.restock.map((r) => [r.sku, r.lead === null ? "" : String(r.lead)])));
    }, [p]);

    const refresh = async () => {
        setBusy(true);
        const res = await act("ai/refresh");
        setBusy(false);
        if (res.ok) reload();
    };
    const saveLeads = async () => {
        setBusy(true);
        const res = await act("ai/delivery", Object.fromEntries(Object.entries(leads).map(([sku, v]) => [`lead_${sku}`, v])));
        setBusy(false);
        if (res.ok) reload();
    };
    const terms = <span className="faint small">{t("AI suggests terms: on countwellone.com")}</span>;

    if (error && !data) return <div className="page"><PageHead title={t("AI suggests")} /><div className="alert alert-bad">{error}</div></div>;
    if (!data) return <div className="page"><PageHead title={t("AI suggests")} sub={<Stale stale={stale} loading={loading} />} /></div>;

    if (full) return <FullAnalysis branch={data.branch} onClose={() => setFull(false)} />;

    if (data.state === "off") {
        return (
            <div className="page">
                <PageHead title={t("AI suggests")} sub={t("What to change to make more profit, from your own numbers")} />
                <Card>
                    <div className="empty-state">
                        <Icon name="sparkle" size={30} />
                        <b>{t("AI suggests is off")}</b>
                        <span className="muted" style={{ maxWidth: 560 }}>
                            {t("It shows what to change to make more profit: prices to test, stock that ties up cash, what to reorder and when, costs that grow faster than sales. Every number comes from your own sales, stock and expenses.")}
                        </span>
                        <span className="small">
                            {data.fee ? `${data.fee.toLocaleString()} ${data.fee_currency} ${t("a month")}` : t("Ask us for the price")} · {t("the first month is free")}. {t("Ask CountWell One to switch it on.")}
                        </span>
                        {terms}
                    </div>
                </Card>
            </div>
        );
    }

    if (data.state === "terms") {
        return (
            <div className="page">
                <PageHead title={t("AI suggests")} sub={t("Before the first suggestions")} />
                <Card className="ai-terms">
                    <ul>
                        <li>{t("CountWell One works out every number from this business's own sales, stock, expenses and salaries, on our servers.")}</li>
                        <li>{t("To word the suggestions, we may send those worked-out numbers to Google Gemini: never the names of the business, its people, customers, suppliers or products.")}</li>
                        <li>{t("These are suggestions, not financial, tax or legal advice. You decide what to do.")}</li>
                        <li>{t("Administrators see the suggestions of every branch they open; managers those of their own branch.")}</li>
                    </ul>
                    {data.admin ? (
                        <>
                            <label className="check-line">
                                <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
                                <span>{t("I have read and agree to the AI suggests terms, for the business and its branches.")}</span>
                            </label>
                            <button
                                type="button"
                                className="btn btn-pri"
                                disabled={!agree || busy}
                                onClick={async () => {
                                    setBusy(true);
                                    const res = await act("ai/agree", { agree: "1" });
                                    setBusy(false);
                                    if (res.ok) reload();
                                }}
                            >
                                {t("Show the suggestions")}
                            </button>
                        </>
                    ) : (
                        <p className="strong">{t("An administrator of the business needs to agree to its terms first.")}</p>
                    )}
                    {terms}
                </Card>
            </div>
        );
    }

    return (
        <div className="page">
            <PageHead
                title={t("AI suggests")}
                sub={
                    <>
                        {p?.level === "starting" ? t("Early days of {branch}", { branch: data.branch }) : t("Based on {n} days of {branch}", { n: p?.window_days ?? 0, branch: data.branch })}
                        <Stale stale={stale} loading={loading} />
                    </>
                }
            >
                <button type="button" className="btn btn-pri" onClick={() => setFull(true)}>
                    {t("View full analysis")}
                </button>
                <button type="button" className={`btn${busy ? " spinning" : ""}`} onClick={refresh} disabled={busy}>
                    <Icon name="refresh" size={16} />
                    {t("Refresh")}
                </button>
            </PageHead>
            {data.days_left !== null && data.days_left <= 3 && data.until && <p className="tone-warn small">{t("Switches off on {date} unless renewed.", { date: day(data.until) })}</p>}

            {!p || p.level === "none" ? (
                <Card>
                    <div className="empty-state">
                        <Icon name="box" size={30} />
                        <b>{t("Nothing to work out yet")}</b>
                        <span className="muted">{t("Record sales, stock and expenses: the first suggestions appear straight away, and they get sharper after 30 and 90 days.")}</span>
                    </div>
                </Card>
            ) : (
                <>
                    {p.summary && <div className="ai-summary" dangerouslySetInnerHTML={bold(p.summary)} />}
                    {p.tiles.length > 0 && (
                        <div className="kpis kpis-4">
                            {p.tiles.map((tile) => (
                                <div className="card kpi ai-tile" key={tile.label}>
                                    <div className="kpi-label">{t(tile.label)}</div>
                                    <div className="kpi-value">{tile.value}</div>
                                    {tile.span ? <div className="kpi-note">{tile.span === 1 ? t("the last day") : t("over the last {n} days", { n: tile.span })}</div> : null}
                                </div>
                            ))}
                        </div>
                    )}
                    <div className="ai-cards">
                        {p.cards.map((c) => {
                            const lv = LEVELS[c.level] ?? LEVELS.info;
                            return (
                                <article key={c.id} className={`ai-card ai-${c.level}`}>
                                    <span className={`ai-icon tone-${lv.tone}`}>
                                        <Icon name={lv.icon} size={18} />
                                    </span>
                                    <div className="ai-body">
                                        <p className={`ai-tag tone-${lv.tone}`}>{t(lv.tag)}</p>
                                        <h3 dangerouslySetInnerHTML={bold(c.title)} />
                                        <p className="ai-text" dangerouslySetInnerHTML={bold(c.text)} />
                                        {c.kind === "restock" && p.restock.length > 0 && (
                                            <div className="ai-leads">
                                                <p className="small strong">
                                                    {t("Supplier's delivery time, in days")} <span className="faint">({t("empty: 7 days")})</span>
                                                </p>
                                                <div className="ai-leads-grid">
                                                    {p.restock.map((r) => (
                                                        <label key={r.sku}>
                                                            <span className="ellipsis">{r.name}</span>
                                                            <input
                                                                className="input"
                                                                type="number"
                                                                min={0}
                                                                max={365}
                                                                step={1}
                                                                value={leads[r.sku] ?? ""}
                                                                onChange={(e) => setLeads((l) => ({ ...l, [r.sku]: e.target.value }))}
                                                                aria-label={t("Delivery days for {name}", { name: r.name })}
                                                            />
                                                        </label>
                                                    ))}
                                                </div>
                                                <button type="button" className="btn btn-sm" onClick={saveLeads} disabled={busy}>
                                                    {t("Save delivery times")}
                                                </button>
                                            </div>
                                        )}
                                    </div>
                                </article>
                            );
                        })}
                    </div>
                </>
            )}
            <p className="faint small ai-foot">
                {t("Every number on this page is worked out by CountWell One from this branch's sales, stock, expenses and salaries, with the same formulas as the Finance page, each time it opens. “View full analysis” shows every number.")}{" "}
                {p?.ai_words ? t("The wording was written by Google Gemini, from those numbers only.") : t("The wording is CountWell One's own.")} {t("Suggestions, not financial advice.")}{" "}
                <button type="button" className="link-plain underline" onClick={() => openExternal(`${API_BASE}/ai-terms`)}>
                    {t("AI suggests terms")}
                </button>
            </p>
        </div>
    );
}
