// Documents: PDFs, pictures and text open in the app; Word and Excel are saved to the computer.
import { useEffect, useRef, useState } from "react";
import { webAction, type Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import FileViewer, { saveFile } from "../components/FileViewer";
import { act, Card, Chip, Confirm, Field, Modal, PageHead, SearchBox, Stale, toast } from "../components/ui";
import { fileSize } from "./reports/WorkReports";
import { takeFind } from "../shell/nav";
import PaymentDetails, { type Payments } from "./documents/PaymentDetails";

interface Doc {
  id: number;
  title: string;
  note: string;
  filename: string;
  size: number;
  mime: string;
  kind: string;
  visibility: string;
  visibility_label: string;
  employee_id: number | null;
  employee: string;
  uploaded_by: string;
  created_at: string | null;
  opens: boolean;
  can_change: boolean;
}
interface DocsPage {
  business: string;
  admin: boolean;
  can_upload: boolean;
  documents: Doc[];
  counts: Record<string, number>;
  choices: { key: string; label: string; hint: string }[];
  people: { id: number; name: string; job: string; role: string }[];
  accept: string;
  max_mb: number;
  payments: Payments;
}

const KIND: Record<string, [string, string]> = {
  pdf: ["file", "#ef4444"],
  image: ["camera", "#8b5cf6"],
  word: ["file", "#2563eb"],
  excel: ["chart", "#16a34a"],
  text: ["note", "#64748b"],
  file: ["file", "#64748b"],
};
const TONE: Record<string, string> = { all: "status-good", manager: "status-info", admin: "status-bad", person: "status-purple" };

export default function Documents({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void }) {
  const { t, lang } = useLang();
  const { data, stale, error, loading, reload } = useCached<DocsPage>(`${me.user.id}@${me.business.username}`, "/documents");
  const [show, setShow] = useState("");
  const [find, setFind] = useState(() => takeFind("documents"));
  const [editing, setEditing] = useState<Doc | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Doc | null>(null);
  const [viewing, setViewing] = useState<Doc | null>(null);
  const docs = data?.documents ?? [];
  useEffect(() => onCrumb(data ? t(docs.length === 1 ? "{n} you can see" : "{n} you can see", { n: docs.length }) : ""), [data, docs.length, onCrumb, t]);
  const shown = docs.filter((d) => (!show || d.visibility === show) && (!find || `${d.title} ${d.filename} ${d.note}`.toLowerCase().includes(find.toLowerCase())));
  const chips: [string, string][] = [
    ["all", "Everyone"],
    ["manager", "Managers"],
    ...(data?.admin ? ([["admin", "Administrators only"]] as [string, string][]) : []),
    ["person", "For one person"],
  ];
  const who = (d: Doc) =>
    ({
      all: t("Everyone in {name}", { name: me.business.name }),
      manager: t("Managers and administrators"),
      admin: t("Administrators only"),
      person: t("{name}, and everyone with a higher role", { name: d.employee || t("The person") }),
    })[d.visibility] ?? "";

  return (
    <div className="page">
      <PageHead
        title={t("Documentation")}
        sub={
          <>
            {t("Payment details and documents, each shared only with the people who should see it")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {data?.can_upload && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setEditing(null)}>
            <Icon name="upload" size={16} />
            {t("Upload document")}
          </button>
        )}
      </PageHead>
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data && <PaymentDetails pay={data.payments} onChanged={() => reload()} />}
      {data &&
        (docs.length ? (
          <Card
            title={t("Documents")}
            extra={find ? <SearchBox value={find} onSearch={setFind} placeholder={t("Find a document…")} /> : undefined}
          >
              <div className="chips">
                <Chip look="solid" on={!show} onClick={() => setShow("")}>
                  {t("All")} <span className="chip-count">{docs.length}</span>
                </Chip>
                {chips
                  .filter(([k]) => data.counts[k])
                  .map(([k, label]) => (
                    <Chip key={k} look="solid" on={show === k} onClick={() => setShow(k)}>
                      {t(label)} <span className="chip-count">{data.counts[k]}</span>
                    </Chip>
                  ))}
              </div>
            {shown.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>{t("Document")}</th>
                      <th>{t("Who can see it")}</th>
                      <th>{t("Uploaded")}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((d) => {
                      const [icon, color] = KIND[d.kind] ?? KIND.file;
                      return (
                        <tr key={d.id}>
                          <td>
                            <button type="button" className="doc-name" onClick={() => (d.opens ? setViewing(d) : saveFile(`documents/${d.id}/file`, d.filename, t("Saved in your Downloads folder.")))}>
                              <span className="doc-icon" style={{ background: `${color}1f`, color }}>
                                <Icon name={icon} size={18} />
                              </span>
                              <span>
                                <b>{d.title}</b>
                                <span className="muted small block ellipsis">
                                  {d.filename} · {fileSize(d.size)}
                                  {d.note ? ` · ${d.note}` : ""}
                                </span>
                              </span>
                            </button>
                          </td>
                          <td>
                            <span className={`status ${TONE[d.visibility] ?? ""}`} data-tip={who(d)}>
                              <i />
                              {d.visibility === "person" ? d.visibility_label : t(d.visibility_label)}
                            </span>
                          </td>
                          <td className="nowrap">
                            {d.uploaded_by || "—"}
                            <div className="muted small">{d.created_at ? new Date(d.created_at).toLocaleDateString(lang, { month: "short", day: "numeric", year: "numeric" }) : ""}</div>
                          </td>
                          <td className="row-actions">
                            {d.opens && (
                              <button type="button" className="icon-btn brand" onClick={() => setViewing(d)} data-tip={t("Open the file")} aria-label={t("Open")}>
                                <Icon name="eye" size={17} />
                              </button>
                            )}
                            <button type="button" className="icon-btn" onClick={() => saveFile(`documents/${d.id}/file`, d.filename, t("Saved in your Downloads folder."))} data-tip={t("Download")} aria-label={t("Download")}>
                              <Icon name="download" size={17} />
                            </button>
                            {d.can_change && (
                              <>
                                <button type="button" className="icon-btn" onClick={() => setEditing(d)} data-tip={t("Rename, or change who can see it")} aria-label={t("Edit")}>
                                  <Icon name="edit" size={17} />
                                </button>
                                <button type="button" className="icon-btn danger" onClick={() => setDeleting(d)} data-tip={t("Delete")} aria-label={t("Delete")}>
                                  <Icon name="trash" size={17} />
                                </button>
                              </>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty">{t("No documents of this kind.")}</p>
            )}
          </Card>
        ) : (
          <Card>
            <div className="empty-big">
              <Icon name="folder" size={44} />
              <b>{t("No documents yet")}</b>
              <p>{data.can_upload ? t("Upload contracts, licences, policies and other papers, and choose who can see each one.") : t("Documents shared with you will appear here.")}</p>
              {data.can_upload && (
                <button type="button" className="btn btn-pri" onClick={() => setEditing(null)}>
                  <Icon name="upload" size={16} />
                  {t("Upload document")}
                </button>
              )}
            </div>
          </Card>
        ))}
      <p className="hint">
        {t("Who sees what: Everyone — the whole team · Managers — managers and administrators · Administrators only · One person — that person and everyone with a higher role than theirs (someone without a sign-in counts as Staff). Administrators see every document.")}
      </p>

      {data && editing !== undefined && (
        <DocumentModal
          page={data}
          doc={editing}
          onClose={() => setEditing(undefined)}
          onSaved={() => {
            setEditing(undefined);
            reload();
          }}
        />
      )}
      {deleting && (
        <Confirm
          title={t("Delete {name}?", { name: deleting.title })}
          text={t("The file is removed for everyone. This can't be undone.")}
          action={t("Delete")}
          onClose={() => setDeleting(null)}
          onYes={async () => {
            const res = await act(`documents/${deleting.id}/delete`);
            setDeleting(null);
            if (res.ok) reload();
          }}
        />
      )}
      {viewing && <FileViewer path={`documents/${viewing.id}/file`} name={viewing.filename} mime={viewing.mime} sub={viewing.title} onClose={() => setViewing(null)} />}
    </div>
  );
}

function DocumentModal({ page, doc, onClose, onSaved }: { page: DocsPage; doc: Doc | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [title, setTitle] = useState(doc?.title ?? "");
  const [note, setNote] = useState(doc?.note ?? "");
  const [visibility, setVisibility] = useState(doc?.visibility ?? "all");
  const [person, setPerson] = useState(doc?.employee_id ? String(doc.employee_id) : "");
  const [file, setFile] = useState<File | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const save = async () => {
    setErrors({});
    if (!doc && file && file.size > page.max_mb * 1_000_000) {
      setErrors({ file: t("That file is too big: at most {n} MB.", { n: page.max_mb }) });
      return;
    }
    setBusy(true);
    const form = new FormData();
    form.append("title", title);
    form.append("note", note);
    form.append("visibility", visibility);
    form.append("employee_id", visibility === "person" ? person : "");
    if (!doc && file) form.append("file", file, file.name);
    const res = await webAction(doc ? `documents/${doc.id}/edit` : "documents/upload", form);
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onSaved();
    } else setErrors(Object.keys(res.errors).length ? res.errors : { title: res.error ?? t("Something went wrong. Try again.") });
  };

  return (
    <Modal
      title={doc ? t("Edit document") : t("Upload document")}
      sub={t("Up to {n} MB · PDF, pictures, Word, Excel, CSV or text", { n: page.max_mb })}
      icon="folder"
      color="#0ea5e9"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name={doc ? "check" : "upload"} size={16} />
            {busy ? (doc ? t("Saving…") : t("Uploading…")) : doc ? t("Save") : t("Upload")}
          </button>
        </>
      }
    >
      {!doc && (
        <Field label={t("File")} error={errors.file}>
          <button type="button" className="file-pick" onClick={() => input.current?.click()}>
            <Icon name="upload" size={18} />
            {file ? (
              <span>
                <b>{file.name}</b> <span className="muted small">{(file.size / 1_000_000).toFixed(1)} MB</span>
              </span>
            ) : (
              <span className="muted">{t("Choose a file…")}</span>
            )}
          </button>
          <input
            ref={input}
            type="file"
            hidden
            accept={page.accept}
            onChange={(e) => {
              const f = e.target.files?.[0] ?? null;
              e.target.value = "";
              setFile(f);
              if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
            }}
          />
        </Field>
      )}
      <Field label={t("Title")} error={errors.title}>
        <input className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. Shop lease 2026")} />
      </Field>
      <div className="field">
        <span className="field-label">{t("Who can see it")}</span>
        <div className="choice-list">
          {page.choices.map((c) => (
            <label key={c.key} className={`choice${visibility === c.key ? " on" : ""}`}>
              <input type="radio" checked={visibility === c.key} onChange={() => setVisibility(c.key)} />
              <span>
                <b>{t(c.label)}</b>
                <small className="muted">{t(c.hint)}</small>
              </span>
            </label>
          ))}
        </div>
        {errors.visibility && <span className="field-err">{t(errors.visibility)}</span>}
      </div>
      {visibility === "person" && (
        <Field label={t("For which person")} error={errors.employee_id}>
          <select className="input" value={person} onChange={(e) => setPerson(e.target.value)}>
            <option value="">{t("Choose…")}</option>
            {page.people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
                {p.job ? ` · ${p.job}` : ""} · {t(p.role)}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label={t("Note")} error={errors.note}>
        <input className="input" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} placeholder={t("e.g. Signed on 2 March, renew every year")} />
      </Field>
    </Modal>
  );
}
