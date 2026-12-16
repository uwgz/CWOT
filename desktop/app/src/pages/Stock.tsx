// Stock: figures, Bulk H/W, items and where they are, movements, locations, purchases, property, Buy stock.
import { useEffect, useState } from "react";
import { type Me, type StockPage, type StockProduct, type StockPurchase } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, day, shortAmount } from "../format";
import Icon from "../components/Icon";
import Kpi from "../components/dashboard/Kpi";
import { act, Card, Confirm, PageHead, SearchBox, SeenEye, Stale } from "../components/ui";
import BuyStock from "./stock/BuyStock";
import { ReturnPurchase } from "./sales/Returns";
import { RentalModal, RentalsCard } from "./stock/Rentals";
import { CodesModal, EditPurchase, LocationModal, MoveStock, PhotosModal, PrintLabels, SetMinimum, SetPrice } from "./stock/Actions";
import { DescriptionModal, RenameModal } from "./stock/More";
import History from "../components/History";
import Proof from "../components/Proof";
import { takeFind } from "../shell/nav";

type Doing =
  | { kind: "buy"; refill?: number }
  | { kind: "move"; product?: number; from?: number }
  | { kind: "price" | "minimum" | "delete"; product: StockProduct }
  | { kind: "purchase" | "photos" | "codes" | "return" | "proof" | "phistory"; purchase: StockPurchase }
  | { kind: "history"; product: StockProduct }
  | { kind: "describe"; product: { ref: string; name: string; sku: string; description?: string }; purchase?: number }
  | { kind: "rename"; product: { ref: string; name: string; sku: string } }
  | { kind: "location" | "labels" | "rental" }
  | { kind: "locrename" | "locremove"; location: { id: number; name: string } }
  | null;

interface Props {
  me: Me;
  onCrumb: (text: string) => void;
  refreshMe: () => void;
}

export default function Stock({ me, onCrumb, refreshMe }: Props) {
  const { t } = useLang();
  const [found] = useState(() => takeFind("stock")); // a chat message about a purchase or an item
  const [q, setQ] = useState(found);
  const [where, setWhere] = useState("");
  const path = `/stock?${new URLSearchParams({ q, where })}`;
  const { data, stale, error, loading, reload } = useCached<StockPage>(`${me.user.id}@${me.business.username}`, path);
  const [doing, setDoing] = useState<Doing>(null);
  const done = () => {
    setDoing(null);
    reload();
  };
  const [filter, setFilter] = useState(found);
  const [shown, setShown] = useState(10); // "Show 10 more": both lists of the top row, as on the website

  const low = data?.kpis.low ?? 0;
  useEffect(
    () => onCrumb(data ? (low ? t(low === 1 ? "{n} item below minimum" : "{n} items below minimum", { n: low }) : t("All items above minimum")) : ""),
    [data, low, onCrumb, t],
  );
  const cur = data?.currency ?? me.business.currency;
  const k = data?.kpis;
  const items = (data?.products ?? []).filter(
    (p) => !filter || `${p.name} ${p.sku} ${p.where.map((w) => w.name).join(" ")}`.toLowerCase().includes(filter.toLowerCase()),
  );

  return (
    <div className="page">
      <PageHead
        title={t("Stock")}
        sub={
          data && (
            <>
              {t(k?.items === 1 ? "{n} item" : "{n} items", { n: k?.items ?? 0 })} · {t("total value")} {amount(k?.value, cur)}
              <Stale stale={stale} loading={loading} />
            </>
          )
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {data?.can_rent && (
          <button type="button" className="btn btn-big" onClick={() => setDoing({ kind: "rental" })}>
            <Icon name="key" size={16} />
            {t("Property")}
          </button>
        )}
        {data?.can_buy && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setDoing({ kind: "buy" })}>
            <Icon name="cart" size={17} />
            {t("Buy stock")}
          </button>
        )}
      </PageHead>

      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data && k && (
        <>
          <div className="kpis kpis-4">
            <Kpi icon="box" label={t("Items")} value={String(k.items)} note={t("In stock list")} />
            <Kpi icon="warn" label={t("Below minimum")} value={String(k.low)} unit={t("items")} note={k.low ? t("Needs buying") : t("All good")} tone={k.low ? "bad" : "good"} />
            <Kpi icon="cash" label={t("Stock value")} value={shortAmount(k.value)} unit={cur} note={t("At average cost")} tip={amount(k.value, cur)} />
            <Kpi icon="history" label={t("Last purchase")} value={k.last_purchase ? day(k.last_purchase) : "—"} note={t("Most recent restock")} />
          </div>

          {data.waiting.length > 0 && (
            <section className="card card-warm">
              <div className="card-head">
                <h2>{t("Waiting in {place}", { place: data.waiting[0].place })}</h2>
                <span className="muted small">{t("Just bought — move them where they belong")}</span>
              </div>
              <div className="waiting">
                {data.waiting.map((w) => (
                  <div className="waiting-item" key={`${w.id}-${w.place_id}`}>
                    <b>{w.name}</b>
                    <span className="muted">
                      {amount(w.quantity)} {w.unit}
                    </span>
                    <button type="button" className="btn btn-sm" onClick={() => setDoing({ kind: "move", product: w.id, from: w.place_id })} disabled={!data.can_move}>
                      <Icon name="arrow" size={14} />
                      {t("Move")}
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}

          <div className="grid">
            <Card className="span-8" title={t("Your current stock")} extra={<SearchBox value={filter} onSearch={setFilter} placeholder={t("Search item, SKU, place…")} />}>
              {items.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{t("Item")}</th>
                        <th className="num" data-tip={t("Quantity of preference")}>
                          {t("In stock")} (QoP)
                        </th>
                        <th>{t("Where")}</th>
                        <th className="num">{t("Cost")}</th>
                        <th className="num">{t("Sells at")}</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {items.slice(0, shown).map((p) => (
                        <tr key={p.id}>
                          <td>
                            <b>{p.name}</b>
                            {p.description && (
                              <span className="desc-mark" data-tip={p.description.slice(0, 200)}>
                                <Icon name="note" size={13} />
                              </span>
                            )}
                            <div className="mono muted small">{p.sku}</div>
                          </td>
                          <td className="num">
                            {amount(p.quantity)}
                            {p.low && (
                              <span className="status status-bad low-pill">
                                <i />
                                {t("Low")}
                              </span>
                            )}
                          </td>
                          <td>
                            <div className="places" data-tip={p.where.map((w) => `${w.name}: ${amount(w.quantity)}`).join(" · ")}>
                              {p.where.length ? (
                                p.where.slice(0, 3).map((w) => (
                                  <span key={w.name} className={`place${w.bulk ? " place-bulk" : ""}`}>
                                    {w.name} <b>{amount(w.quantity)}</b>
                                  </span>
                                ))
                              ) : (
                                <span className="muted">—</span>
                              )}
                              {p.where.length > 3 && <span className="muted small">+{p.where.length - 3} {t("more")}</span>}
                            </div>
                          </td>
                          <td className="num">{amount(p.cost)}</td>
                          <td className="num">{amount(p.price)}</td>
                          <td className="row-actions" data-chat-find={p.sku} data-chat-about={`${t("Product")} ${p.name} (${p.sku}) — ${amount(p.quantity)} ${t("in stock")}`}>
                            <button type="button" disabled data-menu-state data-menu-label={`${t("Status")}: ${p.low ? t("Low") : t("OK")}`}>
                              <Icon name={p.low ? "warn" : "check"} size={17} />
                            </button>
                            {!data.admin && (
                              <button type="button" disabled data-menu-state data-menu-label={`${t("Minimum")}: ${amount(p.min_level)}`}>
                                <Icon name="warn" size={17} />
                              </button>
                            )}
                            <button type="button" onClick={() => setDoing({ kind: "describe", product: p })} data-menu-label={t("Description")}>
                              <Icon name="note" size={17} />
                            </button>
                            <button type="button" onClick={() => setDoing({ kind: "history", product: p })} data-menu-label={t("History")}>
                              <Icon name="history" size={17} />
                            </button>
                            {data.can_move && p.quantity > 0 && (
                              <button type="button" onClick={() => setDoing({ kind: "move", product: p.id })} data-menu-label={t("Move")}>
                                <Icon name="arrow" size={17} />
                              </button>
                            )}
                            {data.can_buy && (
                              <button type="button" onClick={() => setDoing({ kind: "buy", refill: p.id })} data-menu-label={t("Buy")}>
                                <Icon name="cart" size={17} />
                              </button>
                            )}
                            {data.admin && (
                              <>
                                <button type="button" onClick={() => setDoing({ kind: "price", product: p })} data-menu-label={t("Price")}>
                                  <Icon name="cash" size={17} />
                                </button>
                                <button type="button" onClick={() => setDoing({ kind: "minimum", product: p })} data-menu-label={`${t("Minimum")}: ${amount(p.min_level)}`}>
                                  <Icon name="warn" size={17} />
                                </button>
                              </>
                            )}
                            {p.deletable && (
                              <button type="button" className="danger" onClick={() => setDoing({ kind: "delete", product: p })} data-menu-label={t("Delete")}>
                                <Icon name="trash" size={17} />
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="empty">{filter ? t("No item matches.") : t("No products yet.")}</p>
              )}
            </Card>

            <Card className="span-4" title={t("Recent stock movements")}>
              {data.movements.length ? (
                data.movements.slice(0, shown).map((m, i) => (
                  <div className="list-item" key={i}>
                    <span className={`move-badge ${m.quantity < 0 ? "out" : "in"}`}>{m.quantity < 0 ? "−" : "+"}</span>
                    <div className="list-meta">
                      <div>{m.name}</div>
                      <div>
                        {t(
                          m.kind === "sale" ? "Sale" : m.kind === "purchase" ? "Purchase" : m.kind === "audit" ? "Audit" : m.kind === "used" ? "Used to make" : m.kind === "made" ? "Made"
                            : m.kind === "sale_return" ? "Returned by a customer" : m.kind === "purchase_return" ? "Sent back to the supplier" : "Opening stock",
                        )} · {day(m.date)}
                        {m.total ? ` · ${amount(m.total, cur)}` : ""}
                      </div>
                    </div>
                    <b className={m.quantity < 0 ? "tone-bad" : "tone-good"}>
                      {m.quantity > 0 ? "+" : ""}
                      {amount(m.quantity)}
                    </b>
                  </div>
                ))
              ) : (
                <p className="hint">{t("Nothing yet.")}</p>
              )}
            </Card>

            {(items.length > shown || data.movements.length > shown) && (
              <div className="span-12 more-row">
                <button type="button" className="btn" onClick={() => setShown((n) => n + 10)}>
                  <Icon name="arrow_down" size={15} />
                  {t("Show 10 more")}
                </button>
              </div>
            )}

            <Card
              className="span-8"
              title={t("Locations")}
              extra={
                <>
                  <button type="button" className="btn btn-sm" onClick={() => setDoing({ kind: "labels" })} data-tip={t("Stickers with every location’s name, to print")}>
                    <Icon name="print" size={15} />
                    {t("Print labels")}
                  </button>
                  {data.locations_total > 10 && <SearchBox value={where} onSearch={setWhere} placeholder={t("Search locations…")} />}
                  {data.can_place && (
                    <button type="button" className="btn btn-sm" onClick={() => setDoing({ kind: "location" })}>
                      <Icon name="plus" size={15} />
                      {t("Add location")}
                    </button>
                  )}
                </>
              }
            >
              <p className="hint loc-hint">
                {t("Name them the way your shop is laid out. Bought stock arrives in {place}; an order takes from the location with the fewest first.", {
                  place: data.locations.find((l) => l.bulk)?.name ?? t("Main store"),
                })}
              </p>
              <div className="loc-grid">
                {data.locations.map((l) => (
                  <div key={l.name} className={`loc${l.bulk ? " loc-bulk" : ""}`}>
                    <span className="loc-icon">
                      <Icon name="box" size={18} />
                    </span>
                    <div className="loc-meta">
                      <b>{l.name}</b>
                      <div className="muted small">
                        {l.items
                          ? `${t(l.products === 1 ? "{n} product" : "{n} products", { n: l.products })} · ${t(l.items === 1 ? "{n} item" : "{n} items", { n: amount(l.items) })}`
                          : t("Empty")}
                        {l.bulk ? ` · ${t("where purchases arrive")}` : ""}
                      </div>
                    </div>
                    {data.can_place && !l.bulk && (
                      <div className="row-actions">
                        <button type="button" onClick={() => setDoing({ kind: "locrename", location: l })} data-menu-label={t("Rename")}>
                          <Icon name="edit" size={16} />
                        </button>
                        {!l.items && (
                          <button type="button" className="danger" onClick={() => setDoing({ kind: "locremove", location: l })} data-menu-label={t("Remove")}>
                            <Icon name="trash" size={16} />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              {data.locations_found > data.locations.length && (
                <p className="hint">{t("Showing {shown} of {total} locations. Search to find the others.", { shown: data.locations.length, total: data.locations_found })}</p>
              )}
            </Card>

            <Card className="span-4" title={t("Recent moves")} extra={<span className="muted small">{t("Between locations")}</span>}>
              {data.moves.length ? (
                data.moves.map((m, i) => (
                  <div className="list-item" key={i}>
                    <span className="move-badge move">
                      <Icon name="arrow" size={16} />
                    </span>
                    <div className="list-meta">
                      <div>{m.name}</div>
                      <div>
                        {m.from} → {m.to}
                      </div>
                    </div>
                    <b>{amount(m.quantity)}</b>
                  </div>
                ))
              ) : (
                <p className="hint">{t("Nothing moved yet.")}</p>
              )}
            </Card>

            <Card className="span-12" title={t("Purchases")} extra={<SearchBox value={q} onSearch={setQ} placeholder={t("Search purchase #, item, SKU, notes…")} />}>
              {data.purchases.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{t("Date")}</th>
                        <th>{t("Purchase #")}</th>
                        <th>{t("Item")}</th>
                        <th className="num">{t("Quantity")}</th>
                        <th className="num">{t("Cost per item")}</th>
                        <th className="num">
                          {t("Total")} ({cur})
                        </th>
                        <th>{t("Notes")}</th>
                        <th>{t("Recorded by")}</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {data.purchases.map((p) => (
                        <tr key={p.id}>
                          <td className="nowrap">{day(p.date)}</td>
                          <td className="mono">{p.number}</td>
                          <td className="strong">
                            {p.name}
                            {p.description && (
                              <span className="desc-mark" data-tip={p.description.slice(0, 200)}>
                                <Icon name="note" size={13} />
                              </span>
                            )}
                          </td>
                          <td className="num">
                            {amount(p.quantity)}
                            {p.returned ? <div className="small tone-bad">{t("{n} sent back", { n: amount(p.returned) })}</div> : null}
                          </td>
                          <td className="num">{amount(p.cost)}</td>
                          <td className="num strong">{amount(p.total)}</td>
                          <td className="muted ellipsis">{p.notes}</td>
                          <td className="nowrap">{p.by}</td>
                          <td className="row-actions" data-chat-find={p.number || p.sku} data-chat-q="1" data-chat-about={`${t("Purchase")} ${p.number || ""} — ${p.name} × ${amount(p.quantity)} — ${amount(p.total)} ${cur}`}>
                            {data.admin && <SeenEye kind="purchase" id={p.id} seen={p.seen} canTick onChange={refreshMe} />}
                            <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "codes", purchase: p })} data-tip={t("Product codes")} aria-label={t("Product codes")}>
                              <Icon name="qr" size={17} />
                            </button>
                            {(data.can_photo || p.photos.length > 0) && (
                              <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "photos", purchase: p })} data-tip={t("Photos")} aria-label={t("Photos")}>
                                <Icon name="camera" size={17} />
                                {p.photos.length > 0 && <span className="icon-count">{p.photos.length}</span>}
                              </button>
                            )}
                            {p.can_return && (
                              <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "return", purchase: p })} data-tip={t("Send back to the supplier: out of stock, money comes back")} aria-label={t("Send back…")}>
                                <Icon name="return" size={17} />
                              </button>
                            )}
                            <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "phistory", purchase: p })} data-tip={t("History")} aria-label={t("History")}>
                              <Icon name="history" size={17} />
                            </button>
                            {p.product_ref && (
                              <button
                                type="button"
                                className="icon-btn"
                                onClick={() => setDoing({ kind: "describe", product: { ref: p.product_ref as string, name: p.name, sku: p.sku, description: p.description }, purchase: p.id })}
                                aria-label={t("Description")}
                              >
                                <Icon name="note" size={17} />
                              </button>
                            )}
                            <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "proof", purchase: p })} aria-label={t("Proof")}>
                              <Icon name="proof" size={17} />
                            </button>
                            {data.admin && p.product_ref && (
                              <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "rename", product: { ref: p.product_ref as string, name: p.name, sku: p.sku } })} aria-label={t("Rename item")}>
                                <Icon name="edit" size={17} />
                              </button>
                            )}
                            {data.admin && (
                              <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "purchase", purchase: p })} data-tip={t("Edit")} aria-label={t("Edit")}>
                                <Icon name="edit" size={17} />
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="empty">{q ? t("No purchases match.") : t("No purchases yet.")}</p>
              )}
            </Card>

            <RentalsCard page={data} onChanged={reload} />
          </div>
        </>
      )}

      {data && doing?.kind === "buy" && <BuyStock page={data} refill={doing.refill} onClose={() => setDoing(null)} onSaved={done} />}
      {data && doing?.kind === "move" && <MoveStock page={data} product={doing.product} from={doing.from} onClose={() => setDoing(null)} onSaved={done} />}
      {data && doing?.kind === "price" && <SetPrice page={data} product={doing.product} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "minimum" && <SetMinimum product={doing.product} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "delete" && (
        <Confirm
          title={t("Remove {name}?", { name: doing.product.name })}
          text={t("It has no purchases or sales left, so it leaves your stock list.")}
          action={t("Remove")}
          onClose={() => setDoing(null)}
          onYes={async () => {
            const res = await act(`stock/${encodeURIComponent(doing.product.ref)}/delete`);
            if (res.ok) done();
            else setDoing(null);
          }}
        />
      )}
      {doing?.kind === "location" && <LocationModal location={null} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "locrename" && <LocationModal location={doing.location} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "locremove" && (
        <Confirm
          title={t("Remove {name}?", { name: doing.location.name })}
          text={t("It holds no stock. You can add it again later.")}
          action={t("Remove")}
          onClose={() => setDoing(null)}
          onYes={async () => {
            const res = await act("stock/locations/delete", { location_id: String(doing.location.id) });
            if (res.ok) done();
            else setDoing(null);
          }}
        />
      )}
      {data && doing?.kind === "rental" && <RentalModal page={data} item={null} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "labels" && <PrintLabels onClose={() => setDoing(null)} />}
      {data && doing?.kind === "purchase" && <EditPurchase page={data} purchase={doing.purchase} onClose={() => setDoing(null)} onSaved={done} />}
      {data && doing?.kind === "photos" && <PhotosModal purchase={doing.purchase} admin={data.can_photo} onClose={() => setDoing(null)} onChanged={reload} />}
      {doing?.kind === "codes" && <CodesModal me={me} purchase={doing.purchase} onClose={() => setDoing(null)} />}
      {doing?.kind === "history" && <History kind="product" id={doing.product.ref} title={`${doing.product.name} (${doing.product.sku})`} onClose={() => setDoing(null)} />}
      {doing?.kind === "phistory" && <History kind="purchase" id={doing.purchase.id} title={doing.purchase.number || doing.purchase.name} onClose={() => setDoing(null)} />}
      {doing?.kind === "proof" && <Proof kind="purchase" id={doing.purchase.id} title={doing.purchase.number || doing.purchase.name} onClose={() => setDoing(null)} />}
      {data && doing?.kind === "describe" && <DescriptionModal product={doing.product} purchase={doing.purchase} admin={data.admin} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "rename" && <RenameModal product={doing.product} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "return" && <ReturnPurchase purchase={doing.purchase} currency={cur} onClose={() => setDoing(null)} onSaved={done} />}

    </div>
  );
}
