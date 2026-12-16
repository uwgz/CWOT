// ⋮ › History of an order, purchase or item, newest first, worded by the server.
import { useEffect, useState } from "react";
import { call, type HistoryEntry } from "../api";
import { useLang } from "../i18n";
import { day } from "../format";
import { Modal } from "./ui";

export default function History({ kind, id, title, onClose }: {
    kind: "order" | "purchase" | "product";
    /** the order's number (S-INV-12), the purchase's id, the item's ref */
    id: string | number;
    title: string;
    onClose: () => void;
}) {
    const { t } = useLang();
    const [entries, setEntries] = useState<HistoryEntry[] | null>(null);
    const [failed, setFailed] = useState("");
    useEffect(() => {
        call<{ entries: HistoryEntry[] }>(`/history/${kind}/${encodeURIComponent(String(id))}`)
            .then((d) => setEntries(Array.isArray(d.entries) ? d.entries : []))
            .catch((e) => setFailed((e as Error).message));
    }, [kind, id]);

    return (
        <Modal
            title={`${t("History")} · ${title}`}
            sub={t("When, who and what changed")}
            icon="history"
            color="#64748b"
            onClose={onClose}
            foot={
                <button type="button" className="btn" onClick={onClose}>
                    {t("Close")}
                </button>
            }
        >
            {failed && <div className="alert alert-bad">{failed}</div>}
            {!entries && !failed && <p className="hint">…</p>}
            {entries && !entries.length && <p className="hint">{t("Nothing recorded yet.")}</p>}
            {entries && entries.length > 0 && (
                <ol className="history">
                    {entries.map((e, i) => (
                        <li key={i} className={i === 0 ? "first" : ""}>
                            <b>
                                {e.text}
                                {e.no && <span className="mono muted"> {e.no}</span>}
                            </b>
                            {e.lines.map(([label, before, after], j) => (
                                <p key={j} className="muted small">
                                    {label}: <s>{before}</s> → <b>{after}</b>
                                </p>
                            ))}
                            {e.note && <p className="muted small">{e.note}</p>}
                            <p className="faint small">
                                {e.at ? `${day(e.at.slice(0, 10))} · ${e.at.slice(11, 16)} · ` : ""}
                                {e.who}
                            </p>
                        </li>
                    ))}
                </ol>
            )}
        </Modal>
    );
}
