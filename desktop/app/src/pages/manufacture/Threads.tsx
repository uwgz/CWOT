// Inputs and Outputs side by side, joined by threads from each input to the products its runs made, as on the
// website. Drag ⠿ to reorder (kept on this computer); point at a row to light its threads.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { Making } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import { Card } from "../../components/ui";

type Side = "inputs" | "outputs";
type Path = { d: string; ends: [number, number][]; on: boolean; off: boolean };

function savedOrder(side: Side): string[] {
    try {
        return JSON.parse(localStorage.getItem(`cw-threads-${side}`) || "[]");
    } catch {
        return [];
    }
}

function keepOrder(side: Side, ids: string[]) {
    try {
        localStorage.setItem(`cw-threads-${side}`, JSON.stringify(ids));
    } catch {
        /* this time only */
    }
}

function ordered<T extends { id: number }>(rows: T[], order: string[]): T[] {
    const at = (r: T) => {
        const i = order.indexOf(String(r.id));
        return i < 0 ? order.length : i;
    };
    return [...rows].sort((a, b) => at(a) - at(b));
}

export default function Threads({ making, currency }: { making: Making; currency: string }) {
    const { t } = useLang();
    const box = useRef<HTMLDivElement>(null);
    const left = useRef<HTMLElement>(null);
    const right = useRef<HTMLElement>(null);
    const [order, setOrder] = useState({ inputs: savedOrder("inputs"), outputs: savedOrder("outputs") });
    const [lit, setLit] = useState<{ side: Side; id: string } | null>(null);
    const [drag, setDrag] = useState<{ side: Side; id: string } | null>(null);
    const [paths, setPaths] = useState<Path[]>([]);
    const [size, setSize] = useState({ w: 0, h: 0 });

    const inputs = ordered(making.inputs, order.inputs);
    const outputs = ordered(making.products, order.outputs);
    const links = making.links;
    const joined = (side: Side, id: string) => {
        if (!lit) return false;
        if (lit.side === side) return lit.id === id;
        return side === "inputs" ? (links[lit.id] ?? []).includes(id) : (links[id] ?? []).includes(lit.id);
    };

    const draw = useCallback(() => {
        const b = box.current?.getBoundingClientRect(), L = left.current?.getBoundingClientRect(), R = right.current?.getBoundingClientRect();
        if (!b || !L || !R || R.left < L.right - 4) {
            setPaths([]);
            return;
        }
        setSize({ w: b.width, h: b.height });
        const x1 = L.right - b.left + 5, x2 = R.left - b.left - 5, mid = (x1 + x2) / 2;
        const rowsOf = (el: HTMLElement) => Object.fromEntries([...el.querySelectorAll<HTMLTableRowElement>("tr[data-thread-id]")].map((r) => [r.dataset.threadId!, r]));
        const ins = rowsOf(left.current!), outs = rowsOf(right.current!);
        const out: Path[] = [];
        Object.entries(outs).forEach(([pid, rr]) =>
            (links[pid] ?? []).forEach((iid) => {
                const lr = ins[iid];
                if (!lr) return;
                const a = lr.getBoundingClientRect(), z = rr.getBoundingClientRect();
                const y1 = a.top + a.height / 2 - b.top, y2 = z.top + z.height / 2 - b.top;
                const on = !!lit && ((lit.side === "inputs" && lit.id === iid) || (lit.side === "outputs" && lit.id === pid));
                out.push({ d: `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`, ends: [[x1, y1], [x2, y2]], on, off: !!lit && !on });
            }),
        );
        setPaths(out);
    }, [links, lit]);

    useLayoutEffect(draw, [draw, order, making]);
    useEffect(() => {
        const ro = new ResizeObserver(draw);
        if (box.current) ro.observe(box.current);
        return () => ro.disconnect();
    }, [draw]);

    const onMove = (e: ReactPointerEvent) => {
        const row = (e.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-thread-id]");
        if (!drag) {
            const side: Side | null = row ? (left.current?.contains(row) ? "inputs" : "outputs") : null;
            const now = row && side ? { side, id: row.dataset.threadId! } : null;
            if (now?.id !== lit?.id || now?.side !== lit?.side) setLit(now);
            return;
        }
        const el = drag.side === "inputs" ? left.current : right.current;
        if (!el) return;
        const rows = [...el.querySelectorAll<HTMLTableRowElement>("tr[data-thread-id]")].filter((r) => r.dataset.threadId !== drag.id);
        const before = rows.find((r) => {
            const b = r.getBoundingClientRect();
            return e.clientY < b.top + b.height / 2;
        });
        const ids = rows.map((r) => r.dataset.threadId!);
        ids.splice(before ? ids.indexOf(before.dataset.threadId!) : ids.length, 0, drag.id);
        if (ids.join() !== (drag.side === "inputs" ? inputs : outputs).map((r) => String(r.id)).join()) setOrder((o) => ({ ...o, [drag.side]: ids }));
    };

    const grip = (side: Side, id: number) => (
        <td
            className="thread-grip"
            aria-label={t("Drag to move")}
            onPointerDown={(e) => {
                (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
                setDrag({ side, id: String(id) });
                e.preventDefault();
            }}
        >
            ⠿
        </td>
    );
    const rowClass = (side: Side, id: number) => `${joined(side, String(id)) ? "thread-lit" : ""}${drag?.side === side && drag.id === String(id) ? " thread-drag" : ""}`;

    return (
        <div
            className="threads-box span-12"
            ref={box}
            onPointerMove={onMove}
            onPointerLeave={() => !drag && setLit(null)}
            onPointerUp={() => {
                if (!drag) return;
                keepOrder(drag.side, order[drag.side].length ? order[drag.side] : (drag.side === "inputs" ? inputs : outputs).map((r) => String(r.id)));
                setDrag(null);
            }}
        >
            <section className="threads-side threads-in" ref={left}>
                <Card title={t("Inputs")} extra={<span className="muted small">{t("What went in, against the recipes")}</span>}>
                    {inputs.length ? (
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th />
                                        <th>{t("Input")}</th>
                                        <th className="num">{t("Used")}</th>
                                        <th className="num">{t("Difference")}</th>
                                        <th className="num">
                                            {t("Cost")} ({currency})
                                        </th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {inputs.map((i) => {
                                        const over = i.extra_pct !== null && i.extra_pct > 2;
                                        return (
                                            <tr key={i.id} data-thread-id={i.id} className={rowClass("inputs", i.id)} data-tip={over ? t("More was used than the recipes say: check the recipe, or where it goes.") : undefined}>
                                                {grip("inputs", i.id)}
                                                <td className="strong">{i.name}</td>
                                                <td className="num">
                                                    {amount(i.used)} {i.unit}
                                                </td>
                                                <td className={`num strong ${over ? "tone-bad" : i.extra < 0 ? "tone-good" : "muted"}`}>
                                                    {i.extra > 0 ? "+" : ""}
                                                    {amount(i.extra)}
                                                    {i.extra_pct !== null && i.extra ? <span className="small"> ({i.extra_pct > 0 ? "+" : ""}{i.extra_pct}%)</span> : null}
                                                </td>
                                                <td className="num">{amount(i.cost)}</td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    ) : (
                        <p className="hint">{t("Nothing used in this period.")}</p>
                    )}
                </Card>
            </section>

            <section className="threads-side threads-out" ref={right}>
                <Card title={t("Outputs")} extra={<span className="muted small">{t("What came out, and what one really cost")}</span>}>
                    {outputs.length ? (
                        <div className="table-wrap">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th />
                                        <th>{t("Product")}</th>
                                        <th className="num">{t("Good")}</th>
                                        <th className="num">{t("Spoiled")}</th>
                                        <th className="num">{t("Cost of one")}</th>
                                        <th className="num">{t("Sells at")}</th>
                                        <th className="num">{t("Kept")}</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {outputs.map((r) => (
                                        <tr key={r.id} data-thread-id={r.id} className={rowClass("outputs", r.id)}>
                                            {grip("outputs", r.id)}
                                            <td>
                                                <b>{r.name}</b>
                                                <div className="muted small">{t(r.runs === 1 ? "{n} run" : "{n} runs", { n: r.runs })}</div>
                                            </td>
                                            <td className="num">{amount(r.good)}</td>
                                            <td className={`num${r.spoiled ? " tone-bad" : ""}`}>
                                                {amount(r.spoiled)}
                                                {r.spoiled ? <span className="small"> ({r.spoiled_pct}%)</span> : null}
                                            </td>
                                            <td className="num">{amount(r.unit_cost)}</td>
                                            <td className="num">{r.price ? amount(r.price) : <span className="faint" data-tip={t("No selling price yet: set it in Stock")}>—</span>}</td>
                                            <td className={`num strong ${r.margin !== null && r.margin > 0 ? "tone-good" : "tone-bad"}`}>{r.margin !== null && r.price ? `${r.margin}%` : <span className="faint">—</span>}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    ) : (
                        <p className="hint">{t("Nothing made in this period.")}</p>
                    )}
                </Card>
            </section>

            {paths.length > 0 && (
                <svg className="threads" width={size.w} height={size.h} aria-hidden="true">
                    {paths.map((p, i) => (
                        <path key={i} d={p.d} className={`thread${p.on ? " on" : p.off ? " off" : ""}`} />
                    ))}
                    {paths.flatMap((p, i) =>
                        p.ends.map(([cx, cy], j) => <circle key={`${i}-${j}`} cx={cx} cy={cy} r={4} className={`thread-dot${p.on ? " on" : p.off ? " off" : ""}`} />),
                    )}
                </svg>
            )}
        </div>
    );
}
