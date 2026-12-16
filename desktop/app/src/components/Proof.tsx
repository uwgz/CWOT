// ⋮ › Proof on orders, purchases and Finance entries (the website's proofs).
import { useEffect, useRef, useState } from "react";
import { call, webAction } from "../api";
import { useLang } from "../i18n";
import FileViewer from "./FileViewer";
import Icon from "./Icon";
import { Modal } from "./ui";

interface ProofFile {
    code: string;
    name: string;
    size: number;
    picture: boolean;
    by: string;
    on: string;
}

interface ProofList {
    ok?: boolean;
    error?: string | null;
    files: ProofFile[];
    receipt: { name: string } | null;
    most: number;
    can_remove: boolean;
}

const kb = (n: number) => (n < 1e6 ? `${Math.max(1, Math.round(n / 1000))} KB` : `${(n / 1e6).toFixed(1)} MB`);

export default function Proof({ kind, id, title, onReceipt, onClose }: {
    kind: "order" | "purchase" | "transaction";
    id: number;
    title: string;
    /** an order: open its receipt (a copy) */
    onReceipt?: () => void;
    onClose: () => void;
}) {
    const { t } = useLang();
    const [list, setList] = useState<ProofList | null>(null);
    const [error, setError] = useState("");
    const [adding, setAdding] = useState(false);
    const [armed, setArmed] = useState("");
    const [viewing, setViewing] = useState<ProofFile | null>(null);
    const pick = useRef<HTMLInputElement>(null);
    const path = `proofs/${kind}/${id}`;

    const take = (d: unknown) => {
        const j = d as Partial<ProofList> | null;
        if (j && Array.isArray(j.files)) {
            setList({ files: j.files, receipt: j.receipt ?? null, most: j.most ?? 5, can_remove: Boolean(j.can_remove) });
        }
        if (j && j.ok === false && j.error) setError(j.error);
    };

    useEffect(() => {
        call<ProofList>(`/web/${path}`)
            .then(take)
            .catch((e) => setError((e as Error).message));
    }, [path]); // eslint-disable-line react-hooks/exhaustive-deps

    const add = async (file: File) => {
        setError("");
        setAdding(true);
        const body = new FormData();
        body.append("file", file);
        const res = await webAction(path, body);
        setAdding(false);
        if (pick.current) pick.current.value = "";
        take(res.json);
        if (!res.ok && !(res.json as { error?: string } | null)?.error) setError(res.error ?? t("Something went wrong. Please try again."));
    };

    const remove = async (code: string) => {
        if (armed !== code) {                  // a second press removes it
            setArmed(code);
            return;
        }
        setError("");
        const res = await webAction(`proofs/file/${code}/delete`);
        setArmed("");
        take(res.json);
        if (!res.ok && !(res.json as { error?: string } | null)?.error) setError(res.error ?? t("Something went wrong. Please try again."));
    };

    const files = list?.files ?? [];
    return (
        <>
            <Modal
                title={`${t("Proof")} — ${title}`}
                sub={t("Invoices, delivery notes, payment screenshots …")}
                icon="proof"
                color="#0ea5e9"
                onClose={onClose}
                foot={
                    <button type="button" className="btn" onClick={onClose}>
                        {t("Close")}
                    </button>
                }
            >
                {!list && !error && <p className="hint">…</p>}
                {list && (
                    <div className="proof-list">
                        {list.receipt && (
                            <button type="button" className="proof-row" onClick={onReceipt} disabled={!onReceipt}>
                                <span className="proof-icon brand">
                                    <Icon name="print" size={18} />
                                </span>
                                <span className="proof-meta">
                                    <b>{list.receipt.name}</b>
                                    <span>{t("The order's receipt")}</span>
                                </span>
                            </button>
                        )}
                        {files.map((f) => (
                            <div className="proof-row" key={f.code}>
                                <button type="button" className="proof-open" onClick={() => setViewing(f)}>
                                    <span className="proof-icon">
                                        <Icon name={f.picture ? "camera" : "proof"} size={18} />
                                    </span>
                                    <span className="proof-meta">
                                        <b>{f.name}</b>
                                        <span>
                                            {kb(f.size)}
                                            {f.by ? ` — ${f.by}` : ""} — {f.on}
                                        </span>
                                    </span>
                                </button>
                                {list.can_remove &&
                                    (armed === f.code ? (
                                        <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => remove(f.code)}>
                                            {t("Remove this file?")}
                                        </button>
                                    ) : (
                                        <button type="button" className="icon-btn danger" onClick={() => remove(f.code)} aria-label={t("Remove")} data-tip={t("Remove")}>
                                            <Icon name="trash" size={16} />
                                        </button>
                                    ))}
                            </div>
                        ))}
                        {!list.receipt && !files.length && <p className="hint">{t("No file yet.")}</p>}
                    </div>
                )}
                {error && <div className="field-err">{error}</div>}
                {list && files.length < list.most && (
                    <label className={`proof-add${adding ? " busy" : ""}`}>
                        <Icon name="upload" size={16} />
                        <span>{adding ? t("Adding…") : t("Add a file")}</span>
                        <span className="faint">{t("PDF or picture, up to 3 MB")}</span>
                        <input
                            ref={pick}
                            type="file"
                            accept=".pdf,.png,.jpg,.jpeg,.webp"
                            hidden
                            disabled={adding}
                            onChange={(e) => {
                                const file = e.target.files?.[0];
                                if (file) add(file);
                            }}
                        />
                    </label>
                )}
            </Modal>
            {viewing && (
                <FileViewer
                    path={`proofs/file/${viewing.code}`}
                    name={viewing.name}
                    mime={viewing.picture ? "image/jpeg" : "application/pdf"}
                    sub={title}
                    onClose={() => setViewing(null)}
                />
            )}
        </>
    );
}
