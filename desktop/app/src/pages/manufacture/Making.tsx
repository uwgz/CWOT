// Manufacture parts: Recipes, runs (Make again, Cancel) and the Recipe and Make pop-ups, saved through the
// website's forms (stock/making.py rules).
import { useMemo, useState } from "react";
import type { Making, MakingRecipe, MakingRun } from "../../api";
import { useLang } from "../../i18n";
import { amount, day } from "../../format";
import Icon from "../../components/Icon";
import { act, Card, Confirm, Field, Modal, todayIso } from "../../components/ui";

const BLUE = "#0f6cbd";
type Line = { product_id: string; quantity: string };

export type MakingDoing =
  | { kind: "recipe"; recipe: MakingRecipe | null }
  | { kind: "unrecipe"; recipe: MakingRecipe }
  | { kind: "make"; recipe?: string; again?: MakingRun }
  | { kind: "cancel"; run: MakingRun }
  | { kind: "delete"; run: MakingRun };

/** The Recipes card: one line per recipe, as on the website. */
export function RecipesCard({ making, onDo }: { making: Making; onDo: (d: MakingDoing) => void }) {
  const { t } = useLang();
  const sku = (r: MakingRecipe) => making.items.find((i) => i.id === r.product_id)?.sku ?? r.ref;
  return (
    <Card className="span-12" title={t("Recipes")} extra={<span className="muted small">{t("What one batch takes")}</span>}>
      {making.recipes.length ? (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t("Product")}</th>
                  <th className="num">{t("One batch makes")}</th>
                  <th>{t("What one batch takes")}</th>
                  <th className="num">{t("A batch costs")}</th>
                  <th className="num">{t("One costs")}</th>
                  <th className="num">{t("Sells at")}</th>
                  <th className="num">{t("Kept")}</th>
                  <th className="num">{t("In stock")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {making.recipes.map((r) => (
                  <tr key={r.ref} data-tip={r.note || undefined}>
                    <td>
                      <b>{r.name}</b>
                      <span className="faint tiny block">{sku(r)}</span>
                    </td>
                    <td className="num">
                      {amount(r.makes)} {r.unit}
                    </td>
                    <td>
                      {r.inputs.map((i) => (
                        <span className="block nowrap small" key={i.product_id}>
                          {i.name}{" "}
                          <b>
                            {amount(i.quantity)} {i.unit}
                          </b>
                        </span>
                      ))}
                    </td>
                    <td className="num">{amount(r.batch_cost)}</td>
                    <td className="num strong">{amount(r.item_cost)}</td>
                    <td className="num">{r.price ? amount(r.price) : <span className="faint" data-tip={t("No selling price yet: set it in Stock")}>—</span>}</td>
                    <td className="num">{r.price && r.kept != null ? <b className={r.kept > 0 ? "tone-good" : "tone-bad"}>{r.kept}%</b> : <span className="faint">—</span>}</td>
                    <td className="num">{amount(r.quantity)}</td>
                    <td className="row-actions" data-chat-find={r.ref} data-chat-about={`${t("Recipe")} ${r.name} (${r.ref})`}>
                      {making.can_make && (
                        <button type="button" className="btn btn-sm btn-pri" data-menu-main data-menu-label={t("Make")} onClick={() => onDo({ kind: "make", recipe: r.ref })}>
                          <Icon name="factory" size={14} />
                          {t("Make")}
                        </button>
                      )}
                      {making.can_recipe && (
                        <>
                          <button type="button" className="icon-btn" data-menu-label={t("Edit")} onClick={() => onDo({ kind: "recipe", recipe: r })} aria-label={t("Change the recipe for {name}", { name: r.name })}>
                            <Icon name="edit" size={17} />
                          </button>
                          <button type="button" className="icon-btn danger" data-menu-label={t("Remove the recipe")} onClick={() => onDo({ kind: "unrecipe", recipe: r })} aria-label={t("Remove the recipe")}>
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
          <p className="hint">{t("Costs are at today’s average cost of each input. Make takes the inputs out of stock and adds what was made, at what it really cost.")}</p>
        </>
      ) : (
        <p className="hint">
          {t("No recipes yet. A recipe says what one batch takes, e.g. 25 kg flour, 2 kg sugar and 1 kg yeast make 200 bread.")}{" "}
          {making.can_recipe ? t("Add the first one with New recipe.") : t("A manager adds them.")}
        </p>
      )}
    </Card>
  );
}

/** The runs: date, number, what, batches, good, spoiled, cost of one, total — Make again and Cancel. */
export function RunsTable({ runs, currency, canMake, admin, recipeOf, onDo, detail }: {
  runs: MakingRun[];
  currency: string;
  canMake: boolean;
  admin: boolean;
  recipeOf: Set<number>;
  onDo: (d: MakingDoing) => void;
  detail?: boolean;
}) {
  const { t } = useLang();
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>{t("Date")}</th>
            <th>{t("Run #")}</th>
            <th>{t("Made")}</th>
            <th className="num">{t("Batches")}</th>
            <th className="num">{t("Good")}</th>
            <th className="num">{t("Spoiled")}</th>
            {detail && <th>{t("Used")}</th>}
            {detail && <th className="num">{t("Other costs")}</th>}
            <th className="num">{t("Cost of one")}</th>
            <th className="num">
              {t("Total")} ({currency})
            </th>
            <th>{t("Recorded by")}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.no} className={r.cancelled ? "row-off" : ""}>
              <td className="nowrap">{day(r.date)}</td>
              <td className="mono muted small nowrap">{r.no}</td>
              <td>
                <b>{r.name}</b>
                {r.note && <div className="muted small">{r.note}</div>}
              </td>
              <td className="num">{amount(r.batches)}</td>
              <td className="num">{amount(r.good)}</td>
              <td className={`num${r.spoiled ? " tone-bad" : ""}`}>{amount(r.spoiled)}</td>
              {detail && (
                <td className="muted small used-cell">
                  {r.used
                    .filter((u) => u.quantity)
                    .map((u, i) => (
                      <div key={i}>
                        {u.name} {amount(u.quantity)}
                        {u.planned && u.planned !== u.quantity ? (
                          <b className={u.quantity > u.planned ? "tone-bad" : "tone-good"}> ({t("recipe: {n}", { n: amount(u.planned) })})</b>
                        ) : null}
                      </div>
                    ))}
                </td>
              )}
              {detail && <td className="num">{r.other_cost ? amount(r.other_cost) : "—"}</td>}
              <td className="num">{amount(r.unit_cost)}</td>
              <td className="num strong">{amount(r.total)}</td>
              <td className="nowrap">{r.by}</td>
              <td className="row-actions">
                {canMake && recipeOf.has(r.product_id) && (
                  <button type="button" className="icon-btn" data-menu-label={t("Make again")} onClick={() => onDo({ kind: "make", recipe: r.ref, again: r })} data-tip={t("Make again, like {no}", { no: r.no })} aria-label={t("Make again, like {no}", { no: r.no })}>
                    <Icon name="refresh" size={17} />
                  </button>
                )}
                {r.cancelled ? (
                  <>
                    <button type="button" disabled aria-current="true" data-menu-state data-menu-label={t("Cancelled")} />
                    {admin && (
                      <button type="button" className="icon-btn danger" data-menu-label={t("Delete")} onClick={() => onDo({ kind: "delete", run: r })} data-tip={t("Delete this cancelled run")} aria-label={t("Delete {no}", { no: r.no })}>
                        <Icon name="trash" size={17} />
                      </button>
                    )}
                  </>
                ) : (
                  admin && (
                    <button type="button" className="icon-btn danger" data-menu-label={t("Cancel…")} onClick={() => onDo({ kind: "cancel", run: r })} data-tip={t("Cancel this run (made by mistake)")} aria-label={t("Cancel {no}", { no: r.no })}>
                      <Icon name="undo" size={17} />
                    </button>
                  )
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The pop-ups for whatever MakingCards (or the Production report) asked for. */
export function MakingModals({ making, currency, doing, onClose, onSaved }: {
  making: Making;
  currency: string;
  doing: MakingDoing;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  if (doing.kind === "recipe") return <RecipeModal making={making} currency={currency} recipe={doing.recipe} onClose={onClose} onSaved={onSaved} />;
  if (doing.kind === "make") return <MakeModal making={making} currency={currency} start={doing.recipe} again={doing.again} onClose={onClose} onSaved={onSaved} />;
  if (doing.kind === "unrecipe")
    return (
      <Confirm
        title={t("Remove this recipe?")}
        text={t("The product and what was already made stay. You can write the recipe again later.")}
        action={t("Remove")}
        onClose={onClose}
        onYes={async () => {
          const res = await act("manufacture/recipe/delete", { recipe: doing.recipe.ref });
          if (res.ok) onSaved();
          else onClose();
        }}
      />
    );
  if (doing.kind === "delete")
    return (
      <Confirm
        title={t("Delete {no}?", { no: doing.run.no })}
        text={t("It was cancelled, so nothing else changes: it only leaves this list. Its number is not used again.")}
        action={t("Delete")}
        onClose={onClose}
        onYes={async () => {
          const res = await act("manufacture/delete", { run: doing.run.no });
          if (res.ok) onSaved();
          else onClose();
        }}
      />
    );
  return (
    <Confirm
      title={t("Cancel {no}?", { no: doing.run.no })}
      text={t("Its inputs go back into stock, what it made leaves stock, and its other costs leave Finance. It stays in this list, marked cancelled.")}
      action={t("Cancel the run")}
      onClose={onClose}
      onYes={async () => {
        const res = await act("manufacture/cancel", { run: doing.run.no });
        if (res.ok) onSaved();
        else onClose();
      }}
    />
  );
}

// ---- Input rows (both pop-ups) ------------------------------------------------------------------------

function Lines({ making, lines, setLines, exclude, currency, planned, checkStock }: {
  making: Making;
  lines: Line[];
  setLines: (l: Line[]) => void;
  exclude?: number;
  currency: string;
  planned?: (id: number) => number | null;
  checkStock?: boolean;
}) {
  const { t } = useLang();
  const byId = useMemo(() => new Map(making.items.map((p) => [String(p.id), p])), [making.items]);
  const set = (i: number, patch: Partial<Line>) => setLines(lines.map((l, k) => (k === i ? { ...l, ...patch } : l)));
  return (
    <div className="mk-lines">
      {lines.map((l, i) => {
        const p = byId.get(l.product_id);
        const q = Number(l.quantity) || 0;
        const plan = p && planned ? planned(p.id) : null;
        const short = checkStock && p && q > p.quantity;
        return (
          <div className="line-row" key={i}>
            <select className="input" value={l.product_id} onChange={(e) => set(i, { product_id: e.target.value })} aria-label={t("Input")}>
              <option value="">{t("Pick an input…")}</option>
              {making.items
                .filter((x) => x.id !== exclude)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name} · {x.sku}
                  </option>
                ))}
            </select>
            <div className="line-qty">
              <input className="input" type="number" min={1} value={l.quantity} onChange={(e) => set(i, { quantity: e.target.value })} aria-label={t("Quantity")} />
              <span className="muted small" data-tip={t("Quantity of preference")}>{p?.unit ?? "QoP"}</span>
            </div>
            <span className={`small ${short ? "tone-bad" : "muted"}`}>
              {p
                ? short
                  ? t("Only {n} in stock", { n: amount(p.quantity) })
                  : `${plan !== null && plan !== undefined ? `${t("recipe: {n}", { n: amount(plan) })} · ` : ""}${amount(q * p.cost, currency)}`
                : ""}
            </span>
            <button type="button" className="icon-btn" onClick={() => setLines(lines.length > 1 ? lines.filter((_, k) => k !== i) : [{ product_id: "", quantity: "" }])} aria-label={t("Remove")}>
              <Icon name="x" size={16} />
            </button>
          </div>
        );
      })}
      <button type="button" className="line-add" onClick={() => setLines([...lines, { product_id: "", quantity: "" }])}>
        <Icon name="plus" size={15} />
        {t("Add an input")}
      </button>
    </div>
  );
}

const costOf = (making: Making, lines: Line[]) =>
  lines.reduce((sum, l) => {
    const p = making.items.find((x) => String(x.id) === l.product_id);
    return sum + (p ? (Number(l.quantity) || 0) * p.cost : 0);
  }, 0);

/** What one costs, rounded like the currency (RWF: whole francs; USD: cents), as the website saves it */
const rounded = (making: Making, n: number) => (making.decimals ? Math.round(n * 100) / 100 : Math.round(n));

const keptText = (price: number, each: number) => (price ? `${Math.round(((price - each) * 100) / price)}%` : "—");

function fields(lines: Line[]) {
  const ok = lines.filter((l) => l.product_id);
  return { input_product: ok.map((l) => l.product_id), input_qty: ok.map((l) => l.quantity) };
}

// ---- Recipe -----------------------------------------------------------------------------------------

function RecipeModal({ making, currency, recipe, onClose, onSaved }: {
  making: Making;
  currency: string;
  recipe: MakingRecipe | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  const [mode, setMode] = useState<"pick" | "new">("pick");
  const [productId, setProductId] = useState("");
  const [name, setName] = useState("");
  const [makes, setMakes] = useState(recipe ? String(recipe.makes) : "");
  const [note, setNote] = useState(recipe?.note ?? "");
  const [lines, setLines] = useState<Line[]>(
    recipe?.inputs.length ? recipe.inputs.map((i) => ({ product_id: String(i.product_id), quantity: String(i.quantity) })) : [{ product_id: "", quantity: "" }],
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const output = recipe ? recipe.product_id : mode === "pick" ? Number(productId) || undefined : undefined;
  const price = recipe?.price ?? 0;
  const batch = costOf(making, lines);
  const n = Number(makes) || 0;
  const each = n ? rounded(making, batch / n) : 0;

  const save = async () => {
    setBusy(true);
    setError("");
    const res = await act("manufacture/recipe", {
      recipe: recipe?.ref ?? "", mode: recipe ? "pick" : mode, product_id: mode === "pick" ? productId : "", name: mode === "new" ? name : "",
      makes, note, ...fields(lines),
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.making_error ?? res.error ?? "");
  };

  if (removing && recipe)
    return (
      <Confirm
        title={t("Remove this recipe?")}
        text={t("The product and what was already made stay. You can write the recipe again later.")}
        action={t("Remove")}
        onClose={() => setRemoving(false)}
        onYes={async () => {
          const res = await act("manufacture/recipe/delete", { recipe: recipe.ref });
          if (res.ok) onSaved();
          else setRemoving(false);
        }}
      />
    );

  return (
    <Modal
      wide
      title={t("Recipe")}
      sub={t("What one batch takes, and what it makes")}
      icon="factory"
      color={BLUE}
      onClose={onClose}
      foot={
        <>
          {recipe && (
            <button type="button" className="btn danger" onClick={() => setRemoving(true)}>
              <Icon name="trash" size={15} />
              {t("Remove")}
            </button>
          )}
          <span className="grow" />
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save recipe")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      <div className="form-grid">
        <Field label={t("What it makes")}>
          {recipe ? (
            <input className="input" value={recipe.name} readOnly />
          ) : mode === "pick" ? (
            <>
              <select className="input" value={productId} onChange={(e) => setProductId(e.target.value)}>
                <option value="">{t("Pick a product…")}</option>
                {making.items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} · {p.sku}
                  </option>
                ))}
              </select>
              <button type="button" className="link-btn" onClick={() => setMode("new")}>
                {t("It’s a new product")}
              </button>
            </>
          ) : (
            <>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("e.g. Bread 500 g")} autoFocus />
              <button type="button" className="link-btn" onClick={() => setMode("pick")}>
                {t("Pick a product already in stock")}
              </button>
            </>
          )}
        </Field>
        <Field label={t("One batch makes")}>
          <div className="line-qty">
            <input className="input" type="number" min={1} value={makes} onChange={(e) => setMakes(e.target.value)} />
            <span className="muted small" data-tip={t("Quantity of preference")}>QoP</span>
          </div>
        </Field>
      </div>
      <Field label={t("What one batch takes")} hint={t("Inputs come from your stock list: buy them first")}>
        <Lines making={making} lines={lines} setLines={setLines} exclude={output} currency={currency} />
      </Field>
      <Field label={t("Notes")}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("e.g. bake 35 minutes at 200°")} />
      </Field>
      <dl className="sum-box">
        <dt>{t("A batch costs")}</dt>
        <dd>{amount(batch, currency)}</dd>
        <dt>{t("One costs")}</dt>
        <dd>{n ? amount(each, currency) : "—"}</dd>
        <dt>{t("Sells at")}</dt>
        <dd>{price ? amount(price, currency) : "—"}</dd>
        <dt className="strong">{t("You keep")}</dt>
        <dd className="strong">{price && n ? keptText(price, each) : "—"}</dd>
      </dl>
    </Modal>
  );
}

// ---- Make (and Make again) ----------------------------------------------------------------------------

function MakeModal({ making, currency, start, again, onClose, onSaved }: {
  making: Making;
  currency: string;
  start?: string;
  again?: MakingRun;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  const recipeOf = (ref: string) => making.recipes.find((r) => r.ref === ref);
  const fromRecipe = (r: MakingRecipe | undefined, batches: number): Line[] =>
    r ? r.inputs.map((i) => ({ product_id: String(i.product_id), quantity: String(i.quantity * batches) })) : [{ product_id: "", quantity: "" }];
  const [ref, setRef] = useState(start ?? "");
  const recipe = recipeOf(ref);
  const [batches, setBatches] = useState(String(again?.batches ?? 1));
  const [lines, setLines] = useState<Line[]>(() =>
    again ? again.used.filter((u) => u.quantity).map((u) => ({ product_id: String(u.product_id), quantity: String(u.quantity) })) : fromRecipe(recipe, 1),
  );
  const [made, setMade] = useState(again ? String(again.made) : recipe ? String(recipe.makes) : "");
  const [spoiled, setSpoiled] = useState(String(again?.spoiled ?? 0));
  const [other, setOther] = useState(again?.other_cost ? String(again.other_cost) : "");
  const [otherNote, setOtherNote] = useState(again?.other_note ?? "");
  const [note, setNote] = useState(again?.note ?? "");
  const [date, setDate] = useState(todayIso);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const pickRecipe = (value: string) => {
    setRef(value);
    const r = recipeOf(value);
    setBatches("1");
    setLines(fromRecipe(r, 1));
    setMade(r ? String(r.makes) : "");
  };
  const changeBatches = (value: string) => {
    setBatches(value);
    const n = Number(value) || 1;
    setLines(fromRecipe(recipe, n));
    if (recipe) setMade(String(recipe.makes * n));
  };
  const inputs = costOf(making, lines);
  const extra = Number(other) || 0;
  const good = Math.max(0, (Number(made) || 0) - (Number(spoiled) || 0));
  const each = good ? rounded(making, (inputs + extra) / good) : 0;
  const planned = (id: number) => {
    const i = recipe?.inputs.find((x) => x.product_id === id);
    return i ? i.quantity * (Number(batches) || 1) : null;
  };

  const save = async () => {
    setBusy(true);
    setError("");
    const res = await act("manufacture/make", {
      recipe: ref, batches, made, spoiled, other_cost: other, other_note: otherNote, occurred_on: date, note, ...fields(lines),
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.making_error ?? res.error ?? "");
  };

  return (
    <Modal
      wide
      title={t("Make")}
      sub={t("The inputs leave stock, what you made arrives in Bulk H/W")}
      icon="factory"
      color={BLUE}
      onClose={onClose}
      foot={
        <>
          <div className="modal-total">
            {t("One costs")}
            <b>{good ? amount(each, currency) : "—"}</b>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !ref}>
            <Icon name="factory" size={16} />
            {busy ? t("Saving…") : t("Save")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      {again && <div className="alert alert-info">{t("Filled from {no}: change what is different. Saving makes a new run with its own number.", { no: again.no })}</div>}
      <div className="form-grid form-grid-3">
        <Field label={t("What you made")}>
          <select className="input" value={ref} onChange={(e) => pickRecipe(e.target.value)}>
            <option value="">{t("Pick a recipe…")}</option>
            {making.recipes.map((r) => (
              <option key={r.ref} value={r.ref}>
                {r.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("Batches")}>
          <input className="input" type="number" min={1} value={batches} onChange={(e) => changeBatches(e.target.value)} />
        </Field>
        <Field label={t("Date")}>
          <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
      </div>
      <Field label={t("What was really used")} hint={t("From the recipe: change it if you used more or less, or add something")}>
        <Lines making={making} lines={lines} setLines={setLines} exclude={recipe?.product_id} currency={currency} planned={planned} checkStock />
      </Field>
      <div className="form-grid">
        <Field label={t("How many came out")}>
          <div className="line-qty">
            <input className="input" type="number" min={1} value={made} onChange={(e) => setMade(e.target.value)} />
            <span className="muted small" data-tip={t("Quantity of preference")}>QoP</span>
          </div>
        </Field>
        <Field label={t("Of which spoiled")}>
          <div className="line-qty">
            <input className="input" type="number" min={0} value={spoiled} onChange={(e) => setSpoiled(e.target.value)} />
            <span className="muted small" data-tip={t("Quantity of preference")}>QoP</span>
          </div>
        </Field>
        <Field label={`${t("Other costs")} (${currency})`}>
          <input className="input" type="number" min={0} step="any" value={other} onChange={(e) => setOther(e.target.value)} placeholder="0" />
        </Field>
        <Field label={t("What they were")}>
          <input className="input" value={otherNote} onChange={(e) => setOtherNote(e.target.value)} placeholder={t("e.g. firewood, electricity, a day’s worker")} />
        </Field>
      </div>
      <Field label={t("Notes")}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <dl className="sum-box">
        <dt>{t("Inputs")}</dt>
        <dd>{amount(inputs, currency)}</dd>
        <dt>+ {t("Other costs")}</dt>
        <dd>{amount(extra, currency)}</dd>
        <dt>= {t("Total")}</dt>
        <dd className="strong">{amount(inputs + extra, currency)}</dd>
        <dt>÷ {t("Good ones")}</dt>
        <dd>{amount(good)}</dd>
        <dt className="strong">{t("One costs")}</dt>
        <dd className="strong">{good ? amount(each, currency) : "—"}</dd>
        <dt>{t("Sells at")}</dt>
        <dd>{recipe?.price ? amount(recipe.price, currency) : "—"}</dd>
        <dt>{t("You keep")}</dt>
        <dd className="strong">{recipe?.price && good ? keptText(recipe.price, each) : "—"}</dd>
      </dl>
      <p className="hint">{t("Other costs are recorded in Finance as Production costs, and are part of what each one costs.")}</p>
    </Modal>
  );
}
