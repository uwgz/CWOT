// Work reports: people fill theirs (or send photos and PDFs); administrators read them and set the forms.
import { useEffect, useRef, useState } from "react";
import { call, webAction, webFileUrl } from "../../api";
import { useCached } from "../../cache";
import { useLang } from "../../i18n";
import { ago } from "../../format";
import Icon from "../../components/Icon";
import FileViewer from "../../components/FileViewer";
import { act, Avatar, Card, Chip, Confirm, Field, Modal, PageHead, toast } from "../../components/ui";

interface FormCard {
  code: string;
  title: string;
  frequency: string;
  frequency_label: string;
  days_label: string;
  days: number[];
  everyone: boolean;
  people: number;
  active: boolean;
  questions: number;
}
interface ReportCard {
  code: string;
  name: string;
  user_id: number;
  form: string;
  period: string;
  files: number;
  sent_at: string | null;
}
interface WorkPage {
  admin: boolean;
  forms?: FormCard[];
  overview?: { form: FormCard; sent: number; expected: number; rows: { name: string; role: string; user_id: number; report: string | null; sent_at: string | null; due: boolean; done: number; of: number }[] }[];
  reports?: ReportCard[];
  people?: { id: number; name: string }[];
  mine?: { form: FormCard; due: boolean; when: string; report: string | null; sent_at: string | null }[];
  history?: ReportCard[];
}
interface Question {
  id: string;
  kind: string;
  label: string;
  required?: boolean;
  options?: string[];
}
interface FileItem {
  code: string;
  filename: string;
  size: number;
  image: boolean;
  mime: string;
}

/** "5 min ago", "3 h ago", "Yesterday", "Nov 3" — like the website. */
export const fileSize = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`);

export default function WorkReports({ owner }: { owner: string }) {
  const { t, lang } = useLang();
  const [form, setForm] = useState("");
  const [person, setPerson] = useState("");
  const q = new URLSearchParams();
  if (form) q.set("form", form);
  if (person) q.set("person", person);
  const { data, error, reload } = useCached<WorkPage>(owner, `/work-reports${q.toString() ? `?${q}` : ""}`);
  const [reading, setReading] = useState<string | null>(null);
  const [filling, setFilling] = useState<string | null>(null);
  const [building, setBuilding] = useState<string | null | undefined>(undefined);

  return (
    <>
      <PageHead title={t("Work reports")} sub={data?.admin ? t("Daily and weekly reports from everyone except administrators") : t("How the work went: what sold, problems, ideas and what customers said")}>
        {data?.admin && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setBuilding(null)}>
            <Icon name="plus" size={16} />
            {t("New report")}
          </button>
        )}
      </PageHead>
      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data?.admin && (
        <>
          {(data.overview ?? []).map((o) => (
            <Card
              key={o.form.code}
              title={t(o.form.title)}
              extra={
                <span className="muted small">
                  {t("Sent")} <b>{o.sent}</b> / {o.expected} · {t(o.form.days_label)}
                </span>
              }
            >
              {o.rows.length ? (
                <div className="table-wrap">
                  <table className="table table-tight">
                    <thead>
                      <tr>
                        <th>{t("Person")}</th>
                        <th>{o.form.frequency === "daily" ? t("Today") : t("This week")}</th>
                        <th>{o.form.frequency === "daily" ? t("Last 7 days") : t("Last 4 weeks")}</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {o.rows.map((r) => (
                        <tr key={r.user_id}>
                          <td>
                            <span className="who">
                              <Avatar name={r.name} size={32} />
                              <span>
                                <b>{r.name}</b>
                                <div className="muted small">{t(r.role)}</div>
                              </span>
                            </span>
                          </td>
                          <td>
                            {r.report ? (
                              <>
                                <span className="status status-good">
                                  <i />
                                  {t("Sent")}
                                </span>{" "}
                                <span className="muted small">{ago(r.sent_at, lang, t)}</span>
                              </>
                            ) : r.due ? (
                              <span className="status status-warn">
                                <i />
                                {t("Not yet")}
                              </span>
                            ) : (
                              <span className="status status-off">
                                <i />
                                {t("Not due")}
                              </span>
                            )}
                          </td>
                          <td>{r.of ? <><b>{r.done}</b> / {r.of}</> : "—"}</td>
                          <td className="num">
                            {r.report && (
                              <button type="button" className="btn btn-sm" onClick={() => setReading(r.report)}>
                                <Icon name="eye" size={15} />
                                {t("Read")}
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="hint">{t("Nobody fills this report: choose people in Edit.")}</p>
              )}
            </Card>
          ))}
          <div className="grid">
            <Card className="span-8" title={t("Reports sent")}>
              <div className="chips">
                <Chip look="soft" on={!form} onClick={() => setForm("")}>
                  {t("All reports")}
                </Chip>
                {(data.forms ?? []).map((f) => (
                  <Chip key={f.code} look="soft" on={form === f.code} onClick={() => setForm(f.code)}>
                    {t(f.title)}
                  </Chip>
                ))}
              </div>
              {(data.people ?? []).length > 0 && (
                <select className="input input-auto who-pick" value={person} onChange={(e) => setPerson(e.target.value)} aria-label={t("Person")}>
                  <option value="">{t("Everyone")}</option>
                  {(data.people ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              )}
              {(data.reports ?? []).length ? (
                (data.reports ?? []).map((r) => (
                  <button type="button" key={r.code} className="list-item list-button" onClick={() => setReading(r.code)}>
                    <Avatar name={r.name || "?"} />
                    <div className="list-meta">
                      <div>
                        {r.name} · {t(r.form)}
                      </div>
                      <div>
                        {r.period}
                        {r.files ? ` · ${r.files} ${t(r.files === 1 ? "file" : "files")}` : ""}
                      </div>
                    </div>
                    <span className="muted small">{ago(r.sent_at, lang, t)}</span>
                  </button>
                ))
              ) : (
                <p className="hint">{t("No reports sent yet.")}</p>
              )}
            </Card>
            <Card className="span-4" title={t("Reports to fill")}>
              {(data.forms ?? []).length ? (
                (data.forms ?? []).map((f) => (
                  <div className={`list-item${f.active ? "" : " row-dim"}`} key={f.code}>
                    <div className="list-meta">
                      <div>{t(f.title)}</div>
                      <div>
                        {t(f.frequency_label)} · {t(f.days_label)} · {f.everyone ? t("everyone") : `${f.people} ${t(f.people === 1 ? "person" : "people")}`}
                        {f.active ? "" : ` · ${t("paused")}`}
                      </div>
                    </div>
                    <button type="button" className="btn btn-sm" onClick={() => setBuilding(f.code)} data-tip={t("Questions, days and who fills it")} aria-label={t("Edit")}>
                      <Icon name="edit" size={17} />
                    </button>
                  </div>
                ))
              ) : (
                <p className="hint">{t("None yet. Make one with New report.")}</p>
              )}
              <p className="hint">{t("Everyone except administrators fills the reports chosen for them. They get an email and a notification at 10 PM in their time zone if theirs isn't sent.")}</p>
            </Card>
          </div>
        </>
      )}

      {data && !data.admin && (
        <>
          {(data.mine ?? []).length ? (
            <div className="grid">
              {(data.mine ?? []).map((m) => (
                <Card key={m.form.code} className="span-6">
                  <div className="wr-card">
                    <span className="wr-icon">
                      <Icon name="file" size={19} />
                    </span>
                    <div className="list-meta">
                      <div>{t(m.form.title)}</div>
                      <div>
                        {t(m.form.frequency_label)} · {t(m.form.days_label)} · {m.form.questions} {t(m.form.questions === 1 ? "question" : "questions")}
                      </div>
                    </div>
                    {m.report ? (
                      <span className="status status-good">
                        <i />
                        {t("Sent")}
                      </span>
                    ) : m.due ? (
                      <span className="status status-warn">
                        <i />
                        {t("To send")}
                      </span>
                    ) : (
                      <span className="status status-off">
                        <i />
                        {t("Not due today")}
                      </span>
                    )}
                  </div>
                  <p className="muted small">
                    {m.report
                      ? `${t("Sent {when}.", { when: ago(m.sent_at, lang, t) })} ${m.form.frequency === "daily" ? t("You can change it until the day is over.") : t("You can change it until the week is over.")}`
                      : m.form.frequency === "weekly"
                        ? t("Due on {day}. A reminder comes at 10 PM that day.", { day: t(m.when) })
                        : m.due
                          ? t("Due today. A reminder comes at 10 PM if it isn't sent.")
                          : t("You can still send one if you worked today.")}
                  </p>
                  <div className="btn-row">
                    <button type="button" className={`btn${m.due && !m.report ? " btn-pri" : ""}`} onClick={() => setFilling(m.form.code)}>
                      <Icon name={m.report ? "edit" : "send"} size={15} />
                      {m.report ? t("Change my report") : t("Fill in")}
                    </button>
                    {m.report && (
                      <button type="button" className="btn" onClick={() => setReading(m.report)}>
                        <Icon name="eye" size={15} />
                        {t("See it")}
                      </button>
                    )}
                  </div>
                </Card>
              ))}
            </div>
          ) : (
            <Card>
              <div className="empty-big">
                <Icon name="file" size={44} />
                <b>{t("No reports to fill")}</b>
                <p>{t("Your administrator chooses who sends daily and weekly reports. None are set for you now.")}</p>
              </div>
            </Card>
          )}
          {(data.history ?? []).length > 0 && (
            <Card title={t("Reports I sent")}>
              {(data.history ?? []).map((r) => (
                <button type="button" key={r.code} className="list-item list-button" onClick={() => setReading(r.code)}>
                  <span className="list-icon">
                    <Icon name="file" size={16} />
                  </span>
                  <div className="list-meta">
                    <div>{t(r.form)}</div>
                    <div>
                      {r.period}
                      {r.files ? ` · ${r.files} ${t(r.files === 1 ? "file" : "files")}` : ""}
                    </div>
                  </div>
                  <span className="muted small">{ago(r.sent_at, lang, t)}</span>
                </button>
              ))}
            </Card>
          )}
        </>
      )}

      {reading && (
        <ReadReport
          code={reading}
          onClose={() => setReading(null)}
          onChange={(formCode) => {
            setReading(null);
            setFilling(formCode);
          }}
          onDeleted={() => {
            setReading(null);
            reload();
          }}
        />
      )}
      {filling && (
        <FillReport
          code={filling}
          onClose={() => setFilling(null)}
          onSent={() => {
            setFilling(null);
            reload();
          }}
        />
      )}
      {building !== undefined && (
        <Builder
          code={building}
          onClose={() => setBuilding(undefined)}
          onSaved={() => {
            setBuilding(undefined);
            reload();
          }}
        />
      )}
    </>
  );
}

// ---- Reading one ----------------------------------------------------------------------------------

interface ReportView {
  code: string;
  title: string;
  form_code: string;
  name: string;
  period: string;
  sent_at: string | null;
  updated_at: string | null;
  answers: { label: string; text: string }[];
  files: FileItem[];
  can_change: boolean;
  can_delete: boolean;
}

function FileTile({ f, onOpen }: { f: FileItem; onOpen: () => void }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!f.image) return;
    let made: string | null = null;
    let alive = true;
    webFileUrl(`work-reports/file/${f.code}`).then((u) => {
      made = u;
      if (alive) setUrl(u);
      else if (u) URL.revokeObjectURL(u);
    });
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [f.code, f.image]);
  return f.image ? (
    <button type="button" className="wr-photo" onClick={onOpen} aria-label={f.filename}>
      {url ? <img src={url} alt={f.filename} /> : <Icon name="camera" size={24} />}
    </button>
  ) : (
    <button type="button" className="wr-file" onClick={onOpen}>
      <span className="wr-file-icon">
        <Icon name="file" size={20} />
      </span>
      <span>
        <b>{f.filename}</b>
        <span className="muted small block">{fileSize(f.size)}</span>
      </span>
    </button>
  );
}

function ReadReport({ code, onClose, onChange, onDeleted }: { code: string; onClose: () => void; onChange: (form: string) => void; onDeleted: () => void }) {
  const { t, lang } = useLang();
  const [r, setR] = useState<ReportView | null>(null);
  const [failed, setFailed] = useState("");
  const [open, setOpen] = useState<FileItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  useEffect(() => {
    call<ReportView>(`/work-reports/r/${code}`)
      .then(setR)
      .catch((e) => setFailed((e as Error).message));
  }, [code]);
  return (
    <>
      <Modal
        title={r ? t(r.title) : t("Work report")}
        sub={r ? `${r.name} · ${r.period}` : undefined}
        icon="file"
        wide
        onClose={onClose}
        foot={
          <>
            {r?.can_delete && (
              <button type="button" className="btn btn-danger-ghost" onClick={() => setDeleting(true)}>
                <Icon name="trash" size={15} />
                {t("Delete report")}
              </button>
            )}
            {r?.can_change && (
              <button type="button" className="btn" onClick={() => onChange(r.form_code)}>
                <Icon name="edit" size={15} />
                {t("Change")}
              </button>
            )}
            <button type="button" className="btn btn-pri" onClick={onClose}>
              {t("Close")}
            </button>
          </>
        }
      >
        {failed && <div className="alert alert-bad">{failed}</div>}
        {r && (
          <>
            <div className="wr-who">
              <Avatar name={r.name || "?"} />
              <div>
                <b>{r.name}</b>
                <span className="muted small block">
                  {r.period} · {t("sent")} {ago(r.sent_at, lang, t)}
                  {r.updated_at ? ` · ${t("changed")} ${ago(r.updated_at, lang, t)}` : ""}
                </span>
              </div>
            </div>
            {r.answers.length ? (
              r.answers.map((a, i) => (
                <section key={i} className="wr-answer">
                  <h4>{t(a.label)}</h4>
                  <p>{a.text}</p>
                </section>
              ))
            ) : (
              <p className="hint">{t("No typed answers: the report is in the files below.")}</p>
            )}
            {r.files.length > 0 && (
              <>
                <h4 className="sub-head">{t("Photos and PDFs")}</h4>
                <div className="wr-files">
                  {r.files.map((f) => (
                    <FileTile key={f.code} f={f} onOpen={() => setOpen(f)} />
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </Modal>
      {open && <FileViewer path={`work-reports/file/${open.code}`} name={open.filename} mime={open.mime} sub={fileSize(open.size)} onClose={() => setOpen(null)} />}
      {deleting && r && (
        <Confirm
          title={t("Delete this report?")}
          text={t("{name} can send it again while the period isn't over.", { name: r.name })}
          action={t("Delete")}
          onClose={() => setDeleting(false)}
          onYes={async () => {
            const res = await act(`work-reports/r/${r.code}/delete`);
            setDeleting(false);
            if (res.ok) onDeleted();
          }}
        />
      )}
    </>
  );
}

// ---- Filling one in -------------------------------------------------------------------------------

interface FillData {
  code: string;
  title: string;
  period: string;
  frequency: string;
  questions: Question[];
  answers: Record<string, unknown>;
  files: FileItem[];
  sent_at: string | null;
  max_files: number;
  max_mb: number;
  accept: string;
}

/** Photos made smaller before they are sent (at most 1600 px, JPEG), like the website. */
async function shrink(file: File): Promise<File> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || !("createImageBitmap" in window)) return file;
  try {
    const img = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(img.width, img.height));
    if (k === 1 && file.size < 800_000) return file;
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * k);
    c.height = Math.round(img.height * k);
    c.getContext("2d")?.drawImage(img, 0, 0, c.width, c.height);
    const blob = await new Promise<Blob | null>((ok) => c.toBlob(ok, "image/jpeg", 0.82));
    return blob && blob.size < file.size ? new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : file;
  } catch {
    return file;
  }
}

function FillReport({ code, onClose, onSent }: { code: string; onClose: () => void; onSent: () => void }) {
  const { t, lang } = useLang();
  const [d, setD] = useState<FillData | null>(null);
  const [failed, setFailed] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  const [files, setFiles] = useState<File[]>([]);
  const [kept, setKept] = useState<FileItem[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    call<FillData>(`/work-reports/form/${code}`)
      .then((x) => {
        setD(x);
        setKept(x.files);
        const v: Record<string, string> = {};
        const p: Record<string, string[]> = {};
        for (const q of x.questions) {
          const a = x.answers[q.id];
          if (a === undefined || a === null) continue;
          if (q.kind === "choices") p[q.id] = Array.isArray(a) ? (a as string[]) : [];
          else v[q.id] = String(a);
        }
        setValues(v);
        setPicked(p);
      })
      .catch((e) => setFailed((e as Error).message));
  }, [code]);

  const room = d ? d.max_files - kept.length : 0;
  const send = async () => {
    if (!d) return;
    setBusy(true);
    setErrors({});
    const form = new FormData();
    for (const q of d.questions) {
      if (q.kind === "choices") (picked[q.id] ?? []).forEach((o) => form.append(`q_${q.id}`, o));
      else if (values[q.id]) form.append(`q_${q.id}`, values[q.id]);
    }
    files.forEach((f) => form.append("files", f, f.name));
    const res = await webAction(`work-reports/${d.code}`, form);
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onSent();
    } else {
      setErrors(res.errors);
      if (!Object.keys(res.errors).length) toast(res.error ?? t("Something went wrong. Try again."), "bad");
    }
  };

  const removeKept = async (f: FileItem) => {
    const res = await act(`work-reports/file/${f.code}/delete`);
    if (res.ok) setKept((k) => k.filter((x) => x.code !== f.code));
  };

  return (
    <Modal
      title={d ? t(d.title) : t("Work report")}
      sub={d?.period}
      icon="send"
      wide
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={send} disabled={busy || !d}>
            <Icon name="send" size={16} />
            {busy ? t("Sending…") : d?.sent_at ? t("Save changes") : t("Send report")}
          </button>
        </>
      }
    >
      {failed && <div className="alert alert-bad">{failed}</div>}
      {d && (
        <>
          <p className="muted small">
            {t("Type your answers, or add photos or PDFs of a written report instead.")}
            {d.sent_at ? ` ${t("You sent this report {when}: what you change here replaces it.", { when: ago(d.sent_at, lang, t) })}` : ""}
          </p>
          {errors.error ? (
            <div className="alert alert-bad">{t(errors.error)}</div>
          ) : Object.keys(errors).length ? (
            <div className="alert alert-bad">{t("Some answers need a look (marked in red).")}</div>
          ) : null}
          {d.questions.map((q, i) => {
            const err = errors[`q_${q.id}`];
            return (
              <section key={q.id} className={`wr-question${err ? " bad" : ""}`}>
                <h4>
                  {i + 1}. {t(q.label)}
                  {q.required && <span className="tone-bad"> *</span>}
                </h4>
                {err && <span className="field-err">{t(err)}</span>}
                {q.kind === "text" ? (
                  <input className="input" maxLength={300} value={values[q.id] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [q.id]: e.target.value }))} />
                ) : q.kind === "long" ? (
                  <textarea className="input textarea" maxLength={3000} value={values[q.id] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [q.id]: e.target.value }))} />
                ) : q.kind === "number" ? (
                  <input className="input input-narrow" inputMode="decimal" maxLength={30} placeholder="0" value={values[q.id] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [q.id]: e.target.value }))} />
                ) : (
                  <>
                    {q.kind === "choices" && <span className="faint small">{t("Pick all that apply.")}</span>}
                    <div className="option-grid">
                      {(q.options ?? []).map((o) => {
                        const on = q.kind === "choice" ? values[q.id] === o : (picked[q.id] ?? []).includes(o);
                        return (
                          <label key={o} className={`option${on ? " on" : ""}`}>
                            <input
                              type={q.kind === "choice" ? "radio" : "checkbox"}
                              checked={on}
                              onChange={() =>
                                q.kind === "choice"
                                  ? setValues((v) => ({ ...v, [q.id]: o }))
                                  : setPicked((p) => {
                                      const now = p[q.id] ?? [];
                                      return { ...p, [q.id]: now.includes(o) ? now.filter((x) => x !== o) : [...now, o] };
                                    })
                              }
                            />
                            {t(o)}
                          </label>
                        );
                      })}
                    </div>
                  </>
                )}
              </section>
            );
          })}
          <section className="wr-question">
            <h4>
              {t("Photos or PDFs")} <span className="faint">({t("optional")})</span>
            </h4>
            <p className="muted small">{t("A photo of a handwritten report, a receipt, the shop, a PDF… Up to {n} files, {mb} MB each. With a file, the questions become optional.", { n: d.max_files, mb: d.max_mb })}</p>
            {kept.map((f) => (
              <div className="wr-kept" key={f.code}>
                <Icon name="file" size={15} />
                <span>{f.filename}</span>
                <span className="faint small">{fileSize(f.size)}</span>
                <button type="button" className="icon-btn danger" onClick={() => removeKept(f)} aria-label={t("Remove")} data-tip={t("Remove")}>
                  <Icon name="trash" size={15} />
                </button>
              </div>
            ))}
            {files.map((f, i) => (
              <div className="wr-kept new" key={`${f.name}${i}`}>
                <Icon name="upload" size={15} />
                <span>{f.name}</span>
                <span className="faint small">{fileSize(f.size)}</span>
                <button type="button" className="icon-btn" onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} aria-label={t("Remove")}>
                  <Icon name="x" size={15} />
                </button>
              </div>
            ))}
            <button type="button" className="btn btn-sm" onClick={() => input.current?.click()} disabled={files.length >= room}>
              <Icon name="plus" size={14} />
              {t("Add photos or PDFs")}
            </button>
            <input
              ref={input}
              type="file"
              multiple
              hidden
              accept={`${d.accept},image/*`}
              onChange={async (e) => {
                const chosen = [...(e.target.files ?? [])];
                e.target.value = "";
                if (files.length + chosen.length > room) {
                  toast(t("Too many files: keep the ones you need."), "bad");
                  return;
                }
                const made = await Promise.all(chosen.map(shrink));
                const big = made.filter((f) => f.size > d.max_mb * 1_000_000);
                if (big.length) toast(`${t("Too big, even made smaller:")} ${big.map((f) => f.name).join(", ")}`, "bad");
                setFiles((x) => [...x, ...made.filter((f) => f.size <= d.max_mb * 1_000_000)]);
              }}
            />
          </section>
        </>
      )}
    </Modal>
  );
}

// ---- The questions, the days and who fills it (administrators) --------------------------------------

interface BuilderData {
  code: string | null;
  title: string;
  frequency: string;
  days: number[];
  everyone: boolean;
  people: number[];
  questions: Question[];
  active: boolean;
  sent: boolean;
  staff: { id: number; name: string; role: string }[];
  weekdays: string[];
  frequencies: { key: string; label: string }[];
  kinds: { key: string; label: string }[];
  max_questions: number;
}

const rid = () => `q${Math.random().toString(36).slice(2, 8)}`;

function Builder({ code, onClose, onSaved }: { code: string | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [d, setD] = useState<BuilderData | null>(null);
  const [failed, setFailed] = useState("");
  const [title, setTitle] = useState("");
  const [frequency, setFrequency] = useState("daily");
  const [days, setDays] = useState<number[]>([]);
  const [everyone, setEveryone] = useState(true);
  const [people, setPeople] = useState<number[]>([]);
  const [qs, setQs] = useState<(Question & { optionsText: string })[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    call<BuilderData>(code ? `/work-reports/builder/${code}` : "/work-reports/builder")
      .then((x) => {
        setD(x);
        setTitle(x.title);
        setFrequency(x.frequency);
        setDays(x.days);
        setEveryone(x.everyone);
        setPeople(x.people);
        const list = x.questions.length ? x.questions : [{ id: rid(), kind: "long", label: "", required: false, options: [] }];
        setQs(list.map((q) => ({ ...q, optionsText: (q.options ?? []).join("\n") })));
      })
      .catch((e) => setFailed((e as Error).message));
  }, [code]);

  const weekly = frequency === "weekly";
  const patch = (i: number, p: Partial<Question & { optionsText: string }>) => setQs((list) => list.map((q, j) => (j === i ? { ...q, ...p } : q)));
  const move = (i: number, by: number) =>
    setQs((list) => {
      const out = [...list];
      [out[i], out[i + by]] = [out[i + by], out[i]];
      return out;
    });

  const save = async () => {
    setBusy(true);
    setError("");
    const questions = qs.map((q) => ({
      id: q.id,
      kind: q.kind,
      label: q.label,
      required: Boolean(q.required),
      options: q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean),
    }));
    const res = await act(code ? `work-reports/${code}/edit` : "work-reports/new", {
      title,
      frequency,
      days: weekly ? days.slice(-1) : days,
      who: everyone ? "everyone" : "chosen",
      people: everyone ? [] : people,
      questions: JSON.stringify(questions),
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.error ?? res.error ?? "");
  };

  return (
    <>
      <Modal
        title={code ? t("Edit report") : t("New report")}
        sub={t("The questions, the days it is due and who fills it")}
        icon="file"
        wide
        onClose={onClose}
        foot={
          <>
            {code && d && (
              <>
                <button
                  type="button"
                  className="btn"
                  onClick={async () => {
                    const res = await act(`work-reports/${code}/active`);
                    if (res.ok) onSaved();
                  }}
                >
                  <Icon name={d.active ? "x" : "history"} size={15} />
                  {d.active ? t("Pause") : t("Turn on again")}
                </button>
                <button type="button" className="btn btn-danger-ghost" onClick={() => setDeleting(true)}>
                  <Icon name="trash" size={15} />
                  {t("Delete")}
                </button>
              </>
            )}
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !d}>
              <Icon name="check" size={16} />
              {code ? t("Save") : t("Create report")}
            </button>
          </>
        }
      >
        {failed && <div className="alert alert-bad">{failed}</div>}
        {error && <div className="alert alert-bad">{t(error)}</div>}
        {d && (
          <>
            {d.sent && <p className="note-box">{t("Reports were already sent with these questions: they keep their answers when you change the wording.")}</p>}
            <Field label={t("Name")}>
              <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. Daily report")} autoFocus />
            </Field>
            <div className="field">
              <span className="field-label">{t("How often")}</span>
              <div className="option-row">
                {d.frequencies.map((f) => (
                  <label key={f.key} className={`option${frequency === f.key ? " on" : ""}`}>
                    <input type="radio" checked={frequency === f.key} onChange={() => { setFrequency(f.key); if (f.key === "weekly") setDays((x) => x.slice(-1)); }} />
                    {t(f.label)}
                  </label>
                ))}
              </div>
            </div>
            <div className="field">
              <span className="field-label">{weekly ? t("Day it is due (the reminder comes at 10 PM that day)") : t("Days it is due")}</span>
              <div className="option-row">
                {d.weekdays.map((name, i) => (
                  <label key={name} className={`option${days.includes(i) ? " on" : ""}`}>
                    <input
                      type={weekly ? "radio" : "checkbox"}
                      checked={days.includes(i)}
                      onChange={() => setDays((x) => (weekly ? [i] : x.includes(i) ? x.filter((y) => y !== i) : [...x, i].sort()))}
                    />
                    {t(name)}
                  </label>
                ))}
              </div>
            </div>
            <div className="field">
              <span className="field-label">{t("Who fills it")}</span>
              <div className="option-row">
                <label className={`option${everyone ? " on" : ""}`}>
                  <input type="radio" checked={everyone} onChange={() => setEveryone(true)} />
                  {t("Everyone except administrators")}
                </label>
                <label className={`option${!everyone ? " on" : ""}`}>
                  <input type="radio" checked={!everyone} onChange={() => setEveryone(false)} />
                  {t("The people I choose")}
                </label>
              </div>
              {!everyone &&
                (d.staff.length ? (
                  <div className="option-grid">
                    {d.staff.map((u) => (
                      <label key={u.id} className={`option${people.includes(u.id) ? " on" : ""}`}>
                        <input type="checkbox" checked={people.includes(u.id)} onChange={() => setPeople((x) => (x.includes(u.id) ? x.filter((y) => y !== u.id) : [...x, u.id]))} />
                        {u.name} <span className="muted small">· {t(u.role)}</span>
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="hint">{t("No team members who can sign in yet (administrators don't fill reports).")}</p>
                ))}
            </div>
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
                    <select className="input" value={q.kind} onChange={(e) => patch(i, { kind: e.target.value })}>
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
              </section>
            ))}
            <button
              type="button"
              className="btn btn-sm self-start"
              onClick={() => (qs.length >= d.max_questions ? toast(t("That is the most for one report."), "bad") : setQs((list) => [...list, { id: rid(), kind: "long", label: "", required: false, options: [], optionsText: "" }]))}
            >
              <Icon name="plus" size={14} />
              {t("Add question")}
            </button>
          </>
        )}
      </Modal>
      {deleting && d && (
        <Confirm
          title={t("Delete {name}?", { name: d.title })}
          text={t("Every report sent for it is deleted too. To stop it but keep the reports, use Pause.")}
          action={t("Delete")}
          onClose={() => setDeleting(false)}
          onYes={async () => {
            const res = await act(`work-reports/${code}/delete`);
            setDeleting(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}
