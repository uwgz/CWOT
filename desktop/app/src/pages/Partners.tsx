// Partners: who the business works with, how to reach them and their orders; administrators add, edit, remove.
import { useEffect, useState } from "react";
import { type Me, type Partner, type PartnersPage } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { day } from "../format";
import Icon from "../components/Icon";
import { act, Card, Chip, Confirm, Field, Modal, PageHead, SearchBox, Stale } from "../components/ui";
import { takeFind } from "../shell/nav";

export default function Partners({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void }) {
    const { t } = useLang();
    const [q, setQ] = useState(() => takeFind("partners"));
    const [kind, setKind] = useState("");
    const path = `/partners?${new URLSearchParams({ q, kind })}`;
    const { data, stale, error, loading, reload } = useCached<PartnersPage>(`${me.user.id}@${me.business.username}`, path);
    const [editing, setEditing] = useState<Partner | null | undefined>(undefined);
    const [removing, setRemoving] = useState<Partner | null>(null);
    useEffect(() => onCrumb(data ? t(data.total === 1 ? "{n} partner" : "{n} partners", { n: data.total }) : ""), [data, onCrumb, t]);


    return (
        <div className="page">
            <PageHead
                title={t("Partners")}
                sub={
                    <>
                        {t("Customers, suppliers and everyone the business works with")}
                        <Stale stale={stale} loading={loading} />
                    </>
                }
            >
                <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
                    <Icon name="refresh" size={17} />
                </button>
                {data?.can_edit && (
                    <button type="button" className="btn btn-pri btn-big" onClick={() => setEditing(null)}>
                        <Icon name="plus" size={17} />
                        {t("New partner")}
                    </button>
                )}
            </PageHead>

            {error && !data && <div className="alert alert-bad">{error}</div>}

            {data && (
                <Card>
                    <div className="chips" role="group" aria-label={t("Type")}>
                        <Chip on={!kind} onClick={() => setKind("")}>
                            {t("All")} · {data.total}
                        </Chip>
                        {data.types.map((ty) => (
                            <Chip key={ty.key} on={kind === ty.key} onClick={() => setKind(kind === ty.key ? "" : ty.key)}>
                                <i className="chip-dot" style={{ color: ty.color }} />
                                {t(ty.key)}
                            </Chip>
                        ))}
                        <span className="chips-end">
                            <SearchBox value={q} onSearch={setQ} placeholder={t("Search name, phone, email, address…")} />
                        </span>
                    </div>
                    {data.partners.length ? (
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th>{t("Name")}</th>
                                        <th>{t("Type")}</th>
                                        <th>{t("Phone")}</th>
                                        <th>{t("Email")}</th>
                                        <th>{t("Address")}</th>
                                        <th className="num">{t("Orders")}</th>
                                        <th>{t("Last order")}</th>
                                        <th />
                                    </tr>
                                </thead>
                                <tbody>
                                    {data.partners.map((p) => (
                                        <tr key={p.id} onDoubleClick={data.can_edit ? () => setEditing(p) : undefined} data-tip={p.note || undefined}>
                                            <td>
                                                <span className="who">
                                                    <span className="org-partner-icon" style={{ background: `${p.color}1f`, color: p.color }}>
                                                        <Icon name={p.icon} size={16} />
                                                    </span>
                                                    <b>{p.name}</b>
                                                </span>
                                            </td>
                                            <td className="muted">{t(p.kind)}</td>
                                            <td className="nowrap">{p.phone || <span className="faint">—</span>}</td>
                                            <td className="ellipsis" style={{ maxWidth: 200 }}>
                                                {p.email || <span className="faint">—</span>}
                                            </td>
                                            <td className="ellipsis" style={{ maxWidth: 200 }}>
                                                {p.address || <span className="faint">—</span>}
                                            </td>
                                            <td className="num">{p.orders || <span className="faint">0</span>}</td>
                                            <td className="nowrap">{p.last_order ? day(p.last_order) : <span className="faint">—</span>}</td>
                                            <td className="row-actions" data-chat-find={p.name} data-chat-q="1" data-chat-about={`${t("Partner")} ${p.name} — ${t(p.kind)}`}>
                                                {data.can_edit && (
                                                    <>
                                                        <button type="button" onClick={() => setEditing(p)} aria-label={t("Edit")}>
                                                            <Icon name="edit" size={17} />
                                                        </button>
                                                        <button type="button" className="danger" onClick={() => setRemoving(p)} aria-label={t("Remove")}>
                                                            <Icon name="trash" size={17} />
                                                        </button>
                                                    </>
                                                )}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    ) : (
                        <div className="empty-state">
                            <Icon name="handshake" size={30} />
                            <b>{q || kind ? t("No matches") : t("No partners yet")}</b>
                            <span className="muted">{q || kind ? "" : t("Add the customers and suppliers you work with, then pick them when you create an order.")}</span>
                        </div>
                    )}
                </Card>
            )}

            {data && editing !== undefined && (
                <PartnerForm
                    page={data}
                    partner={editing}
                    onClose={() => setEditing(undefined)}
                    onSaved={() => {
                        setEditing(undefined);
                        reload();
                    }}
                />
            )}
            {removing && (
                <Confirm
                    title={t("Remove {name}?", { name: removing.name })}
                    text={t("Their past orders stay, under their name.")}
                    action={t("Remove")}
                    onClose={() => setRemoving(null)}
                    onYes={async () => {
                        const res = await act(`partners/${removing.id}/delete`, { back: "partners" });
                        setRemoving(null);
                        if (res.ok) reload();
                    }}
                />
            )}
        </div>
    );
}

/** New or Edit partner: the same boxes as the website (the Org chart uses this window too). */
export function PartnerForm({ page, partner, back = "partners", onClose, onSaved, onRemove }: {
    page: { types: { key: string }[] };
    partner: { id: number; name: string; kind: string; note: string; phone?: string; email?: string; address?: string } | null;
    back?: "partners" | "org";
    onClose: () => void;
    onSaved: () => void;
    onRemove?: () => void;
}) {
    const { t } = useLang();
    const [name, setName] = useState(partner?.name ?? "");
    const [kind, setKind] = useState(partner?.kind ?? page.types[0]?.key ?? "Customer");
    const [phone, setPhone] = useState(partner?.phone ?? "");
    const [email, setEmail] = useState(partner?.email ?? "");
    const [address, setAddress] = useState(partner?.address ?? "");
    const [note, setNote] = useState(partner?.note ?? "");
    const [errors, setErrors] = useState<Record<string, string>>({});
    const [busy, setBusy] = useState(false);
    const save = async () => {
        if (!note.trim()) {
            setErrors({ note: t("Please write a short note.") });
            return;
        }
        setBusy(true);
        setErrors({});
        const res = await act(partner ? `partners/${partner.id}/save` : "partners/save", { name, kind, phone, email, address, note, back });
        setBusy(false);
        if (res.ok) onSaved();
        else setErrors(res.errors);
    };
    return (
        <Modal
            title={partner ? t("Edit partner") : t("New partner")}
            sub={t("Someone the business works with: customer, supplier, investor, bank …")}
            icon="handshake"
            color="#0ea5e9"
            onClose={onClose}
            foot={
                <>
                    {partner && onRemove && (
                        <button type="button" className="btn btn-danger-ghost" onClick={onRemove}>
                            <Icon name="trash" size={16} />
                            {t("Remove")}
                        </button>
                    )}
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
            <div className="form-grid">
                <Field label={t("Name")} error={errors.name}>
                    <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoFocus />
                </Field>
                <Field label={t("Type")} error={errors.kind}>
                    <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
                        {page.types.map((k) => (
                            <option key={k.key} value={k.key}>
                                {t(k.key)}
                            </option>
                        ))}
                    </select>
                </Field>
                <Field label={t("Phone")} error={errors.phone}>
                    <input className="input" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={40} />
                </Field>
                <Field label={t("Email")} error={errors.email} hint={t("Gets an email each time an order moves on.")}>
                    <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={120} />
                </Field>
            </div>
            <Field label={t("Address")} error={errors.address} hint={t("Orders for this partner are delivered here.")}>
                <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} maxLength={200} />
            </Field>
            <Field label={t("Note")} error={errors.note}>
                <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("e.g. Orders every Monday, pays within 7 days")} maxLength={200} />
            </Field>
        </Modal>
    );
}
