/* Print a receipt (the website's page, framed): after an order and from its menu. Printable for 24 hours, then
   shown as a copy. */
import { useEffect, useRef, useState } from "react";
import { callBlobUrl } from "../../api";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { Modal, toast } from "../../components/ui";

const PAPERS: [string, string][] = [["58", "58 mm"], ["80", "80 mm"], ["a4", "A4"]];
const KEY = "cw-receipt-paper";

function savedPaper() {
  try {
    const v = localStorage.getItem(KEY) || "80";
    return PAPERS.some(([p]) => p === v) ? v : "80";
  } catch {
    return "80";
  }
}

export default function Receipt({ sale, copy = false, onClose }: { sale: { ref: string; number: string }; copy?: boolean; onClose: () => void }) {
  const { t } = useLang();
  const [paper, setPaper] = useState(savedPaper);
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    let url: string | null = null;
    let gone = false;
    setFailed(false);
    callBlobUrl(`/sales/${encodeURIComponent(sale.ref)}/receipt?paper=${paper}${copy ? "&view=1" : ""}`).then((u) => {
      if (gone) {
        if (u) URL.revokeObjectURL(u);
        return;
      }
      url = u;
      if (u) setSrc(u);
      else setFailed(true);
    });
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [sale.ref, paper, copy]);

  const choose = (p: string) => {
    setPaper(p);
    try {
      localStorage.setItem(KEY, p);
    } catch {
      /* private window: not remembered */
    }
  };
  const print = () => {
    const w = frame.current?.contentWindow;
    if (!w) return;
    try {
      w.focus();
      w.print();
    } catch {
      toast(t("The receipt can't be printed from here. Try again."), "bad");
    }
  };

  return (
    <Modal
      title={copy ? t("Receipt") : t("Print receipt")}
      sub={copy ? t("Copy: receipts can be printed during the first 24 hours only.") : t("Give the customer a receipt for this order")}
      icon="print"
      color="#0ea5e9"
      wide
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Close")}
          </button>
          {!copy && (
            <button type="button" className="btn btn-pri" onClick={print} disabled={!src || failed}>
              <Icon name="print" size={16} />
              {t("Print")}
            </button>
          )}
        </>
      }
    >
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 10 }}>
        <b>{sale.number}</b>
        <div className="seg" style={{ marginBottom: 0 }} role="group" aria-label={t("Paper")}>
          {PAPERS.map(([p, label]) => (
            <button key={p} type="button" className={p === paper ? "on" : ""} onClick={() => choose(p)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      {failed ? (
        <p className="hint">{t("The receipt needs the internet. Check your connection and try again.")}</p>
      ) : (
        <iframe ref={frame} title={t("Receipt")} src={src ?? undefined}
                style={{ width: "100%", height: "58vh", border: "1px solid var(--c-line)", borderRadius: 12, background: "#e9ebef" }} />
      )}
      <p className="hint" style={{ marginTop: 8 }}>{t("58 and 80 mm are the rolls of receipt printers. In the print window, choose your printer.")}</p>
    </Modal>
  );
}
