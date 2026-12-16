// Stock → Property: rental property (earned back; Edit / Stop or Restart / Delete; rent and expenses in Finance) and
// business equipment (cost, used up, value now). Buying either is Property in Finance.
import { useState } from "react";
import type { StockEquipment, StockPage, StockRental } from "../../api";
import { useLang } from "../../i18n";
import { amount, day } from "../../format";
import Icon from "../../components/Icon";
import { act, Card, Confirm, Field, Modal, todayIso } from "../../components/ui";

const UNITS: [string, string][] = [
    ["hour", "per hour"],
    ["day", "per day"],
    ["month", "per month"],
    ["fixed", "fixed price per rental"],
];

type Kind = "rental" | "equipment";
/** What the window edits: a rental item, a piece of equipment, or nothing yet (Add property). */
export type PropertyItem = { kind: "rental"; item: StockRental } | { kind: "equipment"; item: StockEquipment } | null;

export function RentalModal({ page, item, kind: startKind = "rental", onClose, onSaved }: {
    page: StockPage;
    item: PropertyItem;
    kind?: Kind;
    onClose: () => void;
    onSaved: () => void;
}) {
    const { t } = useLang();
    const rental = item?.kind === "rental" ? item.item : null;
    const gear = item?.kind === "equipment" ? item.item : null;
    const [kind, setKind] = useState<Kind>(item?.kind ?? startKind);
    const [name, setName] = useState(item?.item.name ?? "");
    const [quantity, setQuantity] = useState(String(item?.item.quantity ?? 1));
    const [date, setDate] = useState(item?.item.acquired_on ?? todayIso());
    const [rate, setRate] = useState(rental ? String(rental.rate_value ?? "") : "");
    const [unit, setUnit] = useState(rental?.rate_unit ?? "day");
    const [cost, setCost] = useState(item?.item.cost ? String(item.item.cost) : "");
    const [years, setYears] = useState(String(gear?.years ?? rental?.years ?? 3));
    const [note, setNote] = useState(item?.item.note ?? "");
    const [errors, setErrors] = useState<Record<string, string>>({});
    const [busy, setBusy] = useState(false);
    const cur = page.currency;

    const save = async () => {
        setBusy(true);
        setErrors({});
        const res = await act("stock/rentals", {
            "item-item_id": item?.item.id ? String(item.item.id) : "",
            "item-kind": kind,
            "item-name": name,
            "item-quantity": quantity,
            "item-acquired_on": date,
            "item-rate": kind === "rental" ? rate : "",
            "item-rate_unit": unit,
            "item-cost": cost,
            "item-useful_years": years,
            "item-note": note,
        });
        setBusy(false);
        if (res.ok) onSaved();
        else setErrors(res.errors);
    };

    return (
        <Modal
            title={item ? t("Edit property") : t("Add property")}
            sub={t("Something the business owns and uses for years")}
            icon="key"
            color="#6366f1"
            onClose={onClose}
            foot={
                <>
                    <button type="button" className="btn" onClick={onClose}>
                        {t("Cancel")}
                    </button>
                    <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
                        <Icon name="check" size={16} />
                        {busy ? t("Saving…") : item ? t("Save") : t("Add")}
                    </button>
                </>
            }
        >
            <div className="kind-choice" role="radiogroup" aria-label={t("What is it?")}>
                {(
                    [
                        ["rental", "Rental property", "You rent it out: chairs, tents, a car, a room …"],
                        ["equipment", "Business equipment", "You use it to work: a computer, a fridge, a motorbike …"],
                    ] as [Kind, string, string][]
                ).map(([k, label, sub]) => (
                    <label key={k} className={kind === k ? "on" : ""}>
                        <input type="radio" name="property-kind" checked={kind === k} onChange={() => setKind(k)} />
                        <span>
                            <b>{t(label)}</b>
                            <span className="muted small">{t(sub)}</span>
                        </span>
                    </label>
                ))}
            </div>
            <Field label={t("Name")} error={errors.name}>
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("e.g. Laptop, Plastic chairs, Toyota Hiace")} maxLength={120} autoFocus />
            </Field>
            <div className="form-grid">
                <Field label={t("How many you own")} error={errors.quantity}>
                    <input className="input" type="number" min={1} step={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />
                </Field>
                <Field label={t("Bought on")} error={errors.acquired_on}>
                    <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
                </Field>
                {kind === "rental" && (
                    <>
                        <Field label={`${t("Rent for one item")} (${cur})`} error={errors.rate}>
                            <input className="input" type="number" min={0} step="any" value={rate} placeholder="0" onChange={(e) => setRate(e.target.value)} />
                        </Field>
                        <Field label={t("Charged")} error={errors.rate_unit}>
                            <select className="input" value={unit} onChange={(e) => setUnit(e.target.value)}>
                                {UNITS.map(([k, label]) => (
                                    <option key={k} value={k}>
                                        {t(label)}
                                    </option>
                                ))}
                            </select>
                        </Field>
                    </>
                )}
                <Field label={`${t("What it cost, all together")} (${cur})`} error={errors.cost} hint={t("Recorded in Finance as property, not as an expense.")}>
                    <input className="input" type="number" min={0} step="any" value={cost} placeholder="0" onChange={(e) => setCost(e.target.value)} />
                </Field>
                <Field label={t("Years it will be used")} error={errors.useful_years} hint={t("Profit counts its cost a little each month over these years.")}>
                    <input className="input" type="number" min={0.5} max={50} step={0.5} value={years} onChange={(e) => setYears(e.target.value)} />
                </Field>
            </div>
            <Field label={t("Note")} error={errors.note}>
                <input
                    className="input"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={kind === "equipment" ? t("e.g. HP ProBook for the shop counter") : t("e.g. White plastic, from Kigali Market")}
                    maxLength={200}
                />
            </Field>
        </Modal>
    );
}

export function RentalsCard({ page, onChanged }: { page: StockPage; onChanged: () => void }) {
    const { t } = useLang();
    const [editing, setEditing] = useState<PropertyItem | undefined>(undefined);
    const [removing, setRemoving] = useState<{ id: number; name: string; equipment: boolean } | null>(null);
    const can = Boolean(page.can_rent);
    const cur = page.currency;
    const rows = page.rentals;
    const gear = page.equipment;

    return (
        <>
            <Card
                className="span-12"
                title={t("Property")}
                extra={
                    <>
                        <span className="muted small">{t("Owned and used for years · bought as property in Finance, not as an expense")}</span>
                        {can && (
                            <button type="button" className="btn btn-sm" onClick={() => setEditing(null)}>
                                <Icon name="plus" size={14} />
                                {t("Property")}
                            </button>
                        )}
                    </>
                }
            >
                <h4 className="prop-head">
                    {t("Rental property")} <span className="muted">· {t("rented out, not sold · rent and expenses come from Finance")}</span>
                </h4>
                {rows.length ? (
                    <>
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th>{t("Item")}</th>
                                        <th className="num">{t("Owned")}</th>
                                        <th className="num">
                                            {t("Rent")} ({cur})
                                        </th>
                                        <th className="num">{t("Cost")}</th>
                                        <th className="num">{t("Rent received")}</th>
                                        <th className="num">{t("Expenses")}</th>
                                        <th className="num">{t("Earned")}</th>
                                        <th>{t("Paid back")}</th>
                                        {can && <th />}
                                    </tr>
                                </thead>
                                <tbody>
                                    {rows.map((r) => (
                                        <tr key={r.id ?? r.name} className={r.active ? "" : "row-off"}>
                                            <td>
                                                <b>{r.name}</b> {!r.active && <span className="pill">{t("Stopped")}</span>}
                                                {r.note && <div className="muted small">{r.note}</div>}
                                            </td>
                                            <td className="num">{amount(r.quantity)}</td>
                                            <td className="num">
                                                {r.rate_value !== undefined ? amount(r.rate_value) : r.rate}
                                                {r.rate_label && <div className="faint small">{t(r.rate_label)}</div>}
                                            </td>
                                            <td className="num">{r.cost ? amount(r.cost) : "—"}</td>
                                            <td className="num tone-good">{amount(r.income ?? 0)}</td>
                                            <td className="num tone-bad">{amount(r.expenses ?? 0)}</td>
                                            <td className="num strong">{amount(r.net ?? 0)}</td>
                                            <td className="paid-back">
                                                {!r.cost ? (
                                                    <span className="faint small" data-tip={t("Add what it cost you to see when it pays for itself")}>
                                                        {t("No cost entered")}
                                                    </span>
                                                ) : r.paid_back ? (
                                                    <span className="tone-good small strong">
                                                        ✓ {t("Paid for itself")}
                                                        {r.breakeven_on && <span className="muted block">{t("on {date}", { date: day(r.breakeven_on) })}</span>}
                                                    </span>
                                                ) : (
                                                    <>
                                                        <b className="small" data-tip={`${amount(r.missing ?? 0)} ${cur} ${t("still to earn")}`}>
                                                            {amount(Math.max(r.net ?? 0, 0))} ({r.paid_pct ?? 0}%)
                                                        </b>
                                                        <div className="bar-track">
                                                            <div className="bar-fill" style={{ width: `${r.paid_pct ?? 0}%` }} />
                                                        </div>
                                                        <span className="faint small">
                                                            {r.estimate_label ? t("about {when}", { when: t(r.estimate_label) }) : r.count ? t("costs more than it earns") : t("no rent yet")}
                                                        </span>
                                                    </>
                                                )}
                                            </td>
                                            {can && (
                                                <td className="row-actions">
                                                    {r.id !== undefined && (
                                                        <>
                                                            <button type="button" className="icon-btn" onClick={() => setEditing({ kind: "rental", item: r })} data-tip={t("Edit")} aria-label={t("Edit")}>
                                                                <Icon name="edit" size={17} />
                                                            </button>
                                                            <button
                                                                type="button"
                                                                className="btn btn-sm"
                                                                data-tip={r.active ? t("Not rented out any more (its history stays)") : t("Rent it out again")}
                                                                onClick={async () => {
                                                                    const res = await act(`stock/rentals/${r.id}/active`);
                                                                    if (res.ok) onChanged();
                                                                }}
                                                            >
                                                                {r.active ? t("Stop") : t("Restart")}
                                                            </button>
                                                            {!r.income && !r.expenses && (
                                                                <button
                                                                    type="button"
                                                                    className="icon-btn danger"
                                                                    onClick={() => setRemoving({ id: r.id as number, name: r.name, equipment: false })}
                                                                    data-tip={t("Delete")}
                                                                    aria-label={t("Delete")}
                                                                >
                                                                    <Icon name="trash" size={17} />
                                                                </button>
                                                            )}
                                                        </>
                                                    )}
                                                </td>
                                            )}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        <p className="hint">{t("Earned = rent received − expenses. An item has paid for itself when it has earned what it cost.")}</p>
                    </>
                ) : (
                    <p className="hint">{t("Nothing rented out yet. Use Property › Rental property for chairs, tents, a car, a room … anything you rent out instead of selling.")}</p>
                )}

                <h4 className="prop-head" style={{ marginTop: 22 }}>
                    {t("Business equipment")} <span className="muted">· {t("used to work, its cost spread over the years it is used")}</span>
                </h4>
                {gear.length ? (
                    <>
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th>{t("Item")}</th>
                                        <th className="num">{t("Owned")}</th>
                                        <th>{t("Bought on")}</th>
                                        <th className="num">
                                            {t("Cost")} ({cur})
                                        </th>
                                        <th className="num">{t("Years")}</th>
                                        <th className="num">{t("A month")}</th>
                                        <th className="num">{t("Used up so far")}</th>
                                        <th className="num">{t("Value now")}</th>
                                        {can && <th />}
                                    </tr>
                                </thead>
                                <tbody>
                                    {gear.map((g) => (
                                        <tr key={g.id} data-tip={t("{cost} spread over {n} months · {left} months left", { cost: `${amount(g.cost)} ${cur}`, n: g.months, left: g.months_left })}>
                                            <td>
                                                <b>{g.name}</b>
                                                {g.note && <div className="muted small">{g.note}</div>}
                                            </td>
                                            <td className="num">{amount(g.quantity)}</td>
                                            <td className="nowrap">{g.acquired_on ? day(g.acquired_on) : "—"}</td>
                                            <td className="num">{amount(g.cost)}</td>
                                            <td className="num">{Number((g.months / 12).toFixed(1))}</td>
                                            <td className="num muted">{amount(g.per_month)}</td>
                                            <td className="num muted">{amount(g.used)}</td>
                                            <td className="num strong">{amount(g.value)}</td>
                                            {can && (
                                                <td className="row-actions">
                                                    <button type="button" className="icon-btn" onClick={() => setEditing({ kind: "equipment", item: g })} data-tip={t("Edit")} aria-label={t("Edit")}>
                                                        <Icon name="edit" size={17} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="icon-btn danger"
                                                        onClick={() => setRemoving({ id: g.id, name: g.name, equipment: true })}
                                                        data-tip={t("Delete")}
                                                        aria-label={t("Delete")}
                                                    >
                                                        <Icon name="trash" size={17} />
                                                    </button>
                                                </td>
                                            )}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        <p className="hint">{t("A month = cost ÷ the months it will be used: what profit counts each month (depreciation). Value now = cost − used up so far.")}</p>
                    </>
                ) : (
                    <p className="hint">{t("No equipment yet. Use Property › Business equipment for a computer, a fridge, a delivery motorbike … anything the business uses to work.")}</p>
                )}
            </Card>
            {editing !== undefined && (
                <RentalModal
                    page={page}
                    item={editing}
                    onClose={() => setEditing(undefined)}
                    onSaved={() => {
                        setEditing(undefined);
                        onChanged();
                    }}
                />
            )}
            {removing && (
                <Confirm
                    title={t("Delete {name}?", { name: removing.name })}
                    text={
                        removing.equipment
                            ? t("Its purchase in Finance is removed too, so profit no longer counts it.")
                            : t("Nothing has been recorded for it. Its purchase in Finance (if any) is removed too.")
                    }
                    action={t("Delete")}
                    onClose={() => setRemoving(null)}
                    onYes={async () => {
                        const res = await act(`stock/rentals/${removing.id}/delete`);
                        setRemoving(null);
                        if (res.ok) onChanged();
                    }}
                />
            )}
        </>
    );
}
