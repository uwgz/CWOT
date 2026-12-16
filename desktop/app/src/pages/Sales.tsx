// Orders: this month's figures, every order with its step, what customers owe, best customers and products.
// Right-click (or ⋮): Print receipt, Change status ›, Pay…, Proof, History, Change customer, Return…, Chat, Copy ›,
// Edit and Delete (administrators). Create order: walk-in or a saved partner.
import { useEffect, useState } from "react";
import { call, type Me, type SaleDetail, type SaleRow, type SalesPage } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, avatarColor, day, shortAmount } from "../format";
import Icon from "../components/Icon";
import Kpi from "../components/dashboard/Kpi";
import History from "../components/History";
import Proof from "../components/Proof";
import { act, Avatar, BarList, Card, Chip, Confirm, Modal, PageHead, SearchBox, SeenEye, Stale, toast } from "../components/ui";
import { takeFind } from "../shell/nav";
import RecordSale from "./sales/RecordSale";
import ReceivePayment from "./sales/ReceivePayment";
import Receipt from "./sales/Receipt";
import { ReturnSale } from "./sales/Returns";

interface Props {
    me: Me;
    onCrumb: (text: string) => void;
    refreshMe: () => void;
    go: (page: string) => void;
}

export default function Sales({ me, onCrumb, refreshMe, go }: Props) {
    const { t } = useLang();
    const [found] = useState(() => takeFind("sales")); // a chat message about an order: it is searched and lit up
    const [q, setQ] = useState(found);
    const [price, setPrice] = useState("");
    const [step, setStep] = useState("");
    const path = `/sales?${new URLSearchParams({ q, price, step })}`;
    const { data, stale, error, loading, reload } = useCached<SalesPage>(`${me.user.id}@${me.business.username}`, path);
    const [creating, setCreating] = useState(false);
    const [paying, setPaying] = useState<{ ref: string; number: string; customer: string; pending: number } | null>(null);
    const [open, setOpen] = useState<SaleRow | null>(null);
    const [editing, setEditing] = useState<SaleDetail | null>(null);
    const [deleting, setDeleting] = useState<SaleRow | null>(null);
    const [receipt, setReceipt] = useState<{ ref: string; number: string; copy?: boolean } | null>(null);
    const [returning, setReturning] = useState<SaleRow | null>(null);
    const [proof, setProof] = useState<SaleRow | null>(null);
    const [history, setHistory] = useState<SaleRow | null>(null);
    const [customer, setCustomer] = useState<SaleRow | null>(null);
    const startEdit = async (ref: string) => {
        try {
            setEditing(await call<SaleDetail>(`/sales/${encodeURIComponent(ref)}`));
        } catch (e) {
            toast((e as Error).message, "bad");
        }
    };
    const setStatus = async (s: SaleRow, status: string) => {
        const res = await act(`sales/${encodeURIComponent(s.ref)}/status`, { status });
        if (res.ok) reload();
    };

    const orders = data?.kpis.month_orders ?? 0;
    useEffect(() => onCrumb(data ? t(orders === 1 ? "{n} order this month" : "{n} orders this month", { n: orders }) : ""), [data, orders, onCrumb, t]);

    const cur = data?.currency ?? me.business.currency;
    const k = data?.kpis;
    const change = k?.change;
    const canPartners = me.pages.some((p) => p.key === "partners");
    const filtered = Boolean(q || price || step);

    return (
        <div className="page">
            <PageHead
                title={t("Orders")}
                sub={
                    data && (
                        <>
                            {t(orders === 1 ? "{n} order in {month}" : "{n} orders in {month}", { n: orders, month: data.month_label })} · {amount(k?.month_total, cur)}
                            <Stale stale={stale} loading={loading} />
                        </>
                    )
                }
            >
                <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
                    <Icon name="refresh" size={17} />
                </button>
                {data?.admin && canPartners && (
                    <button type="button" className="btn btn-big" onClick={() => go("partners")}>
                        <Icon name="handshake" size={17} />
                        {t("Partners")}
                    </button>
                )}
                <button
                    type="button"
                    className="btn btn-pri btn-big"
                    onClick={() => setCreating(true)}
                    disabled={!data || !data.products.length}
                    data-tip={data && !data.products.length ? t("Add products in Stock first") : undefined}
                >
                    <Icon name="plus" size={17} />
                    {t("Create order")}
                </button>
            </PageHead>

            {error && !data && <div className="alert alert-bad">{error}</div>}

            {data && k && (
                <>
                    <div className="kpis kpis-4">
                        <Kpi
                            icon="chart"
                            label={t("Orders this month")}
                            value={shortAmount(k.month_total)}
                            unit={cur}
                            note={change === null || change === undefined ? t("Nothing to compare yet") : `${change >= 0 ? "▲" : "▼"} ${Math.abs(change).toFixed(1)}% ${t("vs")} ${k.compare_label ?? t("last month")}`}
                            tone={change === null || change === undefined ? "flat" : change >= 0 ? "good" : "bad"}
                            tip={`${t("This month")}: ${amount(k.month_total, cur)}${k.compare_label && k.last_total !== undefined ? ` · ${t("same days last month")} (${k.compare_label}): ${amount(k.last_total, cur)}` : ""}`}
                        />
                        <Kpi icon="cart" label={t("Number of orders")} value={String(k.month_orders)} note={t("This month")} />
                        <Kpi icon="cash" label={t("Average order")} value={shortAmount(k.average)} unit={cur} note={t("This month")} tip={amount(k.average, cur)} />
                        <Kpi
                            icon="check"
                            label={t("Today")}
                            value={shortAmount(k.today_total)}
                            unit={cur}
                            note={t(k.today_orders === 1 ? "{n} order" : "{n} orders", { n: k.today_orders })}
                            tone={k.today_orders ? "good" : "flat"}
                            tip={amount(k.today_total, cur)}
                        />
                    </div>

                    <div className="grid">
                        <Card className="span-8" title={t("Orders")} extra={<SearchBox value={q} onSearch={setQ} placeholder={t("Search order #, customer, address, notes…")} />}>
                            <div className="chips" role="group" aria-label={t("Status")}>
                                <Chip on={!step && !price} onClick={() => { setStep(""); setPrice(""); }}>
                                    {t("All orders")}
                                </Chip>
                                <Chip on={step === "open"} tone="brand" onClick={() => setStep(step === "open" ? "" : "open")}>
                                    {t("To deliver")}
                                    {data.step_counts.open > 0 && ` · ${data.step_counts.open}`}
                                </Chip>
                                <Chip on={step === "delivered"} tone="good" onClick={() => setStep(step === "delivered" ? "" : "delivered")}>
                                    {t("Delivered")}
                                </Chip>
                                <Chip on={step === "unpaid"} tone="warn" onClick={() => setStep(step === "unpaid" ? "" : "unpaid")}>
                                    {t("Not paid")}
                                    {data.step_counts.unpaid > 0 && ` · ${data.step_counts.unpaid}`}
                                </Chip>
                                {data.admin && (
                                    <>
                                        {/* administrators only: orders below or above the selling prices in Stock */}
                                        <span className="chips-sep" />
                                        <Chip on={price === "under"} tone="bad" onClick={() => setPrice(price === "under" ? "" : "under")}>
                                            <i className="chip-dot" />
                                            {t("Underpriced")}
                                        </Chip>
                                        <Chip on={price === "over"} tone="info" onClick={() => setPrice(price === "over" ? "" : "over")}>
                                            <i className="chip-dot" />
                                            {t("Overpriced")}
                                        </Chip>
                                    </>
                                )}
                            </div>
                            {data.sales.length ? (
                                <>
                                    <div className="table-wrap">
                                        <table className="table">
                                            <thead>
                                                <tr>
                                                    <th>{t("Date")}</th>
                                                    <th>{t("Order #")}</th>
                                                    <th>{t("Customer")}</th>
                                                    <th className="col-items">{t("Items")}</th>
                                                    <th>{t("Status")}</th>
                                                    <th className="num">
                                                        {t("Amount")} ({cur})
                                                    </th>
                                                    <th />
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {data.sales.map((s) => (
                                                    <OrderLine
                                                        key={s.ref}
                                                        s={s}
                                                        found={Boolean(found) && s.number === found}
                                                        page={data}
                                                        onOpen={() => setOpen(s)}
                                                        onReceipt={() => setReceipt({ ref: s.ref, number: `${s.number} · ${s.customer}` })}
                                                        onStatus={(status) => setStatus(s, status)}
                                                        onPay={() => setPaying({ ref: s.ref, number: s.number, customer: s.customer, pending: s.pending })}
                                                        onProof={() => setProof(s)}
                                                        onHistory={() => setHistory(s)}
                                                        onCustomer={() => setCustomer(s)}
                                                        onReturn={() => setReturning(s)}
                                                        onEdit={() => startEdit(s.ref)}
                                                        onDelete={() => setDeleting(s)}
                                                        onSeen={refreshMe}
                                                    />
                                                ))}
                                            </tbody>
                                        </table>
                                    </div>
                                    <p className="hint" style={{ marginTop: 10 }}>
                                        {t("Right-click an order, or press ⋮, to change its status, record a payment, print its receipt and more.")}
                                    </p>
                                    {data.sales.length === 100 && <p className="hint">{t("Showing the latest 100.")}</p>}
                                </>
                            ) : (
                                <div className="empty-state">
                                    <Icon name="cart" size={30} />
                                    <b>{filtered ? t("No matches") : t("No orders yet")}</b>
                                    <span className="muted">{q ? t("Try another name.") : filtered ? "" : t("Create your first order — items are taken out of stock automatically.")}</span>
                                </div>
                            )}
                        </Card>

                        <Card className="span-4" title={data.pending.length ? t("Waiting for payment") : t("Top customers")}
                            extra={data.pending.length ? <b className="tone-warn">{amount(data.pending.reduce((a, p) => a + p.pending, 0), cur)}</b> : <span className="muted small">{t("This year")}</span>}>
                            {data.pending.length > 0 && (
                                <>
                                    {data.pending.slice(0, 8).map((p) => (
                                        <div className="list-item" key={p.ref}>
                                            <Avatar name={p.customer} size={30} />
                                            <div className="list-meta">
                                                <div>{p.customer}</div>
                                                <div>
                                                    {p.number} · {day(p.date)}
                                                </div>
                                            </div>
                                            <b className="tone-warn">{amount(p.pending)}</b>
                                            <button type="button" className="icon-btn" onClick={() => setPaying(p)} data-tip={t("Receive")} aria-label={t("Receive payment for {no}", { no: p.number })}>
                                                <Icon name="cash" size={18} />
                                            </button>
                                        </div>
                                    ))}
                                    {data.pending.length > 8 && <p className="hint">{t("And {n} more in the list.", { n: data.pending.length - 8 })}</p>}
                                    <div className="card-sub-head">
                                        <h2>{t("Top customers")}</h2>
                                        <span className="muted small">{t("This year")}</span>
                                    </div>
                                </>
                            )}
                            {data.top_customers.length ? (
                                <BarList rows={data.top_customers} color={(i) => avatarColor(data.top_customers[i].name)} currency={cur} />
                            ) : (
                                <p className="hint">{t("No orders this year yet.")}</p>
                            )}
                            <div className="card-sub-head">
                                <h2>{t("Top products")}</h2>
                                <span className="muted small">{t("This month")}</span>
                            </div>
                            {data.top_products.length ? (
                                <BarList rows={data.top_products} color={(i) => avatarColor(data.top_products[i].name)} currency={cur} />
                            ) : (
                                <p className="hint">{t("No orders this month yet.")}</p>
                            )}
                        </Card>
                    </div>
                </>
            )}

            {creating && data && (
                <RecordSale
                    page={data}
                    onClose={() => setCreating(false)}
                    onSaved={(made) => {
                        setCreating(false);
                        reload();
                        if (made) setReceipt(made); // "Print receipt" right after the order
                    }}
                />
            )}
            {paying && (
                <ReceivePayment
                    sale={paying}
                    currency={cur}
                    onClose={() => setPaying(null)}
                    onSaved={() => {
                        setPaying(null);
                        setOpen(null);
                        reload();
                    }}
                />
            )}
            {open && data && (
                <SaleView
                    row={open}
                    page={data}
                    onClose={() => setOpen(null)}
                    onPay={(p) => setPaying(p)}
                    onReceipt={() => setReceipt({ ref: open.ref, number: `${open.number} · ${open.customer}`, copy: open.can_print === false })}
                    onEdit={(d) => {
                        setOpen(null);
                        setEditing(d);
                    }}
                    onChanged={reload}
                />
            )}
            {editing && data && (
                <RecordSale
                    page={data}
                    edit={editing}
                    onClose={() => setEditing(null)}
                    onSaved={() => {
                        setEditing(null);
                        reload();
                        refreshMe();
                    }}
                />
            )}
            {receipt && <Receipt sale={receipt} copy={receipt.copy} onClose={() => setReceipt(null)} />}
            {returning && (
                <ReturnSale
                    sale={returning}
                    currency={cur}
                    onClose={() => setReturning(null)}
                    onSaved={() => {
                        setReturning(null);
                        reload();
                    }}
                />
            )}
            {proof && (
                <Proof
                    kind="order"
                    id={proof.id}
                    title={proof.number}
                    onReceipt={() => setReceipt({ ref: proof.ref, number: `${proof.number} · ${proof.customer}`, copy: true })}
                    onClose={() => setProof(null)}
                />
            )}
            {history && <History kind="order" id={history.ref} title={history.number} onClose={() => setHistory(null)} />}
            {customer && data && (
                <ChangeCustomer
                    sale={customer}
                    page={data}
                    onClose={() => setCustomer(null)}
                    onSaved={() => {
                        setCustomer(null);
                        reload();
                    }}
                />
            )}
            {deleting && (
                <Confirm
                    title={t("Delete {no}?", { no: deleting.number })}
                    text={t("Its items go back to stock and the income is removed from Finance. This can't be undone.")}
                    action={t("Delete order")}
                    onClose={() => setDeleting(null)}
                    onYes={async () => {
                        const res = await act(`sales/${encodeURIComponent(deleting.ref)}/delete`);
                        if (res.ok) {
                            setDeleting(null);
                            reload();
                            refreshMe();
                        }
                    }}
                />
            )}
        </div>
    );
}

/** One order on the list. Its actions are buttons in the last cell, which the right-click menu is made from. */
function OrderLine({ s, found, page, onOpen, onReceipt, onStatus, onPay, onProof, onHistory, onCustomer, onReturn, onEdit, onDelete, onSeen }: {
    s: SaleRow;
    found?: boolean;
    page: SalesPage;
    onOpen: () => void;
    onReceipt: () => void;
    onStatus: (status: string) => void;
    onPay: () => void;
    onProof: () => void;
    onHistory: () => void;
    onCustomer: () => void;
    onReturn: () => void;
    onEdit: () => void;
    onDelete: () => void;
    onSeen: () => void;
}) {
    const { t } = useLang();
    const cur = page.currency;
    const tip = [
        s.number,
        s.items,
        s.by ? `${t("by")} ${s.by}` : "",
        s.deliver_to ? `${t("Deliver to")} ${s.deliver_to}` : "",
        s.notes,
        s.picked ? `${t("taken from")} ${s.picked}` : "",
    ].filter(Boolean).join(" · ");
    const stepsTip = (s.steps ?? [])
        .map((st) => `${t(st.label)}: ${st.at ? `${day(st.at.slice(0, 10))} ${st.at.slice(11, 16)}` : ""}${st.by ? ` · ${st.by}` : ""}${st.emailed ? " · ✉" : ""}`)
        .join("\n");
    const how = s.price;
    return (
        <tr onDoubleClick={onOpen} data-tip={tip} className={found ? "row-found" : undefined}>
            <td className="nowrap">{day(s.date)}</td>
            <td className="nowrap muted">{s.number}</td>
            <td>
                <span className="who">
                    <Avatar name={s.customer} size={32} />
                    <span className="who-name">
                        {s.customer}
                        {s.partner && <small className="faint">{s.partner.phone || s.partner.email || t("Partner")}</small>}
                    </span>
                </span>
            </td>
            <td className="ellipsis col-items" style={{ maxWidth: 170 }}>
                {s.items}
            </td>
            <td>
                {s.status ? (
                    <span className={`step-pill step-${s.step}`} data-tip={stepsTip || undefined}>
                        {t(s.step_label ?? "")}
                    </span>
                ) : (
                    <span className="faint small" data-tip={t("Handed over at the counter")}>
                        {t("Handed over")}
                    </span>
                )}
            </td>
            <td
                className={`num${how === "under" ? " cell-bad" : how === "over" ? " cell-info" : ""}`}
                data-tip={
                    how === "under"
                        ? t("{n} below the selling prices", { n: `${amount(-s.price_diff)} ${cur}` })
                        : how === "over"
                          ? t("{n} above the selling prices", { n: `${amount(s.price_diff)} ${cur}` })
                          : undefined
                }
            >
                <b>{amount(s.total)}</b>
                {s.pay_state === "unpaid" ? (
                    <span className="cell-note tone-warn">{t("Not paid")}</span>
                ) : s.pending > 0 ? (
                    <span className="cell-note tone-warn" data-tip={`${t("Paid")} ${amount(s.paid ?? s.total - s.pending)} · ${t("waiting for")} ${amount(s.pending)}`}>
                        {amount(s.pending)} {t("to pay")}
                    </span>
                ) : null}
                {s.returned && (
                    <span className="cell-note tone-bad" data-tip={`${s.returned.numbers.join(", ")} · ${t("money back")} ${amount(s.returned.refund, cur)}`}>
                        {t("{n} returned", { n: amount(s.returned.quantity) })}
                    </span>
                )}
            </td>
            <td className="row-actions" data-chat-find={s.number} data-chat-q="1" data-chat-about={`${t("Order")} ${s.number} — ${s.customer} — ${amount(s.total)} ${cur}`}>
                {page.admin && <SeenEye kind="sale" id={s.id} seen={s.seen} canTick onChange={onSeen} />}
                <button type="button" onClick={onOpen} aria-label={t("Open")}>
                    <Icon name="file" size={17} />
                </button>
                <button
                    type="button"
                    onClick={onReceipt}
                    aria-label={t("Print receipt")}
                    disabled={s.can_print === false}
                    data-tip={s.can_print === false ? t("Receipts print during the first 24 hours. See it in Proof.") : undefined}
                >
                    <Icon name="print" size={17} />
                </button>
                <div data-submenu={t("Change status")}>
                    <Icon name="truck" size={17} />
                    {page.statuses.map((st) => (
                        <button key={st.key} type="button" onClick={() => onStatus(st.key)} aria-label={t(st.label)} aria-current={s.status === st.key ? "true" : undefined}>
                            {t(st.label)}
                        </button>
                    ))}
                </div>
                {s.pending > 0 && (
                    <button type="button" onClick={onPay} aria-label={t("Pay…")}>
                        <Icon name="cash" size={17} />
                    </button>
                )}
                <button type="button" onClick={onProof} aria-label={t("Proof")}>
                    <Icon name="proof" size={17} />
                </button>
                <button type="button" onClick={onHistory} aria-label={t("History")}>
                    <Icon name="history" size={17} />
                </button>
                <button type="button" onClick={onCustomer} aria-label={t("Change customer")}>
                    <Icon name="user" size={17} />
                </button>
                {s.can_return && (
                    <button type="button" onClick={onReturn} aria-label={t("Return…")}>
                        <Icon name="return" size={17} />
                    </button>
                )}
                {page.admin && (
                    <>
                        <button type="button" onClick={onEdit} aria-label={t("Edit")}>
                            <Icon name="edit" size={17} />
                        </button>
                        <button type="button" className="danger" onClick={onDelete} aria-label={t("Delete")}>
                            <Icon name="trash" size={17} />
                        </button>
                    </>
                )}
            </td>
        </tr>
    );
}

/** Change customer: Walk-in customer or a saved partner (then emails about the order go to them). */
function ChangeCustomer({ sale, page, onClose, onSaved }: { sale: SaleRow; page: SalesPage; onClose: () => void; onSaved: () => void }) {
    const { t } = useLang();
    const [pid, setPid] = useState(sale.partner_id ? String(sale.partner_id) : "");
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        const res = await act(`sales/${encodeURIComponent(sale.ref)}/customer`, { partner_id: pid });
        setBusy(false);
        if (res.ok) onSaved();
    };
    return (
        <Modal
            title={`${t("Change customer")} · ${sale.number}`}
            sub={t("Walk-in customer, or a saved partner")}
            icon="user"
            onClose={onClose}
            foot={
                <>
                    <button type="button" className="btn" onClick={onClose}>
                        {t("Cancel")}
                    </button>
                    <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
                        <Icon name="check" size={16} />
                        {busy ? t("Saving…") : t("Save")}
                    </button>
                </>
            }
        >
            <label className="field">
                <span className="field-label">{t("Customer")}</span>
                <select className="input" value={pid} onChange={(e) => setPid(e.target.value)} autoFocus>
                    <option value="">{t("Walk-in customer")}</option>
                    {page.partners.map((p) => (
                        <option key={p.id} value={String(p.id)}>
                            {p.name}
                        </option>
                    ))}
                </select>
                <span className="field-hint">
                    {t("A saved partner with an email gets an email each time the order moves on. Someone new? Add them on the Partners page first.")}
                </span>
            </label>
        </Modal>
    );
}

/** One order: its items, payments received (administrators can remove one) and what is still to pay. */
function SaleView({ row, page, onClose, onPay, onEdit, onChanged, onReceipt }: {
    row: SaleRow;
    page: SalesPage;
    onClose: () => void;
    onReceipt: () => void;
    onPay: (p: { ref: string; number: string; customer: string; pending: number }) => void;
    onEdit: (d: SaleDetail) => void;
    onChanged: () => void;
}) {
    const { t } = useLang();
    const cur = page.currency;
    const [detail, setDetail] = useState<SaleDetail | null>(null);
    const [failed, setFailed] = useState("");
    const [removing, setRemoving] = useState<SaleDetail["payments"][number] | null>(null);
    const load = () =>
        call<SaleDetail>(`/sales/${encodeURIComponent(row.ref)}`)
            .then(setDetail)
            .catch((e) => setFailed((e as Error).message));
    useEffect(() => {
        load();
    }, [row.ref]); // eslint-disable-line react-hooks/exhaustive-deps
    const pending = detail ? detail.pending : row.pending;

    return (
        <>
            <Modal
                title={`${t("Order")} ${row.number}`}
                sub={`${row.customer} · ${day(row.date)}`}
                icon="cart"
                onClose={onClose}
                foot={
                    <>
                        {page.admin && detail && (
                            <button type="button" className="btn" onClick={() => onEdit(detail)}>
                                <Icon name="edit" size={15} />
                                {t("Edit")}
                            </button>
                        )}
                        {pending > 0 && (
                            <button type="button" className="btn btn-pri" onClick={() => onPay({ ref: row.ref, number: row.number, customer: row.customer, pending })}>
                                <Icon name="cash" size={16} />
                                {t("Receive payment")}
                            </button>
                        )}
                        <button type="button" className="btn" onClick={onReceipt}>
                            <Icon name="print" size={15} />
                            {t("Receipt")}
                        </button>
                        <button type="button" className="btn" onClick={onClose}>
                            {t("Close")}
                        </button>
                    </>
                }
            >
                {detail ? (
                    <div className="table-wrap">
                        <table className="table table-tight">
                            <thead>
                                <tr>
                                    <th>{t("Item")}</th>
                                    <th className="num">{t("Quantity")}</th>
                                    <th className="num">{t("Price")}</th>
                                    <th className="num">{t("Amount")}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {detail.lines.map((l, i) => (
                                    <tr key={i}>
                                        <td>{l.name}</td>
                                        <td className="num">{amount(l.quantity)}</td>
                                        <td className="num">{amount(l.unit_price)}</td>
                                        <td className="num strong">{amount(l.quantity * l.unit_price)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                ) : (
                    failed && <div className="alert alert-bad">{failed}</div>
                )}
                <dl className="details">
                    <dt>{t("Status")}</dt>
                    <dd>{row.status ? t(row.step_label ?? "") : t("Handed over")}</dd>
                    {row.deliver_to && (
                        <>
                            <dt>{t("Deliver to")}</dt>
                            <dd>{row.deliver_to}</dd>
                        </>
                    )}
                    {row.picked && (
                        <>
                            <dt>{t("Taken from")}</dt>
                            <dd>{row.picked}</dd>
                        </>
                    )}
                    <dt>{t("Notes")}</dt>
                    <dd>{row.notes || "—"}</dd>
                    <dt>{t("Total")}</dt>
                    <dd className="strong">{amount(row.total, cur)}</dd>
                    {pending > 0 && (
                        <>
                            <dt>{t("Still to pay")}</dt>
                            <dd className="tone-warn strong">{amount(pending, cur)}</dd>
                        </>
                    )}
                    {row.price && (
                        <>
                            <dt>{t("Price check")}</dt>
                            <dd className={row.price === "under" ? "tone-bad" : "tone-info"}>
                                {row.price === "under" ? t("Sold below the selling price") : t("Sold above the selling price")} ({amount(row.price_diff, cur)})
                            </dd>
                        </>
                    )}
                    {row.by && (
                        <>
                            <dt>{t("Recorded by")}</dt>
                            <dd>{row.by}</dd>
                        </>
                    )}
                </dl>
                {detail && detail.payments.length > 0 && (
                    <>
                        <h4 className="sub-head">{t("Payments received later")}</h4>
                        {detail.payments.map((p) => (
                            <div className="list-item" key={p.id}>
                                <span className="list-icon tone-good">
                                    <Icon name="cash" size={17} />
                                </span>
                                <div className="list-meta">
                                    <div>{amount(p.amount, cur)}</div>
                                    <div>
                                        {day(p.date)}
                                        {p.note ? ` · ${p.note}` : ""}
                                    </div>
                                </div>
                                {page.admin && (
                                    <button type="button" className="icon-btn danger" onClick={() => setRemoving(p)} data-tip={t("Remove payment")} aria-label={t("Remove payment")}>
                                        <Icon name="trash" size={16} />
                                    </button>
                                )}
                            </div>
                        ))}
                    </>
                )}
            </Modal>
            {removing && detail && (
                <Confirm
                    title={t("Remove this payment?")}
                    text={t("{amount} becomes pending again on {no}.", { amount: amount(removing.amount, cur), no: detail.number })}
                    action={t("Remove payment")}
                    onClose={() => setRemoving(null)}
                    onYes={async () => {
                        const res = await act(`sales/${encodeURIComponent(detail.ref)}/payments/${removing.id}/delete`);
                        if (res.ok) {
                            setRemoving(null);
                            load();
                            onChanged();
                        }
                    }}
                />
            )}
        </>
    );
}
