// Finance actions besides Record income / expense: pay a salary, rental money, fix or delete entries and salary
// payments, "How this works". All through the website's forms (bridge.py).
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { call, type FinancePage, type FinanceRow } from "../../api";
import { useLang } from "../../i18n";
import { amount, day } from "../../format";
import Icon from "../../components/Icon";
import { act, Confirm, Field, Modal, todayIso } from "../../components/ui";

// ---- Pay salary -------------------------------------------------------------------------------------

/** What Pay salary needs: the Finance page, or the Employees page (which also has these). */
export type SalaryData = Pick<FinancePage, "currency" | "salary">;

export function PaySalary({ page, employee: preset, onClose, onSaved }: { page: SalaryData; employee?: number; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const staff = page.salary.staff;
  const [employee, setEmployee] = useState(preset ? String(preset) : staff[0] ? String(staff[0].id) : "");
  const [period, setPeriod] = useState(page.salary.periods[0]?.key ?? "");
  const [date, setDate] = useState(todayIso);
  const [value, setValue] = useState("");
  const [bonus, setBonus] = useState("0");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const person = staff.find((s) => String(s.id) === employee);
  const before = page.salary.paid[employee]?.[period];
  const left = person ? Math.max(0, person.salary - (before?.so_far ?? 0)) : 0;
  const now = value.trim() === "" ? left : Number(value) || 0;
  const total = now + (Number(bonus) || 0);

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act("finance/salary", { employee_id: employee, period, paid_on: date, amount: value, bonus });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <Modal
      title={t("Pay salary")}
      sub={t("All of the month's salary, or a part now and the rest later")}
      icon="wallet"
      color="#8b5cf6"
      onClose={onClose}
      foot={
        <>
          <div className="modal-total">
            {t("Paid now")}
            <b>{amount(total, page.currency)}</b>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !staff.length}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Pay")}
          </button>
        </>
      }
    >
      {!staff.length ? (
        <p className="empty">{t("No team members with a salary yet. Add them on the Team page.")}</p>
      ) : (
        <>
          <div className="form-grid">
            <Field label={t("Team member")} error={errors.employee_id}>
              <select className="input" value={employee} onChange={(e) => setEmployee(e.target.value)}>
                {staff.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} — {s.job}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t("Month")} error={errors.period}>
              <select className="input" value={period} onChange={(e) => setPeriod(e.target.value)}>
                {page.salary.periods.map((p) => (
                  <option key={p.key} value={p.key}>
                    {t(p.label)}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          {person && (
            <div className="pay-facts">
              <div>
                <span className="muted small">{t("Salary")}</span>
                <b>{amount(person.salary, page.currency)}</b>
              </div>
              <div>
                <span className="muted small">{t("Paid so far")}</span>
                <b>{amount(before?.so_far ?? 0, page.currency)}</b>
                {before?.last && <small className="muted">{t("last on {date}", { date: before.last })}</small>}
              </div>
              <div>
                <span className="muted small">{t("Left to pay")}</span>
                <b className={left ? "tone-warn" : "tone-good"}>{amount(left, page.currency)}</b>
              </div>
              <div>
                <span className="muted small">{t("Last paid")}</span>
                <b className="small">{t(person.last)}</b>
              </div>
            </div>
          )}
          <div className="form-grid form-grid-3">
            <Field label={t("Salary paid now")} error={errors.amount} hint={t("Empty: all that is left ({left})", { left: amount(left) })}>
              <input className="input" type="number" min={0} step="any" value={value} placeholder={String(left)} onChange={(e) => setValue(e.target.value)} />
            </Field>
            <Field label={t("Bonus")} error={errors.bonus}>
              <input className="input" type="number" min={0} step="any" value={bonus} onChange={(e) => setBonus(e.target.value)} />
            </Field>
            <Field label={t("Date paid")} error={errors.paid_on}>
              <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
            </Field>
          </div>
        </>
      )}
    </Modal>
  );
}

// ---- Rental money -----------------------------------------------------------------------------------

export function RentalMoney({ page, onClose, onSaved }: { page: FinancePage; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [item, setItem] = useState("");
  const [kind, setKind] = useState("income");
  const [value, setValue] = useState("");
  const [category, setCategory] = useState(page.rental_categories.includes("Repairs & maintenance") ? "Repairs & maintenance" : page.rental_categories[0] ?? "");
  const [date, setDate] = useState(todayIso);
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act("finance/rental", {
      "rental-item_id": item,
      "rental-kind": kind,
      "rental-amount": value,
      "rental-category": category,
      "rental-occurred_on": date,
      "rental-note": note,
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <Modal
      title={t("Rental money")}
      sub={t("Rent received for a rental item, or money spent on it")}
      icon="key"
      color="#0ea5e9"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !page.rentals.length}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save")}
          </button>
        </>
      }
    >
      {!page.rentals.length ? (
        <p className="empty">{t("Nothing rented out yet. Add rental items on the Stock page (Add rental).")}</p>
      ) : (
        <>
          <div className="form-grid">
            <Field label={t("Item")} error={errors.item_id}>
              <select className="input" value={item} onChange={(e) => setItem(e.target.value)}>
                <option value="">{t("Choose…")}</option>
                {page.rentals.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                    {r.active ? "" : ` (${t("stopped")})`}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t("Income or expense")} error={errors.kind}>
              <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="income">{t("Income — rent received")}</option>
                <option value="expense">{t("Expense — money spent on it")}</option>
              </select>
            </Field>
            <Field label={t("Amount")} error={errors.amount}>
              <input className="input" type="number" min={1} step="any" value={value} onChange={(e) => setValue(e.target.value)} />
            </Field>
            <Field label={t("Date")} error={errors.occurred_on}>
              <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
            </Field>
          </div>
          {kind === "expense" && (
            <Field label={t("Category")} error={errors.category}>
              <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
                {page.rental_categories.map((c) => (
                  <option key={c} value={c}>
                    {t(c)}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label={t("Note")} error={errors.note}>
            <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("e.g. 50 chairs × 2 days")} maxLength={120} />
          </Field>
        </>
      )}
    </Modal>
  );
}

// ---- Fix an entry / a salary payment ----------------------------------------------------------------

export function EditEntry({ page, row, onClose, onSaved }: { page: FinancePage; row: FinanceRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [value, setValue] = useState(String(Math.abs(row.amount)));
  const [date, setDate] = useState(row.date);
  const [category, setCategory] = useState(row.category);
  const [party, setParty] = useState(row.party);
  const [description, setDescription] = useState(row.description);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const income = row.kind === "income" || row.kind === "fin_in";      // (owner & loans in: money in too)
  const choices = useMemo(() => {
    const list = page.categories.all;
    return list.includes(row.category) ? list : [row.category, ...list];
  }, [page.categories, row.category]);

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act(`finance/entries/${row.id}/edit`, {
      "edit-amount": value,
      "edit-occurred_on": date,
      "edit-category": category,
      "edit-party": party,
      "edit-description": description,
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <>
      <Modal
        title={income ? t("Edit income") : t("Edit expense")}
        sub={`${row.number} · ${day(row.date)}`}
        icon="edit"
        color={income ? "#10b981" : "#ef4444"}
        onClose={onClose}
        foot={
          <>
            <button type="button" className="btn btn-danger-ghost" onClick={() => setAsking(true)}>
              <Icon name="trash" size={16} />
              {t("Delete")}
            </button>
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
              <Icon name="check" size={16} />
              {busy ? t("Saving…") : t("Save changes")}
            </button>
          </>
        }
      >
        <div className="form-grid">
          <Field label={`${t("Amount")} (${page.currency})`} error={errors.amount}>
            <input className="input" type="number" min={1} step="any" value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <Field label={t("Date")} error={errors.occurred_on}>
            <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Field label={t("Category")} error={errors.category}>
            <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
              {choices.map((c) => (
                <option key={c} value={c}>
                  {t(c)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={income ? t("Received from") : t("Paid to")} error={errors.party}>
            <input className="input" value={party} onChange={(e) => setParty(e.target.value)} maxLength={120} />
          </Field>
        </div>
        <Field label={t("Description")} error={errors.description}>
          <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={200} />
        </Field>
      </Modal>
      {asking && (
        <Confirm
          title={income ? t("Delete this income?") : t("Delete this expense?")}
          text={`${row.description} · ${amount(Math.abs(row.amount), page.currency)}`}
          action={t("Delete")}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act(`finance/entries/${row.id}/delete`);
            setAsking(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}

export function EditSalary({ page, row, onClose, onSaved }: { page: FinancePage; row: FinanceRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const pay = row.salary!;
  const [date, setDate] = useState(pay.date);
  const [bonus, setBonus] = useState(String(pay.bonus));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act(`finance/salaries/${pay.id}/edit`, { "pay-paid_on": date, "pay-bonus": bonus });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <>
      <Modal
        title={t("Salary payment")}
        sub={pay.label}
        icon="wallet"
        color="#8b5cf6"
        onClose={onClose}
        foot={
          <>
            <button type="button" className="btn btn-danger-ghost" onClick={() => setAsking(true)}>
              <Icon name="undo" size={16} />
              {t("Undo payment")}
            </button>
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
              <Icon name="check" size={16} />
              {busy ? t("Saving…") : t("Save changes")}
            </button>
          </>
        }
      >
        <p className="hint">{t("The salary itself can't be changed: undo the payment and pay again. The date and the bonus can.")}</p>
        <div className="form-grid">
          <Field label={t("Date paid")} error={errors.paid_on}>
            <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Field label={t("Bonus")} error={errors.bonus}>
            <input className="input" type="number" min={0} step="any" value={bonus} onChange={(e) => setBonus(e.target.value)} />
          </Field>
        </div>
        <div className="modal-total modal-total-line">
          {t("Total")}
          <b>{amount(pay.basic + (Number(bonus) || 0), page.currency)}</b>
        </div>
      </Modal>
      {asking && (
        <Confirm
          title={t("Undo this salary payment?")}
          text={t("{what} is removed — it can be paid again.", { what: pay.label })}
          action={t("Undo payment")}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act(`finance/salaries/${pay.id}/delete`);
            setAsking(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}

// ---- How this works (the website's Notes) -----------------------------------------------------------

interface GuideSection {
  title: string;
  intro: string;
  terms: { id: string; term: string; text: string; formula: string[]; where: { symbol: string; meaning: string }[]; example: string }[];
}

export function GuideModal({ section, onClose, children }: { section: string; onClose: () => void; children?: ReactNode }) {
  const { t, lang } = useLang();
  const [data, setData] = useState<GuideSection | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    call<GuideSection>(`/guide/${section}?lang=${lang}`)
      .then(setData)
      .catch((e) => setError((e as Error).message));
  }, [section, lang]);
  return (
    <Modal
      title={data?.title ?? t("How this works")}
      sub={t("From the Notes of CountWell One")}
      icon="info"
      wide
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose}>
          {t("Close")}
        </button>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      {data ? (
        <div className="guide">
          <p className="muted">{data.intro}</p>
          {children}
          <dl>
            {data.terms.map((term) => (
              <div key={term.id} className="guide-term">
                <dt>{term.term}</dt>
                {term.text && <dd>{term.text}</dd>}
                {term.formula.length > 0 && (
                  <dd className="guide-formula">
                    {term.formula.map((f, i) => (
                      // drawn and escaped by the server (app/utils/mathfmt.py)
                      <div key={i} dangerouslySetInnerHTML={{ __html: f }} />
                    ))}
                    {term.where.length > 0 && (
                      <div className="guide-where">
                        <div className="guide-where-head">{t("where")}</div>
                        <dl>
                          {term.where.map((w, i) => (
                            <div key={i}>
                              <dt dangerouslySetInnerHTML={{ __html: w.symbol }} />
                              <dd>{w.meaning}</dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    )}
                  </dd>
                )}
                {term.example && (
                  <dd className="guide-example">
                    <b>{t("Example:")}</b> {term.example}
                  </dd>
                )}
              </div>
            ))}
          </dl>
        </div>
      ) : (
        !error && <p className="muted">{t("Loading…")}</p>
      )}
    </Modal>
  );
}

/** "Your numbers today" above the loss notes (administrators), like the website's Notes. */
export function LossNumbers({ page }: { page: Pick<FinancePage, "currency" | "capacity"> }) {
  const { t } = useLang();
  const c = page.capacity;
  const m = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `${n < 0 ? "−" : ""}${amount(Math.abs(n))}`);
  if (!c.configured) return <p className="hint">{t("Enter your cash (Enter cash position, on the Finance page) to see the calculation with your own numbers.")}</p>;
  const rows: [string, string, string, boolean?, string?][] = [
    [t("Cash on hand"), `${m(c.cash_counted)} + ${m(c.in_since)} − ${m(c.out_since)}`, m(c.cash)],
    [t("Debts"), "", m(c.debts)],
    [t("Net cash"), `${m(c.cash)} − ${m(c.debts)}`, m(c.net_cash), true],
    [t("Running costs a month (paid, no equipment)"), "", m(c.avg_running)],
    [t("Salaries a month"), "", m(c.avg_salaries)],
    [t("Fixed costs a month"), `${m(c.avg_running)} + ${m(c.avg_salaries)}`, m(c.avg_operating), true],
    [t("Safety reserve"), `${c.reserve_months} × ${m(c.avg_operating)}`, m(c.reserve)],
    [t("Can lose in total"), `${m(c.net_cash)} − ${m(c.reserve)}`, m(c.capacity), true, (c.capacity ?? 0) < 0 ? "tone-bad" : ""],
    [t("Can afford to lose a month"), `${m(Math.max(c.capacity ?? 0, 0))} ÷ ${c.target_months}`, m(c.affordable), true],
    [t("Cash in a month"), "", m(c.avg_cash_in)],
    [t("Cash out a month"), "", m(c.avg_cash_out)],
    [t("Net burn rate"), `${m(c.avg_cash_out)} − ${m(c.avg_cash_in)}`, m(c.burn), true, c.burn > 0 ? "tone-bad" : "tone-good"],
  ];
  if (c.burn > 0) {
    rows.push([t("Headroom"), `${m(c.affordable)} − ${m(c.burn)}`, m(c.headroom), true, (c.headroom ?? 0) < 0 ? "tone-bad" : "tone-good"]);
    rows.push([t("Cash runway"), `${m(c.net_cash)} ÷ ${m(c.burn)}`, c.runway_months === null ? "—" : t("{n} months", { n: c.runway_months.toFixed(1) }), true]);
  }
  rows.push([t("Stock at cost (not counted)"), "", m(c.stock_value)]);
  return (
    <div className="numbers">
      <div className="numbers-head">
        <b>{t("Your numbers today")}</b> <span className="muted">({page.currency})</span>
      </div>
      <p className="muted small">
        {t("Averages over {n} months ({window}). Cash counted on {date}.", {
          n: Math.max(c.months_measured, 1),
          window: c.window_label,
          date: c.cash_set_at ? day(c.cash_set_at) : "—",
        })}
      </p>
      {rows.map(([step, numbers, value, strong, tone]) => (
        <div key={step} className={`numbers-row${strong ? " strong" : ""}`}>
          <span>{step}</span>
          <span className="muted mono small">{numbers ? `= ${numbers}` : ""}</span>
          <span className={tone ?? ""}>{value}</span>
        </div>
      ))}
    </div>
  );
}

// ---- Cash position ("How much loss can we afford?") -------------------------------------------------

export function CashPosition({ page, onClose, onSaved }: { page: FinancePage; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const c = page.capacity;
  const cur = page.currency;
  const [cash, setCash] = useState(c.configured && c.cash !== null ? String(c.cash) : "");
  const [debts, setDebts] = useState(c.configured ? String(c.debts ?? 0) : "0");
  const [reserve, setReserve] = useState(String(c.reserve_months ?? 3));
  const [target, setTarget] = useState(String(c.target_months ?? 12));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act("finance/cash", { cash_on_hand: cash, debts, reserve_months: reserve, target_months: target });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <Modal
      title={t("Cash position")}
      sub={t("What the business has and owes today")}
      icon="wallet"
      color="#10b981"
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
        <Field label={`${t("Cash on hand today")} (${cur})`} error={errors.cash_on_hand} hint={t("Add up all bank accounts, mobile money and cash in the till")}>
          <input className="input" type="number" min={0} step="1" value={cash} placeholder={t("Bank + mobile money + cash")} onChange={(e) => setCash(e.target.value)} autoFocus />
        </Field>
        <Field label={`${t("Money the business owes")} (${cur})`} error={errors.debts} hint={t("Loans and bills not yet paid")}>
          <input className="input" type="number" min={0} step="1" value={debts} placeholder="0" onChange={(e) => setDebts(e.target.value)} />
        </Field>
        <Field label={t("Safety reserve (months)")} error={errors.reserve_months} hint={t("Running costs + salaries to keep untouched. 3–6 is usual")}>
          <input className="input" type="number" min={0} max={24} step="1" value={reserve} onChange={(e) => setReserve(e.target.value)} />
        </Field>
        <Field label={t("Months to become profitable")} error={errors.target_months} hint={t("How long you can keep losing money")}>
          <input className="input" type="number" min={1} max={60} step="1" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}
