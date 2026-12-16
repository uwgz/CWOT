// Payment details, above the documents as on the website: where money can be sent. "+ Cash transfer" saves one
// with the password, then a code from the email (documents/payments.py).
import { useState } from "react";
import { useLang } from "../../i18n";
import { day } from "../../format";
import Icon from "../../components/Icon";
import { act, Card, Confirm, Field, Modal } from "../../components/ui";

export interface PaymentDetail {
    id: number;
    whose: string;
    kind: string;
    shown: string;
    whole: string | null;
    holder: string;
    added: string | null;
    by: string;
    can_remove: boolean;
    business: boolean;
}

export interface Payments {
    details: PaymentDetail[];
    owners: { key: string; name: string }[];
    kinds: string[];
}

function numberWords(kind: string): [string, string] {
    const k = kind.toLowerCase();
    if (k === "bank") return ["Account number", "The bank account number."];
    if (k === "momo" || k.includes("mobile") || k.includes("airtel")) return ["Phone number", "The phone number the money goes to."];
    return ["Number, email or username", "The account number, the phone number, or the email or username."];
}

export default function PaymentDetails({ pay, onChanged }: { pay: Payments; onChanged: () => void }) {
    const { t } = useLang();
    const [adding, setAdding] = useState(false);
    const [open, setOpen] = useState<number | null>(null);
    const [removing, setRemoving] = useState<PaymentDetail | null>(null);
    const [form, setForm] = useState({ owner: pay.owners[0]?.key ?? "", kind: "", number: "", holder: "", password: "" });
    const [code, setCode] = useState("");
    const [codeOpen, setCodeOpen] = useState(false);                 // step 2: the code from the email
    const [busy, setBusy] = useState(false);
    const [numberLabel, numberHint] = numberWords(form.kind);

    const send = async () => {
        setBusy(true);
        const res = await act("documents/payment-details", form);
        setBusy(false);
        if (res.ok) {
            setAdding(false);
            setForm((f) => ({ ...f, number: "", holder: "", password: "" }));
            setCodeOpen(true);
        }
    };
    const confirm = async () => {
        setBusy(true);
        const res = await act("documents/payment-details/code", { code });
        setBusy(false);
        if (res.ok) {
            setCode("");
            setCodeOpen(false);
            onChanged();
        }
    };

    return (
        <Card
            title={t("Payment details")}
            extra={
                <button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>
                    <Icon name="plus" size={14} />
                    {t("Cash transfer")}
                </button>
            }
        >
            {pay.details.length ? (
                <div className="table-wrap">
                    <table className="table">
                        <thead>
                            <tr>
                                <th>{t("Whose")}</th>
                                <th>{t("Type")}</th>
                                <th>{t("Number")}</th>
                                <th>{t("Name on the account")}</th>
                                <th>{t("Added")}</th>
                                <th />
                            </tr>
                        </thead>
                        <tbody>
                            {pay.details.map((d) => (
                                <tr key={d.id}>
                                    <td>
                                        <b>{d.whose}</b>
                                        {d.business && <span className="status status-brand pay-biz">{t("Business")}</span>}
                                    </td>
                                    <td>{d.kind}</td>
                                    <td className="mono small">
                                        {open === d.id && d.whole ? d.whole : d.shown}
                                        {d.whole && (
                                            <button type="button" className="icon-btn pay-eye" onClick={() => setOpen(open === d.id ? null : d.id)} aria-label={t("Show the whole number")}>
                                                <Icon name="eye" size={15} />
                                            </button>
                                        )}
                                    </td>
                                    <td>{d.holder || "—"}</td>
                                    <td className="muted small">
                                        {d.added ? day(d.added) : "—"}
                                        {d.by && <div>{d.by}</div>}
                                    </td>
                                    <td className="row-actions">
                                        {d.can_remove && (
                                            <button type="button" className="icon-btn danger" data-menu-label={t("Remove")} onClick={() => setRemoving(d)} aria-label={t("Remove")}>
                                                <Icon name="trash" size={16} />
                                            </button>
                                        )}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            ) : (
                <p className="hint">{t("No payment details yet. Add a bank account, a MoMo number … with + Cash transfer: salaries can then be paid to them.")}</p>
            )}

            {adding && (
                <Modal
                    title={t("Cash transfer")}
                    sub={t("Where money can be sent. Saved with your password and a code from your email.")}
                    icon="wallet"
                    color="#10b981"
                    onClose={() => setAdding(false)}
                    foot={
                        <>
                            <button type="button" className="btn" onClick={() => setAdding(false)}>
                                {t("Cancel")}
                            </button>
                            <button type="button" className="btn btn-pri" disabled={busy || !form.kind.trim() || form.number.trim().length < 3 || !form.password} onClick={send}>
                                {t("Continue")}
                            </button>
                        </>
                    }
                >
                    <div className="stack">
                        <Field label={t("Whose")}>
                            <select className="input" value={form.owner} disabled={pay.owners.length === 1} onChange={(e) => setForm({ ...form, owner: e.target.value })}>
                                {pay.owners.map((o) => (
                                    <option key={o.key} value={o.key}>
                                        {o.name}
                                    </option>
                                ))}
                            </select>
                        </Field>
                        <Field label={t("Type")}>
                            <input className="input" list="pay-kinds" maxLength={40} value={form.kind} placeholder={t("Bank, MoMo, e-Cash, PayPal …")} onChange={(e) => setForm({ ...form, kind: e.target.value })} />
                            <datalist id="pay-kinds">
                                {pay.kinds.map((k) => (
                                    <option key={k} value={k} />
                                ))}
                            </datalist>
                        </Field>
                        <Field label={t(numberLabel)} hint={t(numberHint)}>
                            <input className="input" maxLength={80} spellCheck={false} autoComplete="off" value={form.number} onChange={(e) => setForm({ ...form, number: e.target.value })} />
                        </Field>
                        <Field label={`${t("Name on the account")} (${t("if it is different")})`}>
                            <input className="input" maxLength={120} autoComplete="off" value={form.holder} onChange={(e) => setForm({ ...form, holder: e.target.value })} />
                        </Field>
                        <Field label={t("Your password")} hint={t("Then we email you a 6-digit code to finish.")}>
                            <input className="input" type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
                        </Field>
                    </div>
                </Modal>
            )}

            {codeOpen && (
                <Modal
                    title={t("Enter the code")}
                    sub={t("We emailed you a 6-digit code")}
                    icon="lock"
                    color="#10b981"
                    onClose={() => act("documents/payment-details/cancel", {}, { quiet: true }).then(() => setCodeOpen(false))}
                    foot={
                        <>
                            <button type="button" className="btn" onClick={() => act("documents/payment-details/cancel", {}, { quiet: true }).then(() => setCodeOpen(false))}>
                                {t("Cancel")}
                            </button>
                            <button type="button" className="btn btn-pri" disabled={busy || code.length !== 6} onClick={confirm}>
                                {t("Save")}
                            </button>
                        </>
                    }
                >
                    <input className="input code-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="••••••" autoFocus value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
                </Modal>
            )}

            {removing && (
                <Confirm
                    title={t("Remove {what}?", { what: `${removing.kind} ${removing.shown}` })}
                    text={t("The payment details of {whose} are removed. You can add them again later.", { whose: removing.whose })}
                    action={t("Remove")}
                    onClose={() => setRemoving(null)}
                    onYes={async () => {
                        const res = await act(`documents/payment-details/${removing.id}/delete`);
                        setRemoving(null);
                        if (res.ok) onChanged();
                    }}
                />
            )}
        </Card>
    );
}
