// Finance → Owners (administrators): each owner's money, money waiting for a decision, undo requests, money in and
// out. Recorded right away for an added owner, once both sides confirm for one with CountWell Personal.
import { useState } from "react";
import type { FinanceOwners } from "../../api";
import { useLang } from "../../i18n";
import { amount, day } from "../../format";
import Icon from "../../components/Icon";
import { act, Card, Confirm, Field, Modal } from "../../components/ui";

type Row = FinanceOwners["rows"][number];
type Waiting = Row["waiting"][number];

export function OwnersCard({ owners, cur, onDone }: { owners: FinanceOwners; cur: string; onDone: () => void }) {
  const { t } = useLang();
  const [arrived, setArrived] = useState<{ owner: Row; money: Waiting } | null>(null);
  const [moving, setMoving] = useState<"in" | "out" | null>(null);
  const [asking, setAsking] = useState<{ owner: Row; code: string; both: boolean } | null>(null);
  const [busy, setBusy] = useState("");
  if (!owners.rows.length) return null;
  // every owner's latest money, newest first
  const recent = owners.rows.flatMap((o) => o.recent.map((r) => ({ o, r }))).sort((x, y) => (y.r.date ?? "").localeCompare(x.r.date ?? ""));
  const run = async (path: string, fields: Record<string, string> = {}) => {
    setBusy(path);
    const res = await act(path, fields);
    setBusy("");
    if (res.ok) onDone();
  };
  return (
    <Card
      title={t("Owners")}
      extra={
        <>
          <button type="button" className="btn btn-sm" onClick={() => setMoving("in")}>
            <Icon name="arrow_down" size={14} />
            {t("Money from an owner")}
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setMoving("out")}>
            <Icon name="arrow_up" size={14} />
            {t("Send money to an owner")}
          </button>
        </>
      }
    >
      <p className="muted small owners-lead">{t("Money between the business and its owners. An owner with CountWell Personal confirms each transfer there; for the others it is recorded right away.")}</p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>{t("Owner")}</th>
              <th>{t("Owner since")}</th>
              <th className="num">{t("Put in")} ({cur})</th>
              <th className="num">{t("Taken out")} ({cur})</th>
              <th className="num">{t("Net in the business")} ({cur})</th>
            </tr>
          </thead>
          <tbody>
            {owners.rows.map((o) => (
              <tr key={o.code}>
                <td>
                  <span className="owner-name">
                    <span className="avatar-sm">{o.name.slice(0, 1).toUpperCase()}</span>
                    <span>
                      <b className="block">{o.name}</b>
                      <span className="muted small">{o.personal ? t("CountWell Personal") : t("Recorded by the business")}</span>
                    </span>
                  </span>
                </td>
                <td className="muted">{o.since ? day(o.since) : "—"}</td>
                <td className="num strong tone-good">{amount(o.put_in)}</td>
                <td className="num strong tone-bad">{amount(o.taken_out)}</td>
                <td className={`num strong${o.put_in - o.taken_out < 0 ? " tone-bad" : ""}`}>{amount(o.put_in - o.taken_out)}</td>
              </tr>
            ))}
          </tbody>
          {owners.rows.length > 1 && (
            <tfoot>
              <tr className="total-row">
                <td>{t("Total")}</td>
                <td />
                <td className="num">{amount(owners.rows.reduce((s, o) => s + o.put_in, 0))}</td>
                <td className="num">{amount(owners.rows.reduce((s, o) => s + o.taken_out, 0))}</td>
                <td className="num">{amount(owners.rows.reduce((s, o) => s + o.put_in - o.taken_out, 0))}</td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      {owners.rows.map((o) => (
        <div key={o.code}>
        {o.waiting.map((w) => (
          <div key={w.code} className="owner-wait">
            <span className="grow">
              <b>
                {w.direction === "in" && w.by_business
                  ? t("{amount} from {name}", { name: o.name, amount: amount(w.amount, cur) })
                  : w.direction === "in"
                  ? t("{name} is sending {amount}", { name: o.name, amount: amount(w.amount, cur) })
                  : t("Sending {amount} to {name}", { name: o.name, amount: amount(w.amount, cur) })}
              </b>
              {w.direction === "in" && w.person_currency && w.person_currency !== cur && w.person_amount !== null && (
                <span className="muted"> ({amount(w.person_amount, w.person_currency)})</span>
              )}
              <span className="muted small block">
                {t(w.kind)}
                {w.by_business && w.direction === "in" && w.date ? ` · ${day(w.date)}` : ""}
                {w.note ? ` · ${w.note}` : ""} ·{" "}
                {w.by_business
                  ? t(w.direction === "in" ? "waiting for them to confirm it came from them" : "waiting for them to confirm it arrived")
                  : t("confirm when it arrives")}
              </span>
            </span>
            {!w.by_business ? (
              <>
                <button type="button" className="btn btn-pri btn-sm" onClick={() => setArrived({ owner: o, money: w })}>
                  <Icon name="check" size={14} />
                  {t("It arrived")}
                </button>
                <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => run(`finance/owners/money/${w.code}/refuse`)}>
                  {t("It didn't arrive")}
                </button>
              </>
            ) : (
              <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => run(`finance/owners/money/${w.code}/refuse`)}>
                {t("Cancel")}
              </button>
            )}
          </div>
        ))}
        {o.undo_asks.map((u) => (
          <div key={u.code} className="owner-wait">
            <span className="grow">
              <b>{t("{name} asks to undo {amount}", { name: o.name, amount: amount(u.amount, cur) })}</b>
              <span className="muted small block">
                {u.date ? day(u.date) : ""}
                {u.reason ? ` · ${u.reason}` : ""} · {t("if you agree, it is removed from both sides")}
              </span>
            </span>
            <button type="button" className="btn btn-pri btn-sm" disabled={!!busy} onClick={() => run(`finance/owners/money/${u.code}/undo/agree`)}>
              <Icon name="check" size={14} />
              {t("Agree")}
            </button>
            <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => run(`finance/owners/money/${u.code}/undo/keep`)}>
              {t("Keep it")}
            </button>
          </div>
        ))}
        </div>
      ))}
      {recent.length > 0 && (
        <details className="owner-recent">
          <summary className="muted small">{t("Recent money")}</summary>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t("Date")}</th>
                  <th>{t("Owner")}</th>
                  <th>{t("Type")}</th>
                  <th className="num">{t("Amount")} ({cur})</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {recent.map(({ o, r }) => (
                  <tr key={r.code}>
                    <td>{r.date ? day(r.date) : ""}</td>
                    <td>{o.name}</td>
                    <td>{t(r.kind)}</td>
                    <td className={`num strong ${r.kind === "Owner investment" ? "tone-good" : "tone-bad"}`}>{amount(r.amount)}</td>
                    <td className="row-actions">
                      {r.undo_asked ? (
                        <>
                          <button type="button" disabled aria-current="true" data-menu-state data-menu-label={t("Undo asked · waiting for {name}", { name: o.name })} />
                          <button type="button" className="btn btn-sm" data-menu-label={t("Take back")} disabled={!!busy} onClick={() => run(`finance/owners/money/${r.code}/undo/keep`)}>
                            {t("Take back")}
                          </button>
                        </>
                      ) : (
                        r.can_undo && (
                          <button type="button" className="btn btn-sm" data-menu-label={t("Undo")} onClick={() => setAsking({ owner: o, code: r.code, both: r.both })}>
                            <Icon name="refresh" size={14} />
                            {t("Undo")}
                          </button>
                        )
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">{t("A transfer can be undone within {days} days; with CountWell Personal, when both sides agree.", { days: owners.undo_days })}</p>
        </details>
      )}
      {arrived && <MoneyArrived owner={arrived.owner} money={arrived.money} cur={cur} today={owners.today} onClose={() => setArrived(null)} onDone={() => { setArrived(null); onDone(); }} />}
      {moving && <OwnerMoney direction={moving} owners={owners} cur={cur} onClose={() => setMoving(null)} onDone={() => { setMoving(null); onDone(); }} />}
      {asking && (
        <Confirm
          title={asking.both ? t("Ask {name} to undo this?", { name: asking.owner.name }) : t("Undo this transfer?")}
          text={asking.both ? t("If they agree, it is removed from Finance and from their accounts, bank fee included.") : t("It is removed from Finance.")}
          action={asking.both ? t("Ask to undo") : t("Undo it")}
          danger={false}
          onClose={() => setAsking(null)}
          onYes={async () => {
            const res = await act(`finance/owners/money/${asking.code}/undo`, {});
            setAsking(null);
            if (res.ok) onDone();
          }}
        />
      )}
    </Card>
  );
}

function MoneyArrived({ owner, money, cur, today, onClose, onDone }: { owner: Row; money: Waiting; cur: string; today: string; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [received, setReceived] = useState(String(money.amount));
  const [on, setOn] = useState(today);
  const [payer, setPayer] = useState("person");
  const [busy, setBusy] = useState(false);
  const got = Number(received.replace(/,/g, ""));
  const short = Number.isFinite(got) && got > 0 && got < money.amount ? Math.round((money.amount - got) * 100) / 100 : 0;
  return (
    <Modal
      title={t("Money arrived")}
      sub={t("Enter what really arrived")}
      icon="check"
      color="#10b981"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button
            type="button"
            className="btn btn-pri"
            disabled={busy || !(got > 0)}
            onClick={async () => {
              setBusy(true);
              const res = await act(`finance/owners/money/${money.code}/confirm`, { received, date: on, fee_payer: payer });
              setBusy(false);
              if (res.ok) onDone();
            }}
          >
            <Icon name="check" size={16} />
            {t("Confirm and record")}
          </button>
        </>
      }
    >
      <p className="small">{t("From {name}, expected {amount}.", { name: owner.name, amount: amount(money.amount, cur) })}</p>
      <div className="form-grid">
        <Field label={`${t("Amount that arrived")} (${cur})`}>
          <input className="input" inputMode="decimal" value={received} onChange={(e) => setReceived(e.target.value)} autoFocus />
        </Field>
        <Field label={t("Day it arrived")}>
          <input className="input" type="date" value={on} max={today} onChange={(e) => setOn(e.target.value)} />
        </Field>
      </div>
      {short > 0 && (
        <fieldset className="choice-box">
          <span className="small">{t("Less arrived than expected: {amount}. Who pays that?", { amount: amount(short, cur) })}</span>
          <label className="radio-row">
            <input type="radio" checked={payer === "person"} onChange={() => setPayer("person")} /> {t("The owner — their stake is what arrived")}
          </label>
          <label className="radio-row">
            <input type="radio" checked={payer === "business"} onChange={() => setPayer("business")} /> {t("The business — a bank fee in Finance, their stake is the full amount")}
          </label>
        </fieldset>
      )}
    </Modal>
  );
}

function OwnerMoney({ direction, owners, cur, onClose, onDone }: { direction: "in" | "out"; owners: FinanceOwners; cur: string; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [owner, setOwner] = useState(owners.rows[0]?.code ?? "");
  const [value, setValue] = useState("");
  const [kind, setKind] = useState(owners.kinds[0]?.key ?? "");
  const [on, setOn] = useState(owners.today);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const personal = owners.rows.find((o) => o.code === owner)?.personal ?? false;
  const into = direction === "in";
  return (
    <Modal
      title={into ? t("Money from an owner") : t("Send money to an owner")}
      sub={into ? t("Money an owner put into the business") : t("Capital back or a share of profit")}
      icon="arrow"
      color={into ? "#10b981" : "#3b82f6"}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button
            type="button"
            className="btn btn-pri"
            disabled={busy || !value.trim() || (!into && !note.trim())}
            onClick={async () => {
              setBusy(true);
              const res = await act(into ? "finance/owners/receive" : "finance/owners/send", { owner, amount: value, kind, note, date: on });
              setBusy(false);
              if (res.ok) onDone();
            }}
          >
            <Icon name="check" size={16} />
            {into ? t("Record") : t("Send")}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t("Owner")}>
          <select className="input" value={owner} onChange={(e) => setOwner(e.target.value)}>
            {owners.rows.map((o) => (
              <option key={o.code} value={o.code}>
                {o.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={`${into ? t("Amount that arrived") : t("Amount")} (${cur})`}>
          <input className="input" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
        {(into || !personal) && (
          <Field label={into ? t("Day it arrived") : t("Day it was sent")}>
            <input className="input" type="date" value={on} max={owners.today} onChange={(e) => setOn(e.target.value)} />
          </Field>
        )}
        {!into && (
          <Field label={t("What it is")}>
            <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
              {owners.kinds.map((k) => (
                <option key={k.key} value={k.key}>
                  {t(k.label)}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label={t("Note")}>
          <input className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder={into ? t("e.g. Money for new equipment") : t("e.g. Profit for November")} />
        </Field>
      </div>
      <p className="hint">
        {into
          ? personal
            ? t("They confirm in CountWell Personal which account it came from. Nothing is recorded until then.")
            : t("Recorded in Finance right away as Owner investment: it raises your cash, not your profit.")
          : personal
          ? t("They confirm in CountWell Personal when it arrives. Then it is in Finance as Owner withdrawal: it lowers your cash, not your profit.")
          : t("Recorded in Finance right away as Owner withdrawal: it lowers your cash, not your profit.")}
      </p>
    </Modal>
  );
}
