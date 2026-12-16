// Record income or Record expense, as on the website (stock is bought on the Stock page, not here).
import { useState } from "react";
import { call, fieldErrors, ApiError } from "../../api";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { Field, Modal, toast, todayIso } from "../../components/ui";

export default function RecordMoney({ kind, categories, onClose, onSaved }: {
  kind: "income" | "expense";
  categories: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  const income = kind === "income";
  const [value, setValue] = useState("");
  const [date, setDate] = useState(todayIso);
  const [category, setCategory] = useState(income ? "Service fees" : "Rent & utilities");
  const [party, setParty] = useState("");
  const [description, setDescription] = useState("");
  const [months, setMonths] = useState("36");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setErrors({});
    try {
      const res = await call<{ message: string }>(`/finance/${kind}`, {
        method: "POST",
        body: { amount: value, date, category, party, description, useful_months: category === "Equipment" ? months : "" },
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
      title={income ? t("Record income") : t("Record expense")}
      sub={income ? t("Money that came in, other than sales") : t("Money that went out: rent, transport, repairs …")}
      icon={income ? "arrow_down" : "arrow_up"}
      color={income ? "#10b981" : "#ef4444"}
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
      <div className="form-grid">
        <Field label={t("Amount")} error={errors.amount}>
          <input className="input" type="number" min={1} step="any" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
        <Field label={t("Date")} error={errors.occurred_on}>
          <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label={t("Category")} error={errors.category}>
          <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
            {categories.map((c) => (
              <option key={c} value={c}>
                {t(c)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("Paid to / received from")} error={errors.party}>
          <input className="input" value={party} onChange={(e) => setParty(e.target.value)} />
        </Field>
      </div>
      <Field label={t("Description")} error={errors.description}>
        <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      {category === "Equipment" && (
        <Field label={t("Lasts about (months)")} error={errors.useful_months}>
          <input className="input" type="number" min={1} max={600} value={months} onChange={(e) => setMonths(e.target.value)} />
        </Field>
      )}
    </Modal>
  );
}
