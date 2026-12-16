// The customer pays what was left pending on a sale (all of it or part).
import { useState } from "react";
import { call, fieldErrors, ApiError } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import Icon from "../../components/Icon";
import { Field, Modal, toast, todayIso } from "../../components/ui";

export default function ReceivePayment({ sale, currency, onClose, onSaved }: {
  sale: { ref: string; number: string; customer: string; pending: number };
  currency: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  const [value, setValue] = useState(String(sale.pending));
  const [date, setDate] = useState(todayIso);
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setErrors({});
    try {
      const res = await call<{ message: string }>(`/sales/${encodeURIComponent(sale.ref)}/payment`, {
        method: "POST",
        body: { amount: value, date, note },
      });
      toast(res.message);
      onSaved();
    } catch (e) {
      const f = fieldErrors(e);
      setErrors(Object.keys(f).length ? f : { amount: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={t("Receive payment")}
      sub={`${sale.number} · ${sale.customer} · ${amount(sale.pending, currency)} ${t("still to pay")}`}
      icon="cash"
      color="#10b981"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save payment")}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t("Amount received")} error={errors.amount}>
          <input className="input" type="number" min={1} step="any" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
        <Field label={t("Date")} error={errors.paid_on}>
          <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
      </div>
      <Field label={t("Note")} error={errors.note}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="MoMo, cash …" />
      </Field>
    </Modal>
  );
}
