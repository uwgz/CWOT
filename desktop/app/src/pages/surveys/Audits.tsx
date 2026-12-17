// Audits (administrators): make audit jobs, give each to one auditor (now or later), follow them, read the findings,
// download the report, correct stock. Auditors do the jobs on the website (they can't use this app).
import { useEffect, useState, type ReactNode } from "react";
import { call, webFileUrl } from "../../api";
import { useCached } from "../../cache";
import { useLang } from "../../i18n";
import { ago, amount, shortAmount } from "../../format";
import Icon from "../../components/Icon";
import Kpi from "../../components/dashboard/Kpi";
import FileViewer, { saveFile } from "../../components/FileViewer";
import { act, Card, Confirm, Field, Modal, PageHead, Stale, toast } from "../../components/ui";

interface AuditCard {
  code: string;
  title: string;
  created_at: string | null;
  auditor: string;
  assigned: string;
  picked: boolean;
  status: "open" | "closed" | "review" | "done";
  done: number;
  total: number;
}
interface StockRow {
  id: string;
  name: string;
  sku: string;
  location: string;
  quantity: number;
  count: number | null;
  diff: number | null;
  value: number | null;
  damaged: number;
  note: string;
  corrected?: boolean;
  now?: number | null;
}
interface AuditResults {
  stock?: { rows: StockRow[]; short_value: number; extra_value: number; net_value: number; counted: number; lines: number; differences: number; found: { name: string; quantity: number | null; note?: string }[] };
  cash?: { lines: { place: string; amount: number | null }[]; counted: number | null; expected: number | null; diff: number | null };
  documents?: { rows: { id: string; kind: string; no: string; date: string; party: string; amount: number; status?: string; note?: string }[]; seen: number; missing: number; wrong: number };
  assets?: { rows: { id: string; name: string; quantity: number; count: number | null; diff: number | null; condition?: string | null; note: string }[] };
  checklist?: { rows: { id: string; text: string; answer?: string; note?: string }[]; yes: number; no: number };
  notes: string;
}
interface Audit {
  code: string;
  title: string;
  note: string;
  status: "open" | "submitted" | "closed";
  blind: boolean;
  by: string;
  created_at: string | null;
  started_at: string | null;
  saved_at: string | null;
  submitted_at: string | null;
  applied_at: string | null;
  applied_by: string;
  auditor: string;
  auditor_detail: string;
  signed: boolean;
  assigned: string;
  assigned_id: number | null;
  picked: boolean;
  auditors: Person[];
  done: number;
  total: number;
  applied: number;
  locations: string[];
  currency: string;
  results: AuditResults;
  photos: { code: string; target: string; caption: string }[];
}

const STATUS: Record<AuditCard["status"], [string, string]> = {
  open: ["In progress", "status-info"],
  closed: ["Closed", "status-off"],
  review: ["To review", "status-warn"],
  done: ["Done", "status-good"],
};
const pct = (done: number, total: number) => (total ? Math.floor((100 * done) / total) : 0); // 100% only when all are checked
const n = (v: number) => v.toLocaleString();
const codeIn = (location: string | null | undefined) => location?.split("?")[0].split("#")[0].replace(/\/$/, "").split("/").pop() ?? null;

export default function Audits({ owner, tabs, onCrumb }: { owner: string; tabs: ReactNode; onCrumb: (t: string) => void }) {
  const { t, lang } = useLang();
  const { data, stale, error, loading, reload } = useCached<{ audits: AuditCard[] }>(owner, "/audits");
  const [open, setOpen] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const list = data?.audits ?? [];
  useEffect(() => {
    if (!open) onCrumb(data ? t("{n} audits", { n: list.length }) : "");
  }, [data, list.length, open, onCrumb, t]);

  if (open)
    return (
      <AuditView
        owner={owner}
        code={open}
        onCrumb={onCrumb}
        onBack={() => {
          setOpen(null);
          reload();
        }}
      />
    );

  return (
    <div className="page">
      <PageHead
        title={t("Audits")}
        sub={
          <>
            {t("Someone you trust checks the business for you: stock, cash, receipts and how things are run")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        <button type="button" className="btn btn-pri btn-big" onClick={() => setMaking(true)}>
          <Icon name="plus" size={16} />
          {t("New audit job")}
        </button>
      </PageHead>
      {tabs}
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data &&
        (list.length ? (
          <>
            <div className="tracker-grid">
              {list.map((a) => {
                const [label, cls] = STATUS[a.status] ?? STATUS.closed;
                const p = pct(a.done, a.total);
                return (
                  <button type="button" key={a.code} className="card tracker-card" onClick={() => setOpen(a.code)}>
                    <span className="survey-top">
                      <span className="tracker-icon">
                        <Icon name="audit" size={20} />
                      </span>
                      <span className={`status ${cls}`}>
                        <i />
                        {t(label)}
                      </span>
                    </span>
                    <b>{a.title}</b>
                    <span className="muted small">
                      {ago(a.created_at, lang, t)} ·{" "}
                      {a.picked
                        ? t("picked by {name}", { name: a.auditor })
                        : a.assigned
                          ? t("for {name}, not picked yet", { name: a.assigned })
                          : t("not given to anyone yet")}
                    </span>
                    <span className="audit-progress">
                      <span className="muted small">
                        {a.done} / {a.total} {t("checked")}
                      </span>
                      <span className="muted small">{p}%</span>
                      <span className="bar-track">
                        <span className="bar-fill" style={{ width: `${p}%`, background: "var(--c-brand)" }} />
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
            <p className="hint">{t("Only administrators see audits. Each job is for one auditor: they sign in on the website, pick it and send it signed.")}</p>
          </>
        ) : (
          <Card>
            <div className="empty-big">
              <Icon name="audit" size={44} />
              <b>{t("No audits yet")}</b>
              <p>
                {t(
                  "Make an audit job for someone you trust with the Auditor role. They sign in, pick it, count the stock and cash, check receipts and answer a few questions, with photos. You see what matches your books and what doesn't.",
                )}
              </p>
              <button type="button" className="btn btn-pri" onClick={() => setMaking(true)}>
                <Icon name="plus" size={16} />
                {t("New audit job")}
              </button>
            </div>
          </Card>
        ))}
      {making && (
        <NewAudit
          onClose={() => setMaking(false)}
          onMade={(code) => {
            setMaking(false);
            reload();
            if (code) setOpen(code);
          }}
        />
      )}
    </div>
  );
}

// ---- A new audit job --------------------------------------------------------------------------------

const SECTION_ICONS: Record<string, string> = { stock: "box", cash: "wallet", documents: "file", assets: "key", checklist: "check" };
const ABOUT: Record<string, string> = {
  stock: "Count every product in the locations you choose. Compared with what Stock says, each difference valued at cost.",
  cash: "Count the cash in the till and safe, mobile money and bank balances. Compared with the cash Finance expects.",
  documents: "The latest sales and purchases (30 days): is the receipt or invoice there?",
  assets: "The items you rent out: are they all there, and in what state?",
  checklist: "Yes / no questions on how the business is run, with notes.",
};

function NewAudit({ onClose, onMade }: { onClose: () => void; onMade: (code: string | null) => void }) {
  const { t } = useLang();
  const [d, setD] = useState<{ sections: { key: string; label: string }[]; locations: { id: number; name: string; products: number }[]; checklist: string; auditors: Person[] } | null>(null);
  const [failed, setFailed] = useState("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [sections, setSections] = useState<string[]>([]);
  const [locations, setLocations] = useState<number[]>([]);
  const [blind, setBlind] = useState(true);
  const [checklist, setChecklist] = useState("");
  const [assigned, setAssigned] = useState("later");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    call<NonNullable<typeof d>>("/audits/new")
      .then((x) => {
        const fixed = { sections: x.sections ?? [], locations: x.locations ?? [], checklist: x.checklist ?? "", auditors: x.auditors ?? [] };
        setD(fixed);
        setSections(fixed.sections.map((s) => s.key));
        setLocations(fixed.locations.map((l) => l.id));
        setChecklist(fixed.checklist);
      })
      .catch((e) => setFailed((e as Error).message));
  }, []);
  const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  const make = async () => {
    setBusy(true);
    setError("");
    const res = await act("surveys/audits/new", { title, note, sections, locations, blind: blind ? "1" : "", checklist, assigned }, { quiet: true });
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onMade(codeIn(res.location));
    } else setError(res.errors.error ?? res.error ?? "");
  };

  return (
    <Modal
      title={t("New audit job")}
      sub={t("Choose what the auditor checks and who does it. Auditors see the job when they sign in.")}
      icon="audit"
      wide
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={make} disabled={busy || !d}>
            <Icon name="check" size={16} />
            {t("Make the audit job")}
          </button>
        </>
      }
    >
      {failed && <div className="alert alert-bad">{failed}</div>}
      {error && <div className="alert alert-bad">{t(error)}</div>}
      {d && (
        <>
          <Field label={t("Name of the audit")}>
            <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. Shop audit, November")} autoFocus />
          </Field>
          <Field label={t("Instructions for the auditor")}>
            <textarea className="input textarea" value={note} maxLength={600} onChange={(e) => setNote(e.target.value)} placeholder={t("e.g. Start with the store room. Ask Diane for the safe key.")} />
          </Field>
          <Field
            label={t("Who does it")}
            hint={
              d.auditors.length
                ? t("One auditor per job: only this person can pick it and do it, and they are told. Choose Later to give it to someone from the job's page.")
                : t("Nobody has the Auditor role yet. You can make the job now and give it to an auditor later (Team → access: Auditor).")
            }
          >
            <AuditorPick value={assigned} auditors={d.auditors} onChange={setAssigned} />
          </Field>
          <span className="sub-head">{t("What to check")}</span>
          {d.sections.map((s) => (
            <label key={s.key} className={`choice-row${sections.includes(s.key) ? " on" : ""}`}>
              <input type="checkbox" checked={sections.includes(s.key)} onChange={() => setSections(toggle(sections, s.key))} />
              <Icon name={SECTION_ICONS[s.key] ?? "check"} size={18} />
              <span>
                <b>{t(s.label)}</b>
                <span className="muted small">{t(ABOUT[s.key] ?? "")}</span>
              </span>
            </label>
          ))}
          {sections.includes("stock") && (
            <>
              <span className="sub-head">{t("Stock count")}</span>
              {d.locations.length ? (
                <div className="option-grid">
                  {d.locations.map((l) => (
                    <label key={l.id} className="option">
                      <input type="checkbox" checked={locations.includes(l.id)} onChange={() => setLocations(toggle(locations, l.id))} />
                      {l.name} <span className="faint small">· {t("{n} products", { n: l.products })}</span>
                    </label>
                  ))}
                </div>
              ) : (
                <p className="hint">{t("Nothing is in stock, so there is nothing to count yet. Buy stock first, or untick Stock count.")}</p>
              )}
              <label className="check">
                <input type="checkbox" checked={blind} onChange={(e) => setBlind(e.target.checked)} />
                <span>
                  <b>{t("Blind count (recommended)")}</b>{" "}
                  <span className="muted small">{t("The auditor doesn't see how many the app expects, so they really count instead of confirming a number.")}</span>
                </span>
              </label>
            </>
          )}
          {sections.includes("checklist") && (
            <Field label={t("Questions")} hint={t("One question per line. Answered yes, no or not applicable, with a note.")}>
              <textarea className="input textarea" rows={7} value={checklist} maxLength={8000} onChange={(e) => setChecklist(e.target.value)} />
            </Field>
          )}
        </>
      )}
    </Modal>
  );
}

// ---- Who does a job: one auditor, or Later (nobody can pick it yet) ------------------------------

interface Person {
  id: number;
  name: string;
}

function AuditorPick({ value, auditors, onChange }: { value: string; auditors: Person[]; onChange: (v: string) => void }) {
  const { t } = useLang();
  return (
    <select className="input" value={value} onChange={(e) => onChange(e.target.value)} aria-label={t("Who does it")}>
      <option value="later">{t("Later (nobody can pick it yet)")}</option>
      {auditors.map((u) => (
        <option key={u.id} value={String(u.id)}>
          {u.name}
        </option>
      ))}
    </select>
  );
}

// ---- One audit ----------------------------------------------------------------------------------

/** A photo the auditor took (loaded with the token); opens on top of the page. */
function Thumb({ code, photo, label, onOpen }: { code: string; photo: { code: string; caption: string }; label: string; onOpen: (path: string, caption: string) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const path = `surveys/audits/${code}/photos/${photo.code}.jpg`;
  useEffect(() => {
    let alive = true;
    let made: string | null = null;
    webFileUrl(path).then((u) => {
      made = u;
      if (alive) setUrl(u);
      else if (u) URL.revokeObjectURL(u);
    });
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [path]);
  const caption = [label, photo.caption].filter(Boolean).join(" · ");
  return (
    <button type="button" className="audit-thumb" onClick={() => onOpen(path, caption)} data-tip={caption || undefined}>
      {url ? <img src={url} alt={photo.caption} /> : <Icon name="camera" size={16} />}
    </button>
  );
}

function AuditView({ owner, code, onCrumb, onBack }: { owner: string; code: string; onCrumb: (t: string) => void; onBack: () => void }) {
  const { t, lang } = useLang();
  const { data: a, error, loading, reload } = useCached<Audit>(owner, `/audits/${code}`);
  const [asking, setAsking] = useState<null | { title: string; text: string; action: string; path: string; danger?: boolean; after?: "back" }>(null);
  const [giving, setGiving] = useState<string | null>(null);
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [viewing, setViewing] = useState<{ path: string; caption: string } | null>(null);
  const [signature, setSignature] = useState<string | null>(null);
  useEffect(() => onCrumb(a ? `${a.title} · ${a.done} / ${a.total} ${t("checked")}` : ""), [a, onCrumb, t]);
  useEffect(() => {
    if (!a?.signed) return;
    let made: string | null = null;
    webFileUrl(`surveys/audits/${a.code}/signature.png`).then((u) => {
      made = u;
      setSignature(u);
    });
    return () => {
      if (made) URL.revokeObjectURL(made);
    };
  }, [a?.signed, a?.code, a?.submitted_at]);

  const date = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(lang, { year: "numeric", month: "short", day: "numeric" }) : "");
  const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : amount(v));
  const signed = (v: number | null) =>
    v === null ? <span className="faint">—</span> : v > 0 ? <b className="tone-good">+{n(v)}</b> : v < 0 ? <b className="tone-bad">−{n(-v)}</b> : <span className="faint">0</span>;
  const moneySigned = (v: number | null) =>
    v === null ? <span className="faint">—</span> : v > 0 ? <span className="tone-good">+{amount(v)}</span> : v < 0 ? <span className="tone-bad">−{amount(-v)}</span> : <span className="faint">0</span>;
  const thumbs = (target: string, label = "") =>
    a?.photos
      .filter((p) => p.target === target)
      .map((p) => <Thumb key={p.code} code={a.code} photo={p} label={label} onOpen={(path, caption) => setViewing({ path, caption })} />);
  const run = async (path: string) => {
    const res = await act(path);
    if (res.ok) reload();
    return res;
  };

  if (!a)
    return (
      <div className="page">
        <PageHead title={t("Audit")}>
          <button type="button" className="btn" onClick={onBack}>
            <Icon name="back" size={15} />
            {t("Audits")}
          </button>
        </PageHead>
        {error ? <div className="alert alert-bad">{error}</div> : loading && <p className="muted">{t("Loading…")}</p>}
      </div>
    );

  const r = a.results;
  const st = r.stock;
  const left = st ? st.differences - a.applied : 0;
  const name = a.title.replace(/[^\w -]+/g, " ").trim() || "audit";
  const statusLine =
    a.status === "open" ? (
      <span className={`status ${a.picked ? "status-good" : "status-info"}`}>
        <i />
        {t(a.picked ? "In progress" : a.assigned_id ? "Not picked yet" : "Not given to anyone yet")}
      </span>
    ) : a.status === "submitted" ? (
      <span className="status status-warn">
        <i />
        {t("Sent by the auditor")} · {date(a.submitted_at)}
      </span>
    ) : (
      <span className="status status-bad">
        <i />
        {t("Closed: nobody can pick it or change it")}
      </span>
    );

  return (
    <div className="page">
      <PageHead title={a.title} sub={t("Made by {name} · {date}", { name: a.by || "—", date: date(a.created_at) })}>
        <button type="button" className="btn" onClick={onBack}>
          <Icon name="back" size={15} />
          {t("Audits")}
        </button>
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        <button type="button" className="btn" onClick={() => saveFile(`surveys/audits/${a.code}/report.pdf`, `${name}.pdf`, t("Saved in your Downloads folder."))}>
          <Icon name="download" size={15} />
          PDF
        </button>
        <button type="button" className="btn" onClick={() => saveFile(`surveys/audits/${a.code}/report.xlsx`, `${name}.xlsx`, t("Saved in your Downloads folder."))}>
          <Icon name="download" size={15} />
          Excel
        </button>
      </PageHead>

      <Card>
        <div className="survey-link-head">
          {statusLine}
          {a.blind && <span className="status status-off">{t("Blind count")}</span>}
          {a.assigned && <span className="status status-off">{t("For {name}", { name: a.assigned })}</span>}
          <button
            type="button"
            className="btn btn-sm btn-pri audit-assign"
            disabled={a.picked || a.status === "submitted"}
            data-tip={a.picked ? t("Picked: the job stays theirs until they send it") : a.status === "submitted" ? t("Sent: the job is locked") : undefined}
            onClick={() => setGiving(a.assigned_id ? String(a.assigned_id) : "later")}
          >
            <Icon name="people" size={14} />
            {t("Assign")}
          </button>
        </div>
        <dl className="audit-job">
          <dt className="muted">{t("Picked by")}</dt>
          <dd>
            {a.picked ? (
              <>
                <b>{a.auditor}</b>
                {a.auditor_detail ? <span className="muted"> · {a.auditor_detail}</span> : null}
                {a.started_at ? <span className="muted"> · {ago(a.started_at, lang, t)}</span> : null}
              </>
            ) : (
              <span className="muted">{t("Not picked yet")}</span>
            )}
          </dd>
          {a.saved_at && (
            <>
              <dt className="muted">{t("Last saved")}</dt>
              <dd>{ago(a.saved_at, lang, t)}</dd>
            </>
          )}
        </dl>
        <div className="btn-row survey-actions">
          <button type="button" className="btn btn-sm" onClick={() => saveFile(`surveys/audits/${a.code}/sheet.pdf`, `${name} - count sheet.pdf`, t("Saved in your Downloads folder."))}>
            <Icon name="print" size={14} />
            {t("Count sheet to print")}
          </button>
          {a.status !== "submitted" && (
            <button type="button" className="btn btn-sm" onClick={() => run(`surveys/audits/${a.code}/open`)}>
              <Icon name={a.status === "open" ? "lock" : "history"} size={14} />
              {a.status === "open" ? t("Close the job") : t("Open it again")}
            </button>
          )}
          <button
            type="button"
            className="icon-btn danger audit-delete"
            data-tip={t("Delete")}
            aria-label={t("Delete")}
            onClick={() =>
              setAsking({
                title: t("Delete {name}?", { name: a.title }),
                text: t("The audit, what the auditor entered and the photos are deleted. Stock corrections already made stay. This can't be undone."),
                action: t("Delete"),
                path: `surveys/audits/${a.code}/delete`,
                after: "back",
              })
            }
          >
            <Icon name="trash" size={16} />
          </button>
        </div>
      </Card>

      <div className="kpis">
        <Kpi icon="check" label={t("Checked")} value={`${a.done} / ${a.total}`} note={a.total > 0 ? `${pct(a.done, a.total)}%` : null} />
        {st && (
          <>
            <Kpi icon="box" label={t("Stock missing")} value={shortAmount(st.short_value)} unit={a.currency} note={t("{n} lines with a difference", { n: st.differences })} tone={st.short_value ? "bad" : "flat"} tip={t("Products counted fewer than the books said, at their average cost")} />
            <Kpi icon="box" label={t("Found extra")} value={shortAmount(st.extra_value)} unit={a.currency} note={t("At cost")} tip={t("Products counted more than the books said, at their average cost")} />
          </>
        )}
        {r.cash && (
          <Kpi
            icon="wallet"
            label={t("Cash difference")}
            value={r.cash.diff !== null ? shortAmount(r.cash.diff) : "—"}
            unit={r.cash.diff !== null ? a.currency : undefined}
            note={r.cash.counted !== null ? `${t("Counted")} ${shortAmount(r.cash.counted)}` : t("Not counted yet")}
            tone={(r.cash.diff ?? 0) < 0 ? "bad" : "flat"}
          />
        )}
        {r.documents && <Kpi icon="file" label={t("Missing receipts")} value={String(r.documents.missing)} note={t("{n} seen", { n: r.documents.seen })} tone={r.documents.missing ? "bad" : "flat"} />}
      </div>

      {st && a.status === "submitted" && st.differences > 0 && (
        <div className={`audit-apply${left <= 0 ? " done" : ""}`}>
          {left <= 0 && <Icon name="check" size={20} />}
          <div className="grow">
            {left <= 0 ? (
              <>
                <b>{t("Stock now matches the audit")}</b>
                <p className="muted small">
                  {t("Every difference is corrected: each product in Stock now has the quantity the auditor counted. Missing items were recorded as a loss; extra items were added back. Last change by {name} on {date}. Each change is in Stock under Recent stock movements, marked Audit.", {
                    name: a.applied_by || "—",
                    date: date(a.applied_at),
                  })}
                </p>
              </>
            ) : (
              <>
                <b>{a.applied ? t("{done} of {total} differences corrected", { done: a.applied, total: st.differences }) : t("Make Stock match what the auditor counted?")}</b>
                <p className="muted small">
                  {t("Decide product by product in the Decision column below (✓ corrects one, ↶ undoes it), or correct them all here. Nothing changes until you click. Missing items are recorded as a loss and extra items are added back.")}
                </p>
              </>
            )}
          </div>
          {a.applied > 0 && (
            <button
              type="button"
              className="btn btn-danger-ghost"
              onClick={() =>
                setAsking({
                  title: t("Undo all the corrections?"),
                  text: t("Every product corrected with this audit goes back to what Stock said before, and its Audit line leaves Stock. Sales and purchases made since stay. You can correct again later."),
                  action: t("Undo all"),
                  path: `surveys/audits/${a.code}/undo`,
                })
              }
            >
              <Icon name="undo" size={15} />
              {t("Undo all")}
            </button>
          )}
          {left > 0 && (
            <button
              type="button"
              className="btn btn-pri"
              onClick={() =>
                setAsking({
                  title: t("Correct stock now?"),
                  text: t("Stock is set to what was counted for the {n} products not corrected yet. Each change is recorded in Stock as an Audit line, and you can undo it here.", { n: left }),
                  action: t("Correct stock"),
                  path: `surveys/audits/${a.code}/apply`,
                  danger: false,
                })
              }
            >
              <Icon name="check_all" size={15} />
              {a.applied ? t("Correct the other {n}", { n: left }) : t("Correct stock")}
            </button>
          )}
        </div>
      )}

      {a.status === "open" && !a.picked && (
        <Card>
          <div className="empty-big">
            <Icon name="send" size={40} />
            <b>{t("Waiting for the auditor")}</b>
            <p>{t("The auditor sees this job when they sign in. Once they pick it, what they enter shows up here as they go, and you are told when they send it.")}</p>
          </div>
        </Card>
      )}

      {st && (
        <Card
          title={t("Stock count")}
          extra={
            <label className="check">
              <input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)} />
              {t("Only differences")}
            </label>
          }
        >
          {a.locations.length > 0 && <p className="hint">{a.locations.join(" · ")}</p>}
          <div className="table-wrap">
            <table className="table table-tight">
              <thead>
                <tr>
                  <th>{t("Product")}</th>
                  <th>{t("Location")}</th>
                  <th className="num">{t("Books")}</th>
                  <th className="num">{t("Counted")}</th>
                  <th className="num">{t("Difference")}</th>
                  {a.applied > 0 && (
                    <th className="num" data-tip={t("What Stock holds in this location now")}>
                      {t("In Stock now")}
                    </th>
                  )}
                  <th className="num">{t("At cost")}</th>
                  <th className="num">{t("Damaged")}</th>
                  <th>{t("Note")}</th>
                  <th />
                  <th>{t("Decision")}</th>
                </tr>
              </thead>
              <tbody>
                {st.rows
                  .filter((x) => !onlyDiff || x.diff)
                  .map((x) => (
                    <tr key={x.id} className={x.diff && x.diff < 0 && !x.corrected ? "row-short" : undefined}>
                      <td>
                        <b>{x.name}</b>
                        {x.sku && <div className="faint small mono">{x.sku}</div>}
                      </td>
                      <td className="muted">{x.location}</td>
                      <td className="num">{n(x.quantity)}</td>
                      <td className="num">{x.count !== null ? n(x.count) : "—"}</td>
                      <td className="num">{signed(x.diff)}</td>
                      {a.applied > 0 && <td className="num">{n(x.now ?? 0)}</td>}
                      <td className="num">{moneySigned(x.value)}</td>
                      <td className="num">{x.damaged || ""}</td>
                      <td className="small">{x.note}</td>
                      <td>
                        <span className="audit-thumbs">{thumbs(`stock:${x.id}`, x.name)}</span>
                      </td>
                      <td className="nowrap">
                        {!x.diff || a.status !== "submitted" ? (
                          <span className="faint">—</span>
                        ) : x.corrected ? (
                          <span className="audit-decision">
                            <span className="pill pill-good">{t("Corrected")}</span>
                            <button
                              type="button"
                              className="icon-btn"
                              data-tip={t("Undo: put Stock back to {n}", { n: n(x.quantity) })}
                              aria-label={t("Undo the correction")}
                              onClick={() =>
                                setAsking({
                                  title: t("Undo the correction of {name}?", { name: x.name }),
                                  text: t("Stock goes back to what it was before, and the Audit line leaves Stock."),
                                  action: t("Undo"),
                                  path: `surveys/audits/${a.code}/lines/${x.id}/undo`,
                                })
                              }
                            >
                              <Icon name="undo" size={15} />
                            </button>
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-sm tone-good"
                            data-tip={t("Set Stock to the {n} counted", { n: n(x.count ?? 0) })}
                            onClick={() =>
                              setAsking({
                                title: t("Correct {name}?", { name: x.name }),
                                text: t("Stock at {place} goes from {books} to the {count} counted. You can undo it later.", { place: x.location, books: n(x.quantity), count: n(x.count ?? 0) }),
                                action: t("Correct"),
                                path: `surveys/audits/${a.code}/lines/${x.id}/correct`,
                                danger: false,
                              })
                            }
                          >
                            <Icon name="check" size={14} />
                            {t("Correct")}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={a.applied > 0 ? 6 : 5}>
                    {t("Total")} · {st.counted} / {st.lines} {t("counted")}
                  </td>
                  <td className="num strong">{moneySigned(st.net_value)}</td>
                  <td colSpan={4} />
                </tr>
              </tfoot>
            </table>
          </div>
          {st.found.length > 0 && (
            <>
              <span className="sub-head">{t("Found, not on the list")}</span>
              <ul className="survey-texts">
                {st.found.map((f, i) => (
                  <li key={i}>
                    {f.name} · <b>{f.quantity ?? "—"}</b>
                    {f.note && <span className="muted"> — {f.note}</span>}
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      )}

      <div className="stack">
        {r.cash && (
          <Card title={t("Cash count")} extra={<span className="audit-thumbs">{thumbs("cash", t("Cash count"))}</span>}>
            <div className="cash-rows">
              {r.cash.lines.map((c, i) => (
                <div key={i}>
                  <span>{c.place}</span>
                  <b>{money(c.amount)}</b>
                </div>
              ))}
              <div className="strong">
                <span>{t("Counted")}</span>
                <span>{money(r.cash.counted)}</span>
              </div>
              <div className="muted">
                <span>{t("Expected (Finance)")}</span>
                <span>{r.cash.expected !== null ? money(r.cash.expected) : t("Not set in Finance")}</span>
              </div>
              {r.cash.diff !== null && (
                <div className="strong cash-diff">
                  <span>{t("Difference")}</span>
                  <span>{moneySigned(r.cash.diff)}</span>
                </div>
              )}
            </div>
          </Card>
        )}
        {r.documents && (
          <Card title={t("Receipts and invoices")} extra={<span className="muted small">{t("{a} seen · {b} missing · {c} wrong", { a: r.documents.seen, b: r.documents.missing, c: r.documents.wrong })}</span>}>
            <div className="audit-list">
              {r.documents.rows.map((d) => (
                <div key={d.id} className="audit-item">
                  <span className="faint small">{d.date}</span>
                  <b>{d.no}</b>
                  <span className="muted small grow">
                    {t(d.kind === "sale" ? "Sale" : "Purchase")} · {d.party}
                  </span>
                  <span className="nowrap">{amount(d.amount)}</span>
                  <span className={`pill ${d.status === "seen" ? "pill-good" : d.status ? "pill-warn" : ""}`}>{t({ seen: "Seen", missing: "Missing", wrong: "Wrong" }[d.status ?? ""] ?? "Not checked")}</span>
                  {d.note && <span className="muted small audit-note">{d.note}</span>}
                  <span className="audit-thumbs">{thumbs(`documents:${d.id}`, `${d.no} · ${d.party}`)}</span>
                </div>
              ))}
            </div>
          </Card>
        )}
        {r.assets && (
          <Card title={t("Items for rent")}>
            <div className="audit-list">
              {r.assets.rows.map((x) => (
                <div key={x.id} className="audit-item">
                  <b className="grow">{x.name}</b>
                  <span className="muted small">
                    {t("Books")} {x.quantity}
                  </span>
                  <span className="small">
                    {t("Counted")} <b>{x.count ?? "—"}</b>
                  </span>
                  {x.diff ? signed(x.diff) : null}
                  {x.condition && <span className="pill">{t(x.condition.charAt(0).toUpperCase() + x.condition.slice(1))}</span>}
                  {x.note && <span className="muted small audit-note">{x.note}</span>}
                  <span className="audit-thumbs">{thumbs(`assets:${x.id}`, x.name)}</span>
                </div>
              ))}
            </div>
          </Card>
        )}
        {r.checklist && (
          <Card title={t("How things are run")} extra={<span className="muted small">{t("{a} yes · {b} no", { a: r.checklist.yes, b: r.checklist.no })}</span>}>
            <div className="audit-list">
              {r.checklist.rows.map((q) => (
                <div key={q.id} className="audit-item">
                  <span className="grow">{q.text}</span>
                  <span className={`pill ${q.answer === "yes" ? "pill-good" : q.answer === "no" ? "pill-warn" : ""}`}>
                    {t({ yes: "Yes", no: "No", na: "Not applicable" }[q.answer ?? ""] ?? "Not answered")}
                  </span>
                  {q.note && <span className="muted small audit-note">{q.note}</span>}
                  <span className="audit-thumbs">{thumbs(`checklist:${q.id}`, q.text)}</span>
                </div>
              ))}
            </div>
          </Card>
        )}
        {(r.notes || a.photos.some((p) => p.target === "general")) && (
          <Card title={t("Auditor's notes")}>
            {r.notes && <p className="pre-wrap">{r.notes}</p>}
            <span className="audit-thumbs">{thumbs("general", t("Other photos"))}</span>
          </Card>
        )}
        {a.status === "submitted" && (
          <Card>
            <div className="audit-signed">
              {signature && <img src={signature} alt={t("Signature")} />}
              <div>
                <b>{a.auditor}</b>
                {a.auditor_detail && <div className="muted small">{a.auditor_detail}</div>}
                <div className="faint small">
                  {t("Signed")} {date(a.submitted_at)}
                </div>
              </div>
            </div>
          </Card>
        )}
      </div>

      {giving !== null && (
        <Modal
          title={t("Assign the job")}
          sub={t("Only this auditor can pick it and do it. They are told.")}
          icon="people"
          onClose={() => setGiving(null)}
          foot={
            <>
              <button type="button" className="btn" onClick={() => setGiving(null)}>
                {t("Cancel")}
              </button>
              <button
                type="button"
                className="btn btn-pri"
                onClick={async () => {
                  const res = await act(`surveys/audits/${a.code}/give`, { assigned: giving });
                  setGiving(null);
                  if (res.ok) reload();
                }}
              >
                <Icon name="check" size={16} />
                {t("Save")}
              </button>
            </>
          }
        >
          <Field label={t("Who does it")} hint={a.auditors.length ? undefined : t("Nobody has the Auditor role yet: add one in Team (access: Auditor).")}>
            <AuditorPick value={giving} auditors={a.auditors} onChange={setGiving} />
          </Field>
        </Modal>
      )}
      {asking && (
        <Confirm
          title={asking.title}
          text={asking.text}
          action={asking.action}
          danger={asking.danger !== false}
          onClose={() => setAsking(null)}
          onYes={async () => {
            const res = await act(asking.path);
            const after = asking.after;
            setAsking(null);
            if (!res.ok) return;
            if (after === "back") onBack();
            else reload();
          }}
        />
      )}
      {viewing && <FileViewer path={viewing.path} name={`${viewing.caption || "photo"}.jpg`} mime="image/jpeg" sub={viewing.caption} onClose={() => setViewing(null)} />}
    </div>
  );
}

