// The Employees pop-ups (the website's forms): Add / Edit, Status, Username, Time zone, sign-in details shown once.
import { useState } from "react";
import type { Credentials, EmployeeRow, EmployeesPage } from "../../api";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { act, Confirm, Field, Modal, toast, todayIso } from "../../components/ui";

// ---- Add / Edit -------------------------------------------------------------------------------------

export function EmployeeModal({ page, person, onClose, onSaved, onCreated }: {
  page: EmployeesPage;
  person: EmployeeRow | null;
  onClose: () => void;
  onSaved: () => void;
  onCreated: (c: Credentials) => void;
}) {
  const { t } = useLang();
  const editing = person !== null;
  const [v, setV] = useState({
    first_name: person?.first_name ?? "",
    last_name: person?.last_name ?? "",
    email: person?.email ?? "",
    phone: person?.phone ?? "",
    job_title: person?.job_title ?? "",
    start_date: person?.start_date ?? todayIso(),
    salary: person ? String(person.salary) : "",
    access: person?.access || "staff",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV((o) => ({ ...o, [k]: e.target.value }));
  // Their access can't be changed for yourself, or for someone with no sign-in account
  const accessLocked = editing && (!person.has_login || person.self);
  const choices = editing ? page.access_all : page.access_choices;

  const save = async () => {
    setBusy(true);
    setErrors({});
    const fields = editing
      ? Object.fromEntries(Object.entries(v).map(([k, x]) => [`edit-${k}`, x]))
      : { ...v };
    const res = await act(editing ? `employees/${encodeURIComponent(person.ref)}/edit` : "employees/new", fields);
    setBusy(false);
    if (res.ok) {
      if (res.credentials) onCreated(res.credentials);
      else onSaved();
    } else setErrors(res.errors);
  };

  return (
    <>
      <Modal
        title={editing ? t("Edit team member") : t("Add team member")}
        sub={editing ? person.name : t("They get a username and a temporary password to sign in")}
        icon={editing ? "edit" : "user_plus"}
        color="#a855f7"
        wide
        onClose={onClose}
        foot={
          <>
            {editing && page.admin && (
              <button
                type="button"
                className="btn btn-danger-ghost"
                disabled={person.self}
                data-tip={person.self ? t("You can't delete yourself.") : undefined}
                onClick={() => setDeleting(true)}
              >
                <Icon name="trash" size={16} />
                {t("Delete")}
              </button>
            )}
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
              <Icon name="check" size={16} />
              {busy ? t("Saving…") : editing ? t("Save changes") : t("Add team member")}
            </button>
          </>
        }
      >
        <div className="form-grid">
          <Field label={t("First name")} error={errors.first_name}>
            <input className="input" value={v.first_name} onChange={set("first_name")} maxLength={60} autoFocus />
          </Field>
          <Field label={t("Last name")} error={errors.last_name}>
            <input className="input" value={v.last_name} onChange={set("last_name")} maxLength={60} />
          </Field>
          <Field label={t("Email")} error={errors.email} hint={editing ? undefined : t("The sign-in details are emailed here")}>
            <input className="input" type="email" value={v.email} onChange={set("email")} maxLength={255} />
          </Field>
          <Field label={t("Phone")} error={errors.phone}>
            <input className="input" type="tel" value={v.phone} onChange={set("phone")} placeholder="+250 7xx xxx xxx" maxLength={40} />
          </Field>
          <Field label={t("Job title")} error={errors.job_title}>
            <input className="input" value={v.job_title} onChange={set("job_title")} list="cwJobs" maxLength={80} placeholder={t("e.g. Cashier")} />
          </Field>
          <Field label={t("Start date")} error={errors.start_date}>
            <input className="input" type="date" value={v.start_date} onChange={set("start_date")} />
          </Field>
          <Field
            label={`${t("Monthly salary")} (${page.currency})`}
            error={errors.salary}
            hint={editing ? t("Used for the next salary payments. Past payments don't change.") : undefined}
          >
            <input className="input" type="number" min={0} step="any" value={v.salary} onChange={set("salary")} />
          </Field>
          <Field
            label={t("Access level")}
            error={errors.access}
            hint={editing ? t("Can't be changed for yourself, or for someone with no sign-in account") : t("You can give access up to your own level")}
          >
            <select className="input" value={v.access} onChange={set("access")} disabled={accessLocked}>
              {choices.map((c) => (
                <option key={c.key} value={c.key}>
                  {t(c.label)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <datalist id="cwJobs">
          {page.job_titles.map((j) => (
            <option key={j} value={j} />
          ))}
        </datalist>
      </Modal>
      {deleting && editing && (
        <Confirm
          title={t("Delete {name}?", { name: person.name })}
          text={t(
            "Only for someone added by mistake: their sign-in account goes too. Someone who already recorded orders, payments or reports can't be deleted: set their Status to Left instead.",
          )}
          action={t("Delete")}
          onClose={() => setDeleting(false)}
          onYes={async () => {
            const res = await act(`employees/${encodeURIComponent(person.ref)}/delete`);
            setDeleting(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}

// ---- Sign-in details, shown once ------------------------------------------------------------------

export function CredentialsModal({ business, creds, onClose }: { business: string; creds: Credentials; onClose: () => void }) {
  const { t } = useLang();
  const first = creds.name.split(" ")[0];
  const text = `${t("Business")}: ${business}\n${t("Username")}: ${creds.username}\n${t("Temporary password")}: ${creds.password}`;
  const mail = creds.mail;
  return (
    <Modal
      title={t(creds.title)}
      sub={t("The password won't be shown again — {name} chooses their own when they first sign in.", { name: first })}
      icon="check"
      color="#10b981"
      onClose={onClose}
      foot={
        <>
          <button
            type="button"
            className="btn"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(text);
                toast(t("Sign-in details copied"));
              } catch {
                toast(t("Couldn't copy. Select the details and copy them yourself."), "bad");
              }
            }}
          >
            <Icon name="copy" size={16} />
            {t("Copy")}
          </button>
          <button type="button" className="btn btn-pri" onClick={onClose}>
            {t("Done")}
          </button>
        </>
      }
    >
      <div className="creds">
        <div>
          <span>{t("Business")}</span>
          <code>{business}</code>
        </div>
        <div>
          <span>{t("Username")}</span>
          <code>{creds.username}</code>
        </div>
        <div>
          <span>{t("Temporary password")}</span>
          <code>{creds.password}</code>
        </div>
        <div>
          <span>{t("Access level")}</span>
          <b>{t(creds.access)}</b>
        </div>
      </div>
      {mail && mail.sent ? (
        <div className="note-box good">
          <Icon name="send" size={16} />
          <span>{t("Emailed to {to}. Ask {name} to look in Spam if it isn't in the inbox.", { to: mail.to, name: first })}</span>
        </div>
      ) : mail && mail.to ? (
        <div className="note-box bad">
          <Icon name="warn" size={16} />
          <span>
            <b>{t("Not emailed to {to}.", { to: mail.to })}</b> {mail.reason ? t(mail.reason) : ""} {t("Copy the details and send them to {name} yourself.", { name: first })}
          </span>
        </div>
      ) : (
        <div className="note-box">{t("There's no email address to send these to — give them to {name} yourself.", { name: first })}</div>
      )}
    </Modal>
  );
}

// ---- Status, username, time zone ------------------------------------------------------------------

const STATUSES: [string, string, string][] = [
  ["active", "Active", "Works here and can sign in"],
  ["inactive", "Inactive", "Still works here (e.g. on leave) but can't sign in"],
  ["left", "Left", "No longer works here: can't sign in, off the payroll and the org chart"],
];

export function StatusModal({ person, onClose, onSaved }: { person: EmployeeRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [status, setStatus] = useState<string>(person.status_now);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act(`employees/${encodeURIComponent(person.ref)}/status`, { status });
    setBusy(false);
    if (res.ok) onSaved();
  };
  return (
    <Modal
      title={t("Team member status")}
      sub={t("Who works here and who can sign in")}
      icon="people"
      color="#0ea5e9"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || status === person.status_now}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <b>{person.name}</b>
      <div className="choice-list">
        {STATUSES.map(([key, label, text]) => {
          const off = key === "inactive" && !person.has_login;
          return (
            <label key={key} className={`choice${status === key ? " on" : ""}${off ? " off" : ""}`}>
              <input type="radio" name="status" value={key} checked={status === key} disabled={off} onChange={() => setStatus(key)} />
              <span>
                <b>{t(label)}</b>
                <small className="muted">{t(text)}</small>
              </span>
            </label>
          );
        })}
      </div>
    </Modal>
  );
}

export function UsernameModal({ person, onClose, onSaved }: { person: EmployeeRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [value, setValue] = useState(person.username);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act(`employees/${encodeURIComponent(person.ref)}/username`, { username: value });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.username ?? res.error ?? "");
  };
  return (
    <Modal
      title={t("Change username")}
      sub={t("What they type to sign in")}
      icon="user"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <form onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label={`${t("Username")} · ${person.name}`} error={error} hint={t("3–64 characters: letters, numbers, dot, dash or underscore")}>
          <input className="input mono" value={value} onChange={(e) => setValue(e.target.value)} autoFocus spellCheck={false} />
        </Field>
      </form>
    </Modal>
  );
}

export function TimezoneModal({ page, person, onClose, onSaved }: { page: EmployeesPage; person: EmployeeRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [zone, setZone] = useState(person.timezone);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act(`employees/${encodeURIComponent(person.ref)}/timezone`, { timezone: zone });
    setBusy(false);
    if (res.ok) onSaved();
  };
  return (
    <Modal
      title={t("Time zone")}
      sub={person.name}
      icon="clock"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || zone === person.timezone}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <Field label={t("Their time zone")} hint={t("Their day, and their 10 PM work-report reminder, are counted in it.")}>
        <select className="input" value={zone} onChange={(e) => setZone(e.target.value)}>
          <option value="">
            {t("Same as the business")} ({page.business_zone})
          </option>
          {page.zones.map((z) => (
            <option key={z.name} value={z.name}>
              {z.label}
            </option>
          ))}
        </select>
      </Field>
    </Modal>
  );
}
