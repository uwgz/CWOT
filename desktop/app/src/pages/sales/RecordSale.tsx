// Create order (or Edit, administrators): walk-in (paid in full) or a saved partner (pays later, gets steps), the
// date, items and a note. The server applies the website's rules.
import { useMemo, useState } from "react";
import { call, fieldErrors, ApiError, type SaleDetail, type SalesPage } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import Icon from "../../components/Icon";
import { act, Confirm, Field, Modal, toast, todayIso } from "../../components/ui";

interface Line {
    key: number;
    product_id: number | null;
    search: string;
    quantity: string;
    unit_price: string;
}

let lineKey = 1;
const blank = (): Line => ({ key: lineKey++, product_id: null, search: "", quantity: "1", unit_price: "" });

interface Props {
    page: SalesPage;
    edit?: SaleDetail | null;
    onClose: () => void;
    onSaved: (made?: { ref: string; number: string }) => void;
}

export default function RecordSale({ page, edit, onClose, onSaved }: Props) {
    const { t } = useLang();
    const label = (p: { name: string; sku: string }) => `${p.name} · ${p.sku}`;
    const byLabel = useMemo(() => new Map(page.products.map((p) => [label(p), p])), [page.products]);
    const byId = useMemo(() => new Map(page.products.map((p) => [p.id, p])), [page.products]);
    const [partnerId, setPartnerId] = useState(edit?.partner_id ? String(edit.partner_id) : "");
    const [date, setDate] = useState(edit?.date ?? todayIso());
    const [lines, setLines] = useState<Line[]>(() =>
        edit?.lines.length
            ? edit.lines.map((l) => {
                  const p = byId.get(l.product_id);
                  return { key: lineKey++, product_id: l.product_id, search: p ? label(p) : l.name, quantity: String(l.quantity), unit_price: String(l.unit_price) };
              })
            : [blank()],
    );
    const [notes, setNotes] = useState(edit?.notes ?? "");
    const [errors, setErrors] = useState<Record<string, string>>({});
    const [busy, setBusy] = useState(false);
    const [asking, setAsking] = useState(false);
    const cur = page.currency;
    const held = edit?.held ?? {};
    const partner = page.partners.find((p) => String(p.id) === partnerId);

    const total = lines.reduce((sum, l) => sum + (Number(l.quantity) || 0) * (Number(l.unit_price) || 0), 0);
    const change = (key: number, patch: Partial<Line>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
    const pick = (line: Line, text: string) => {
        const p = byLabel.get(text);
        change(line.key, p ? { search: text, product_id: p.id, unit_price: String(p.price) } : { search: text, product_id: null });
    };
    const chosen = lines.filter((l) => l.product_id);

    const save = async () => {
        setBusy(true);
        setErrors({});
        try {
            if (edit) {
                const res = await act(`sales/${encodeURIComponent(edit.ref)}/edit`, {
                    customer: partner ? partner.name : "Walk-in customer",
                    partner_id: partnerId,
                    sold_on: date,
                    notes,
                    item_product: chosen.map((l) => l.product_id as number),
                    item_qty: chosen.map((l) => l.quantity),
                    item_price: chosen.map((l) => l.unit_price),
                });
                if (res.ok) onSaved();
                else setErrors(res.errors.line_error ? { ...res.errors, lines: res.errors.line_error } : res.errors);
                return;
            }
            const res = await call<{ message: string; take_from: string[]; now_low: string[]; ref?: string; number?: string; emailed?: boolean }>("/sales", {
                method: "POST",
                body: {
                    partner_id: partnerId,
                    customer: partner ? partner.name : "Walk-in customer", // (for "Waiting to send" when working offline)
                    date,
                    notes,
                    lines: chosen.map((l) => ({ product_id: l.product_id, quantity: l.quantity, unit_price: l.unit_price })),
                },
            });
            toast(res.message);
            if (res.emailed && partner) toast(t("{name} was emailed: order received.", { name: partner.name }), "info");
            (res.take_from ?? []).forEach((m) => toast(m, "info"));
            (res.now_low ?? []).forEach((m) => toast(m, "info"));
            onSaved(res.ref && res.number ? { ref: res.ref, number: res.number } : undefined); // kept offline: no receipt yet
        } catch (e) {
            const f = fieldErrors(e);
            setErrors(Object.keys(f).length ? f : { lines: e instanceof ApiError ? e.message : t("Something went wrong. Please try again.") });
        } finally {
            setBusy(false);
        }
    };

    return (
        <>
            <Modal
                title={edit ? `${t("Edit order")} ${edit.number}` : t("Create order")}
                sub={t("Who it is for, what, and a note")}
                icon={edit ? "edit" : "cart"}
                wide
                onClose={onClose}
                foot={
                    <>
                        <div className="modal-total">
                            {t("Total")}
                            <b>{amount(total, cur)}</b>
                        </div>
                        {edit && page.admin && (
                            <button type="button" className="btn btn-danger-ghost" onClick={() => setAsking(true)}>
                                <Icon name="trash" size={16} />
                                {t("Delete")}
                            </button>
                        )}
                        <button type="button" className="btn" onClick={onClose}>
                            {t("Cancel")}
                        </button>
                        <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
                            <Icon name="check" size={16} />
                            {busy ? t("Saving…") : edit ? t("Save changes") : t("Save order")}
                        </button>
                    </>
                }
            >
                <div className="form-grid">
                    <Field
                        label={t("Customer")}
                        error={errors.partner_id || errors.customer}
                        hint={partner ? t("Remember to receive and record payments") : t("Pays in full now.")}
                    >
                        <select className="input" value={partnerId} onChange={(e) => setPartnerId(e.target.value)}>
                            <option value="">{t("Walk-in customer")}</option>
                            {page.partners.map((p) => (
                                <option key={p.id} value={String(p.id)}>
                                    {p.name}
                                </option>
                            ))}
                        </select>
                    </Field>
                    <Field label={t("Date")} error={errors.sold_on}>
                        <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
                    </Field>
                </div>
                {partner && (partner.phone || partner.email || partner.address) && (
                    <p className="hint partner-line">
                        {[partner.phone, partner.email, partner.address].filter(Boolean).join(" · ")}
                    </p>
                )}

                <div className="lines">
                    <div className="lines-head">
                        <span>{t("Item")}</span>
                        <span>{t("Quantity")}</span>
                        <span>{t("Price")}</span>
                        <span className="num">{t("Amount")}</span>
                        <span />
                    </div>
                    {lines.map((l) => {
                        const p = l.product_id ? byId.get(l.product_id) : undefined;
                        const available = p ? p.quantity + (held[String(p.id)] ?? 0) : 0;
                        return (
                            <div className="line" key={l.key}>
                                <div>
                                    <input className="input" list="cwProducts" value={l.search} placeholder={t("Type a name or SKU…")} onChange={(e) => pick(l, e.target.value)} />
                                    {p && (
                                        <small className={available < (Number(l.quantity) || 0) ? "tone-bad" : "muted"}>
                                            {amount(available)} {p.unit} {t("in stock")}
                                        </small>
                                    )}
                                </div>
                                <input className="input" type="number" min={1} step={1} value={l.quantity} onChange={(e) => change(l.key, { quantity: e.target.value })} aria-label={t("Quantity")} />
                                <input className="input" type="number" min={0} step="any" value={l.unit_price} onChange={(e) => change(l.key, { unit_price: e.target.value })} aria-label={t("Unit price")} />
                                <b className="num">{amount((Number(l.quantity) || 0) * (Number(l.unit_price) || 0))}</b>
                                <button type="button" className="icon-btn" onClick={() => setLines((ls) => (ls.length > 1 ? ls.filter((x) => x.key !== l.key) : [blank()]))} aria-label={t("Remove")}>
                                    <Icon name="trash" size={16} />
                                </button>
                            </div>
                        );
                    })}
                    <datalist id="cwProducts">
                        {page.products.map((p) => (
                            <option key={p.id} value={label(p)} />
                        ))}
                    </datalist>
                    <button type="button" className="btn btn-sm" onClick={() => setLines((ls) => [...ls, blank()])}>
                        <Icon name="plus" size={14} />
                        {t("Add an item")}
                    </button>
                    {errors.lines && <div className="field-err">{errors.lines}</div>}
                </div>

                <Field label={t("Notes")} error={errors.notes} hint={t("e.g. MoMo, call before coming")}>
                    <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={255} />
                </Field>
            </Modal>
            {asking && edit && (
                <Confirm
                    title={t("Delete {no}?", { no: edit.number })}
                    text={t("Its items go back to stock and the income is removed from Finance. This can't be undone.")}
                    action={t("Delete order")}
                    onClose={() => setAsking(false)}
                    onYes={async () => {
                        const res = await act(`sales/${encodeURIComponent(edit.ref)}/delete`);
                        if (res.ok) {
                            setAsking(false);
                            onSaved();
                        }
                    }}
                />
            )}
        </>
    );
}
