// ⋮ › Description (anyone writes the first, administrators change it) and Rename item (administrators, same SKU).
import { useState } from "react";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { act, Field, Modal } from "../../components/ui";

export function DescriptionModal({ product, purchase, admin, onClose, onSaved }: {
    product: { ref: string; name: string; sku: string; description?: string };
    /** the purchase it was opened from (its History then shows the change too) */
    purchase?: number;
    admin: boolean;
    onClose: () => void;
    onSaved: () => void;
}) {
    const { t } = useLang();
    const old = product.description;
    const canEdit = admin || !old;
    const [tab, setTab] = useState<"view" | "edit">("view");
    const [text, setText] = useState(old);
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        const res = await act(`stock/${encodeURIComponent(product.ref)}/description`, { description: text, purchase: purchase ? String(purchase) : "" });
        setBusy(false);
        if (res.ok) onSaved();
    };
    return (
        <Modal
            title={t("Description")}
            sub={`${product.name} · ${product.sku}`}
            icon="note"
            color="#8b5cf6"
            onClose={onClose}
            foot={
                <>
                    <button type="button" className="btn" onClick={onClose}>
                        {t("Close")}
                    </button>
                    {tab === "edit" && (
                        <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
                            <Icon name="check" size={16} />
                            {busy ? t("Saving…") : t("Save")}
                        </button>
                    )}
                </>
            }
        >
            <div className="seg" role="tablist">
                <button type="button" role="tab" aria-selected={tab === "view"} className={tab === "view" ? "on" : ""} onClick={() => setTab("view")}>
                    {t("View")}
                </button>
                <button type="button" role="tab" aria-selected={tab === "edit"} className={tab === "edit" ? "on" : ""} onClick={() => setTab("edit")} disabled={!canEdit}>
                    {t("Edit")}
                </button>
            </div>
            {tab === "view" ? (
                <div>
                    {old ? <p className="desc-text">{old}</p> : <p className="faint">{t("No description yet.")} {canEdit && t("Press Edit to write one.")}</p>}
                    {!canEdit && <p className="faint small">{t("Only an administrator can change it.")}</p>}
                </div>
            ) : (
                <Field label={t("Description")} hint={old ? t("Empty it and save to remove the description.") : undefined}>
                    <textarea
                        className="input textarea"
                        rows={6}
                        maxLength={1000}
                        value={text}
                        onChange={(e) => setText(e.target.value)}
                        placeholder={t("e.g. Also called ibishyimbo in the north. 25 kg bags.")}
                        autoFocus
                    />
                </Field>
            )}
        </Modal>
    );
}

export function RenameModal({ product, onClose, onSaved }: {
    product: { ref: string; name: string; sku: string };
    onClose: () => void;
    onSaved: () => void;
}) {
    const { t } = useLang();
    const [name, setName] = useState(product.name);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const save = async () => {
        if (!name.trim()) {
            setError(t("Write the new name."));
            return;
        }
        setBusy(true);
        const res = await act(`stock/${encodeURIComponent(product.ref)}/rename`, { name });
        setBusy(false);
        if (res.ok) onSaved();
        else setError(res.error || Object.values(res.errors)[0] || "");
    };
    return (
        <Modal
            title={t("Rename item")}
            sub={`SKU ${product.sku}`}
            icon="edit"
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
            <Field label={t("Name")} error={error || undefined} hint={t("The new name shows everywhere: stock, orders, reports. The SKU stays the same.")}>
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoFocus />
            </Field>
        </Modal>
    );
}
