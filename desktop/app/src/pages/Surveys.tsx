// Surveys (managers and administrators): questions, a public link, answers added up, Excel download.
import { useEffect, useState } from "react";
import { call, webAction, type Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { ago, amount } from "../format";
import Icon from "../components/Icon";
import { saveFile } from "../components/FileViewer";
import { openExternal } from "../host";
import { act, Card, Confirm, Field, Modal, PageHead, Stale, toast } from "../components/ui";
import Audits from "./surveys/Audits";

const TAB_KEY = "cw.surveys.tab";

interface SurveyCard {
  code: string;
  title: string;
  intro: string;
  open: boolean;
  questions: number;
  answers: number;
  link: string;
  by: string;
  created_at: string | null;
}
interface Column {
  id: string;
  label: string;
  kind: string;
  units?: string[];
}
interface Question {
  id: string;
  kind: string;
  label: string;
  required?: boolean;
  options?: string[];
  columns?: Column[];
}
type Stat = { count: number; min: number; max: number; avg: number; sum: number } | null;
interface SummaryItem {
  id: string;
  kind: string;
  label: string;
  answered: number;
  latest?: { at: string | null; text: string }[];
  stats?: Stat;
  options?: { label: string; count: number; pct: number; bar: number }[];
  rows?: number;
  key_label?: string | null;
  unit_label?: string | null;
  number_cols?: string[];
  groups?: { name: string; unit: string; count: number; stats: Stat[] }[];
  more_groups?: number;
}
interface Results {
  code: string;
  title: string;
  intro: string;
  open: boolean;
  link: string;
  by: string;
  questions: Question[];
  answers: number;
  last_at: string | null;
  summary: SummaryItem[];
  columns: { id: string; kind: string; label: string }[];
  recent: { id: number; number: number; at: string | null; answers: Record<string, unknown> }[];
}

const num = (v: number) => (Number.isInteger(v) ? amount(v) : v.toLocaleString(undefined, { maximumFractionDigits: 2 }));

export default function Surveys({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void }) {
  const { t, lang } = useLang();
  const owner = `${me.user.id}@${me.business.username}`;
  const { data, stale, error, loading, reload } = useCached<{ audits?: boolean; surveys: SurveyCard[] }>(owner, "/surveys");
  const [open, setOpen] = useState<string | null>(null);
  const [tab, setTabState] = useState<"surveys" | "audits">(() => {
    try {
      return localStorage.getItem(TAB_KEY) === "audits" ? "audits" : "surveys";
    } catch {
      return "surveys";
    }
  });
  const setTab = (next: "surveys" | "audits") => {
    setTabState(next);
    try {
      localStorage.setItem(TAB_KEY, next);
    } catch {
      /* this time only */
    }
  };
  // Audits are for administrators (an audit shows the stock value and cash), so managers get no tabs.
  const tabs = data?.audits ? (
    <nav className="tabs" aria-label={t("Surveys and audits")}>
      {(
        [
          ["surveys", "Surveys", "survey"],
          ["audits", "Audits", "audit"],
        ] as const
      ).map(([key, label, icon]) => (
        <button key={key} type="button" className={`tab${tab === key ? " on" : ""}`} aria-current={tab === key ? "page" : undefined} onClick={() => setTab(key)}>
          <Icon name={icon} size={16} />
          {t(label)}
        </button>
      ))}
    </nav>
  ) : null;
  const [building, setBuilding] = useState<string | null | undefined>(undefined);
  const list = data?.surveys ?? [];
  useEffect(() => {
    if (!open && tab === "surveys") onCrumb(data ? t("{n} surveys · {m} open", { n: list.length, m: list.filter((s) => s.open).length }) : "");
  }, [data, list, open, tab, onCrumb, t]);

  if (data?.audits && tab === "audits") return <Audits owner={owner} tabs={tabs} onCrumb={onCrumb} />;

  if (open) {
    return (
      <SurveyResults
        owner={owner}
        code={open}
        onCrumb={onCrumb}
        onBack={() => {
          setOpen(null);
          reload();
        }}
        onMoved={(code) => setOpen(code)}
      />
    );
  }

  return (
    <div className="page">
      <PageHead
        title={t("Surveys")}
        sub={
          <>
            {t("Questions people answer from a link on their phone")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        <button type="button" className="btn btn-pri btn-big" onClick={() => setBuilding(null)}>
          <Icon name="plus" size={16} />
          {t("New survey")}
        </button>
      </PageHead>
      {tabs}
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data &&
        (list.length ? (
          <div className="tracker-grid">
            {list.map((s) => (
              <button type="button" key={s.code} className="card tracker-card" onClick={() => setOpen(s.code)}>
                <span className="survey-top">
                  <span className="tracker-icon">
                    <Icon name="survey" size={20} />
                  </span>
                  <span className={`status ${s.open ? "status-good" : "status-off"}`}>
                    <i />
                    {s.open ? t("Open") : t("Closed")}
                  </span>
                </span>
                <b>{s.title}</b>
                {s.intro && <span className="muted small clamp-2">{s.intro}</span>}
                <span className="tracker-last">
                  <span className="muted small">
                    {t(s.questions === 1 ? "{n} question" : "{n} questions", { n: s.questions })} · {ago(s.created_at, lang, t)}
                  </span>
                  <b>{t(s.answers === 1 ? "{n} answer" : "{n} answers", { n: s.answers })}</b>
                </span>
              </button>
            ))}
          </div>
        ) : (
          <Card>
            <div className="empty-big">
              <Icon name="survey" size={44} />
              <b>{t("No surveys yet")}</b>
              <p>{t("Ask your customers or your team anything: prices seen at the market, what they think of the service … Share the link by WhatsApp; nobody needs an account.")}</p>
              <button type="button" className="btn btn-pri" onClick={() => setBuilding(null)}>
                <Icon name="plus" size={16} />
                {t("New survey")}
              </button>
            </div>
          </Card>
        ))}
      {building !== undefined && (
        <SurveyBuilder
          code={building}
          onClose={() => setBuilding(undefined)}
          onSaved={(code) => {
            setBuilding(undefined);
            reload();
            if (code) setOpen(code);
          }}
        />
      )}
    </div>
  );
}

/** The survey's code at the end of an address the website moved to (/<business>/surveys/<code>). */
const codeIn = (location: string | null | undefined) => location?.split("?")[0].split("#")[0].replace(/\/$/, "").split("/").pop() ?? null;

function SurveyResults({ owner, code, onCrumb, onBack, onMoved }: { owner: string; code: string; onCrumb: (t: string) => void; onBack: () => void; onMoved: (code: string) => void }) {
  const { t, lang } = useLang();
  const { data: r, error, loading, reload } = useCached<Results>(owner, `/surveys/${code}`);
  const [editing, setEditing] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [asking, setAsking] = useState<"" | "link" | "delete">("");
  const [removing, setRemoving] = useState<number | null>(null);
  useEffect(() => onCrumb(r ? `${r.title} · ${t(r.answers === 1 ? "{n} answer" : "{n} answers", { n: r.answers })}` : ""), [r, onCrumb, t]);

  const copy = async () => {
    if (!r) return;
    try {
      await navigator.clipboard.writeText(r.link);
      toast(t("Link copied"));
    } catch {
      toast(t("Couldn't copy. Select the link and copy it yourself."), "bad");
    }
  };
  const cell = (q: { kind: string }, v: unknown) =>
    v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length) ? (
      <span className="faint">—</span>
    ) : q.kind === "list" && Array.isArray(v) ? (
      t(v.length === 1 ? "{n} row" : "{n} rows", { n: v.length })
    ) : Array.isArray(v) ? (
      v.join(", ")
    ) : typeof v === "number" ? (
      num(v)
    ) : (
      String(v).slice(0, 80)
    );

  return (
    <div className="page">
      <PageHead title={r?.title ?? t("Survey")} sub={r ? `${t(r.questions.length === 1 ? "{n} question" : "{n} questions", { n: r.questions.length })} · ${t("made by {name}", { name: r.by || "—" })}` : undefined}>
        <button type="button" className="btn" onClick={onBack}>
          <Icon name="back" size={15} />
          {t("Surveys")}
        </button>
        <button type="button" className="btn" onClick={() => setPreviewing(true)} disabled={!r}>
          <Icon name="eye" size={15} />
          {t("Preview")}
        </button>
        <button type="button" className="btn" onClick={() => setEditing(true)} disabled={!r}>
          <Icon name="edit" size={15} />
          {t("Edit")}
        </button>
        <button type="button" className="btn" onClick={() => r && saveFile(`surveys/${r.code}/excel`, `${r.title.replace(/[^\w -]+/g, " ").trim() || "survey"}.xlsx`, t("Saved in your Downloads folder."))} disabled={!r}>
          <Icon name="download" size={15} />
          Excel
        </button>
      </PageHead>
      {error && !r && <div className="alert alert-bad">{error}</div>}
      {r && (
        <>
          <Card>
            <div className="survey-link-head">
              <span className={`status ${r.open ? "status-good" : "status-bad"}`}>
                <i />
                {r.open ? t("Open: taking answers") : t("Closed: no new answers")}
              </span>
              <span className="muted small">{t("Anyone with the link can answer, without an account.")}</span>
            </div>
            <div className="survey-link">
              <input className="input mono" readOnly value={r.link} onFocus={(e) => e.target.select()} aria-label={t("Survey link")} />
              <button type="button" className="btn btn-pri" onClick={copy}>
                <Icon name="copy" size={15} />
                {t("Copy link")}
              </button>
              <button type="button" className="btn" onClick={() => openExternal(`https://wa.me/?text=${encodeURIComponent(`${r.title}: ${r.link}`)}`)} data-tip={t("Share it on WhatsApp")}>
                <Icon name="send" size={15} />
                WhatsApp
              </button>
            </div>
            <div className="btn-row survey-actions">
              <button
                type="button"
                className="btn btn-sm"
                onClick={async () => {
                  const res = await act(`surveys/${r.code}/open`);
                  if (res.ok) reload();
                }}
              >
                <Icon name={r.open ? "lock" : "history"} size={14} />
                {r.open ? t("Close the survey") : t("Open it again")}
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setAsking("link")}>
                <Icon name="refresh" size={14} />
                {t("New link")}
              </button>
              <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => setAsking("delete")}>
                <Icon name="trash" size={14} />
                {t("Delete survey")}
              </button>
            </div>
          </Card>

          <div className="mini-kpis">
            <div>
              <span className="muted small">{t("Answers")}</span>
              <b>{r.answers}</b>
              <span className="faint small">{r.last_at ? t("Last {when}", { when: ago(r.last_at, lang, t) }) : t("None yet")}</span>
            </div>
            {r.summary
              .filter((s) => s.kind === "list")
              .map((s) => (
                <div key={s.id}>
                  <span className="muted small ellipsis">{s.label}</span>
                  <b>
                    {s.rows ?? 0} <small className="muted">{t("rows")}</small>
                  </b>
                  {s.key_label && <span className="faint small">{t("{n} different", { n: s.groups?.length ?? 0 })}</span>}
                </div>
              ))}
          </div>

          {!r.answers ? (
            <Card>
              <div className="empty-big">
                <Icon name="send" size={40} />
                <b>{t("No answers yet")}</b>
                <p>{t("Copy the link and send it by WhatsApp, SMS or email. Answers show up here as soon as people press Send.")}</p>
              </div>
            </Card>
          ) : (
            <>
              {r.summary.map((s, i) => (
                <Card key={s.id} title={`${i + 1}. ${s.label}`} extra={<span className="muted small">{t("{n} of {m} answered", { n: s.answered, m: r.answers })}</span>}>
                  {s.options ? (
                    s.options.map((o) => (
                      <div className="bar-row" key={o.label}>
                        <span className="bar-name">{o.label}</span>
                        <div className="bar-track">
                          <div className="bar-fill" style={{ width: `${o.bar}%`, background: "#3b82f6" }} />
                        </div>
                        <b className="nowrap">
                          {o.count} · {o.pct}%
                        </b>
                      </div>
                    ))
                  ) : s.kind === "number" ? (
                    s.stats ? (
                      <div className="mini-kpis">
                        {(
                          [
                            ["Lowest", s.stats.min],
                            ["Average", s.stats.avg],
                            ["Highest", s.stats.max],
                            ["Total", s.stats.sum],
                          ] as [string, number][]
                        ).map(([label, v]) => (
                          <div key={label}>
                            <span className="muted small">{t(label)}</span>
                            <b>{num(v)}</b>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="hint">{t("No numbers yet.")}</p>
                    )
                  ) : s.latest ? (
                    s.latest.length ? (
                      <>
                        <ul className="survey-texts">
                          {s.latest.map((x, j) => (
                            <li key={j}>
                              <span>{x.text}</span> <span className="faint small">{ago(x.at, lang, t)}</span>
                            </li>
                          ))}
                        </ul>
                        {s.answered > s.latest.length && <p className="hint">{t("The latest {n}; all of them are in the Excel file.", { n: s.latest.length })}</p>}
                      </>
                    ) : (
                      <p className="hint">{t("No answers yet.")}</p>
                    )
                  ) : s.kind === "list" ? (
                    s.key_label && s.groups?.length ? (
                      <>
                        <p className="hint">
                          {t("{rows} rows from {n} people, grouped by {key}", { rows: s.rows ?? 0, n: s.answered, key: s.key_label })}
                          {s.unit_label ? ` ${t("and {unit} (a price per kg is never mixed with one per bag)", { unit: s.unit_label.toLowerCase() })}` : ""}.
                        </p>
                        <div className="table-wrap survey-groups">
                          <table className="table table-tight">
                            <thead>
                              <tr>
                                <th>{s.key_label}</th>
                                {s.unit_label && <th>{s.unit_label}</th>}
                                <th className="num">{t("Times named")}</th>
                                {(s.number_cols ?? []).map((c) => [
                                  <th key={`${c}a`} className="num">
                                    {c}: {t("lowest")}
                                  </th>,
                                  <th key={`${c}b`} className="num">
                                    {t("average")}
                                  </th>,
                                  <th key={`${c}c`} className="num">
                                    {t("highest")}
                                  </th>,
                                ])}
                              </tr>
                            </thead>
                            <tbody>
                              {s.groups.map((g, j) => (
                                <tr key={j}>
                                  <td>
                                    <b>{g.name}</b>
                                  </td>
                                  {s.unit_label && <td className="muted">{g.unit || "—"}</td>}
                                  <td className="num">{g.count}</td>
                                  {g.stats.map((st, k) =>
                                    st
                                      ? [
                                          <td key={`${k}a`} className="num">
                                            {num(st.min)}
                                          </td>,
                                          <td key={`${k}b`} className="num strong">
                                            {num(st.avg)}
                                          </td>,
                                          <td key={`${k}c`} className="num">
                                            {num(st.max)}
                                          </td>,
                                        ]
                                      : [
                                          <td key={`${k}a`} className="num faint">
                                            —
                                          </td>,
                                          <td key={`${k}b`} />,
                                          <td key={`${k}c`} />,
                                        ],
                                  )}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        {(s.more_groups ?? 0) > 0 && <p className="hint">{t("The first 300; all of them are in the Excel file.")}</p>}
                      </>
                    ) : (
                      <p className="hint">{t("{n} rows. Every row is in the Excel file.", { n: s.rows ?? 0 })}</p>
                    )
                  ) : null}
                </Card>
              ))}

              <Card
                title={t("Answers, newest first")}
                extra={
                  <span className="muted small">
                    {t("{n} in all", { n: r.answers })}
                    {r.answers > r.recent.length ? ` · ${t("the latest {n} here, all in Excel", { n: r.recent.length })}` : ""}
                  </span>
                }
              >
                <div className="table-wrap">
                  <table className="table table-tight">
                    <thead>
                      <tr>
                        <th>{t("No.")}</th>
                        <th>{t("When")}</th>
                        {r.columns.map((q) => (
                          <th key={q.id}>{q.label.length > 30 ? `${q.label.slice(0, 30)}…` : q.label}</th>
                        ))}
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {r.recent.map((x) => (
                        <tr key={x.id}>
                          <td className="muted">{x.number}</td>
                          <td className="nowrap">
                            {x.at ? new Date(x.at).toLocaleDateString(lang, { month: "short", day: "numeric" }) : ""}
                            <div className="faint small">{ago(x.at, lang, t)}</div>
                          </td>
                          {r.columns.map((q) => (
                            <td key={q.id}>{cell(q, x.answers[q.id])}</td>
                          ))}
                          <td className="row-actions">
                            <button type="button" className="icon-btn danger" onClick={() => setRemoving(x.id)} aria-label={t("Delete this answer")} data-tip={t("Delete")}>
                              <Icon name="trash" size={16} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </>
          )}
        </>
      )}
      {loading && !r && <p className="muted">{t("Loading…")}</p>}

      {editing && r && (
        <SurveyBuilder
          code={r.code}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            reload();
          }}
        />
      )}
      {previewing && r && <SurveyPreview title={r.title} intro={r.intro} questions={r.questions} onClose={() => setPreviewing(false)} />}
      {asking === "link" && r && (
        <Confirm
          title={t("Make a new link?")}
          text={t("The old link stops working: people who have it can no longer answer. Answers already sent are kept.")}
          action={t("New link")}
          danger={false}
          onClose={() => setAsking("")}
          onYes={async () => {
            const res = await act(`surveys/${r.code}/new-link`);
            setAsking("");
            const moved = codeIn(res.location);
            if (res.ok && moved && moved !== r.code) onMoved(moved);
            else if (res.ok) reload();
          }}
        />
      )}
      {asking === "delete" && r && (
        <Confirm
          title={t("Delete {name}?", { name: r.title })}
          text={t("The survey and all {n} answers are deleted, and the link stops working. This can't be undone.", { n: r.answers })}
          action={t("Delete")}
          onClose={() => setAsking("")}
          onYes={async () => {
            const res = await act(`surveys/${r.code}/delete`);
            setAsking("");
            if (res.ok) onBack();
          }}
        />
      )}
      {removing !== null && r && (
        <Confirm
          title={t("Delete this answer?")}
          text={t("Use this for test answers or nonsense. It can't be undone.")}
          action={t("Delete")}
          onClose={() => setRemoving(null)}
          onYes={async () => {
            const res = await act(`surveys/${r.code}/answers/${removing}/delete`);
            setRemoving(null);
            if (res.ok) reload();
          }}
        />
      )}
    </div>
  );
}

/** What people see when they open the link (nothing can be sent from here). */
function SurveyPreview({ title, intro, questions, onClose }: { title: string; intro: string; questions: Question[]; onClose: () => void }) {
  const { t } = useLang();
  return (
    <Modal
      title={title}
      sub={t("Preview: what people see when they open the link")}
      icon="eye"
      wide
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose}>
          {t("Close")}
        </button>
      }
    >
      {intro && <p className="muted">{intro}</p>}
      {questions.map((q, i) => (
        <section key={q.id} className="wr-question">
          <h4>
            {i + 1}. {q.label}
            {q.required && <span className="tone-bad"> *</span>}
          </h4>
          {q.kind === "text" && <input className="input" disabled />}
          {q.kind === "long" && <textarea className="input textarea" disabled />}
          {q.kind === "number" && <input className="input input-narrow" disabled placeholder="0" />}
          {(q.kind === "choice" || q.kind === "choices") && (
            <div className="option-grid">
              {(q.options ?? []).map((o) => (
                <label key={o} className="option">
                  <input type={q.kind === "choice" ? "radio" : "checkbox"} disabled />
                  {o}
                </label>
              ))}
            </div>
          )}
          {q.kind === "list" && (
            <div className="survey-row-preview" style={{ gridTemplateColumns: `repeat(${(q.columns ?? []).length}, minmax(0, 1fr))` }}>
              {(q.columns ?? []).map((c) => (
                <label key={c.id} className="field">
                  <span className="field-label">{c.label}</span>
                  <input className="input" disabled placeholder={c.kind === "unit" ? (c.units ?? []).slice(0, 3).join(", ") : c.kind === "number" ? "0" : ""} />
                </label>
              ))}
              <span className="faint small">+ {t("Add a row")}</span>
            </div>
          )}
        </section>
      ))}
      <button type="button" className="btn btn-pri self-start" disabled>
        <Icon name="send" size={15} />
        {t("Send")}
      </button>
    </Modal>
  );
}

// ---- Writing the questions ----------------------------------------------------------------------

interface BuilderData {
  code: string | null;
  title: string;
  intro: string;
  questions: Question[];
  answered: boolean;
  kinds: { key: string; label: string }[];
  column_kinds: { key: string; label: string }[];
  default_units: string[];
  max_questions: number;
  max_columns: number;
}
type Draft = Omit<Question, "columns"> & { optionsText: string; columns: (Column & { unitsText: string })[] };

const rid = (p: string) => `${p}${Math.random().toString(36).slice(2, 8)}`;

function SurveyBuilder({ code, onClose, onSaved }: { code: string | null; onClose: () => void; onSaved: (code: string | null) => void }) {
  const { t } = useLang();
  const [d, setD] = useState<BuilderData | null>(null);
  const [failed, setFailed] = useState("");
  const [title, setTitle] = useState("");
  const [intro, setIntro] = useState("");
  const [qs, setQs] = useState<Draft[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    call<BuilderData>(code ? `/surveys/builder/${code}` : "/surveys/builder")
      .then((x) => {
        setD(x);
        setTitle(x.title);
        setIntro(x.intro);
        setQs(
          x.questions.map((q) => ({
            ...q,
            optionsText: (q.options ?? []).join("\n"),
            columns: (q.columns ?? []).map((c) => ({ ...c, unitsText: (c.units ?? []).join(", ") })),
          })),
        );
      })
      .catch((e) => setFailed((e as Error).message));
  }, [code]);

  const patch = (i: number, p: Partial<Draft>) => setQs((list) => list.map((q, j) => (j === i ? { ...q, ...p } : q)));
  const patchCol = (i: number, k: number, p: Partial<Draft["columns"][number]>) =>
    setQs((list) => list.map((q, j) => (j === i ? { ...q, columns: q.columns.map((c, m) => (m === k ? { ...c, ...p } : c)) } : q)));
  const move = (i: number, by: number) =>
    setQs((list) => {
      const out = [...list];
      [out[i], out[i + by]] = [out[i + by], out[i]];
      return out;
    });
  const clean = (): Question[] =>
    qs.map((q) => ({
      id: q.id,
      kind: q.kind,
      label: q.label,
      required: Boolean(q.required),
      options: q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean),
      columns: q.columns.map((c) => ({ id: c.id, label: c.label, kind: c.kind, units: c.unitsText.split(",").map((u) => u.trim()).filter(Boolean) })),
    }));

  const save = async () => {
    setBusy(true);
    setError("");
    const res = await webAction(code ? `surveys/${code}/edit` : "surveys/new", { title, intro, questions: JSON.stringify(clean()) });
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onSaved(code ? null : codeIn(res.location));
    } else setError(res.errors.error ?? res.error ?? "");
  };

  return (
    <>
      <Modal
        title={code ? t("Edit survey") : t("New survey")}
        sub={t("Write the questions, then share the link")}
        icon="survey"
        wide
        onClose={onClose}
        foot={
          <>
            <button type="button" className="btn" onClick={() => setPreviewing(true)} disabled={!d}>
              <Icon name="eye" size={15} />
              {t("Preview")}
            </button>
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !d}>
              <Icon name="check" size={16} />
              {code ? t("Save") : t("Create survey")}
            </button>
          </>
        }
      >
        {failed && <div className="alert alert-bad">{failed}</div>}
        {error && <div className="alert alert-bad">{t(error)}</div>}
        {d && (
          <>
            {d.answered && <p className="note-box">{t("People already answered: changing a question's wording keeps their answers. Removing a question hides its answers.")}</p>}
            <Field label={t("Title")}>
              <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. Market prices this week")} autoFocus />
            </Field>
            <Field label={t("Introduction (optional)")} hint={t("Shown above the questions.")}>
              <textarea className="input textarea" value={intro} maxLength={600} onChange={(e) => setIntro(e.target.value)} />
            </Field>
            {qs.map((q, i) => (
              <section key={q.id} className="wr-question">
                <div className="wr-q-head">
                  <span className="sub-head">
                    {t("Question")} {i + 1}
                  </span>
                  {i > 0 && (
                    <button type="button" className="icon-btn" onClick={() => move(i, -1)} aria-label={t("Move up")} data-tip={t("Move up")}>
                      <Icon name="arrow_up" size={15} />
                    </button>
                  )}
                  {i < qs.length - 1 && (
                    <button type="button" className="icon-btn" onClick={() => move(i, 1)} aria-label={t("Move down")} data-tip={t("Move down")}>
                      <Icon name="arrow_down" size={15} />
                    </button>
                  )}
                  {qs.length > 1 && (
                    <button type="button" className="icon-btn danger" onClick={() => setQs((list) => list.filter((_, j) => j !== i))} aria-label={t("Remove")} data-tip={t("Remove")}>
                      <Icon name="x" size={15} />
                    </button>
                  )}
                </div>
                <input className="input" maxLength={200} placeholder={t("The question")} value={q.label} onChange={(e) => patch(i, { label: e.target.value })} />
                <div className="form-grid">
                  <Field label={t("Answer")}>
                    <select
                      className="input"
                      value={q.kind}
                      onChange={(e) =>
                        patch(i, {
                          kind: e.target.value,
                          columns: e.target.value === "list" && !q.columns.length ? [{ id: rid("c"), label: t("Product"), kind: "text", unitsText: "" }, { id: rid("c"), label: t("Price"), kind: "number", unitsText: "" }] : q.columns,
                        })
                      }
                    >
                      {d.kinds.map((k) => (
                        <option key={k.key} value={k.key}>
                          {t(k.label)}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <label className="check check-low">
                    <input type="checkbox" checked={Boolean(q.required)} onChange={(e) => patch(i, { required: e.target.checked })} />
                    {t("Must be answered")}
                  </label>
                </div>
                {(q.kind === "choice" || q.kind === "choices") && (
                  <Field label={t("Choices, one per line")}>
                    <textarea className="input textarea" value={q.optionsText} onChange={(e) => patch(i, { optionsText: e.target.value })} />
                  </Field>
                )}
                {q.kind === "list" && (
                  <div className="survey-cols">
                    <span className="field-label">{t("The boxes of each row (people add as many rows as they need)")}</span>
                    {q.columns.map((c, k) => (
                      <div key={c.id} className="survey-col">
                        <input className="input" maxLength={60} value={c.label} placeholder={t("e.g. Product")} onChange={(e) => patchCol(i, k, { label: e.target.value })} />
                        <select className="input" value={c.kind} onChange={(e) => patchCol(i, k, { kind: e.target.value, unitsText: e.target.value === "unit" && !c.unitsText ? d.default_units.join(", ") : c.unitsText })}>
                          {d.column_kinds.map((ck) => (
                            <option key={ck.key} value={ck.key}>
                              {t(ck.label)}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="icon-btn danger"
                          onClick={() => setQs((list) => list.map((x, j) => (j === i ? { ...x, columns: x.columns.filter((_, m) => m !== k) } : x)))}
                          aria-label={t("Remove")}
                        >
                          <Icon name="x" size={15} />
                        </button>
                        {c.kind === "unit" && (
                          <input className="input survey-units" value={c.unitsText} onChange={(e) => patchCol(i, k, { unitsText: e.target.value })} placeholder={t("Units suggested, separated by commas")} />
                        )}
                      </div>
                    ))}
                    {q.columns.length < d.max_columns && (
                      <button
                        type="button"
                        className="btn btn-sm self-start"
                        onClick={() => setQs((list) => list.map((x, j) => (j === i ? { ...x, columns: [...x.columns, { id: rid("c"), label: "", kind: "text", unitsText: "" }] } : x)))}
                      >
                        <Icon name="plus" size={14} />
                        {t("Add a box")}
                      </button>
                    )}
                  </div>
                )}
              </section>
            ))}
            <button
              type="button"
              className="btn btn-sm self-start"
              onClick={() =>
                qs.length >= d.max_questions
                  ? toast(t("A survey can have at most {n} questions.", { n: d.max_questions }), "bad")
                  : setQs((list) => [...list, { id: rid("q"), kind: "text", label: "", required: false, optionsText: "", columns: [] }])
              }
            >
              <Icon name="plus" size={14} />
              {t("Add question")}
            </button>
          </>
        )}
      </Modal>
      {previewing && <SurveyPreview title={title || t("Survey")} intro={intro} questions={clean()} onClose={() => setPreviewing(false)} />}
    </>
  );
}
