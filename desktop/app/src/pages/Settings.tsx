// Settings: logo, contact, link preview, colours, time zone, clock in, currency and (administrators) owners.
import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { call, webAction, type Me } from "../api";
import { amount } from "../format";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import Logo from "../components/Logo";
import { act, Card, Confirm, Field, Modal, PageHead, Stale, toast } from "../components/ui";

type ColorKey = "bar" | "primary" | "second" | "third";
interface OwnerLink {
  code: string;
  name: string;
  email: string;
  status: string;
  personal: boolean;
  asked_at: string | null;
  decided_at: string | null;
}
/** A paid feature (Desktop app, Offline work): each runs on its own dates, from the day it was bought */
interface Feature {
  key: string;
  name: string;
  what: string;
  on: boolean;
  blocked: boolean;
  until: string | null;
  ended: string | null;
  free_now: boolean;
  free_left: boolean;
  price: string;
  needs: string | null;
}
interface SettingsPage {
  admin: boolean;
  name: string;
  username: string;
  since: string | null;
  pages: string;
  logo: boolean;
  logo_url: string | null;
  details: { contact_phone: string; contact_email: string; contact_address: string; tax_id: string };
  share: { text: string; shown: string; default: string; max: number; address: string; image: string };
  colors: Record<ColorKey, string | null>;
  color_defaults: Record<ColorKey, string>;
  dark_suggested: string[];
  any_suggested: string[];
  timezone: string;
  zones: { name: string; label: string }[];
  clock_in_required: boolean;
  manufacturing: boolean;
  /** Settings → Receipts and tax, the company's (administrators) */
  receipts?: {
    country: string;
    vat_registered: boolean;
    footer: string;
    countries: { key: string; label: string }[];
    rates: { id: number; code: string; name: string; label: string; rate: string; default: boolean }[];
  };
  /** Branches (company administrators, in the main branch) */
  branches?: { limit: number; can_add: boolean; list: { key: string; name: string; main: boolean; address: string; phone: string }[] };
  currency: { code: string; name: string; locked: boolean; confirmed_at: string | null; choices: { key: string; label: string }[] };
  owners: OwnerLink[] | null;
  /** administrators: team members who can be added as owners */
  owner_team?: { id: number; name: string; job: string }[];
  /** administrators: team members a CountWell Personal link can be for (owner: already an added owner) */
  owner_link_team?: { id: number; name: string; job: string; owner: boolean }[];
  features?: Feature[];
  /** administrators: one code per computer, each given to one person for good */
  desktop?: {
    count: number;
    left: number;
    on: boolean;
    next: { id: number; last4: string } | null;
    people: { username: string; name: string; role: string }[];
    given: { last4: string; name: string; role: string; at: string | null }[];
  } | null;
  offline?: {
    mode: boolean;
    enabled: boolean;
    lock: { by: string; since: string | null; mine: boolean } | null;
    people: { ref: string; name: string; role: string; allowed: boolean }[];
  } | null;
}

const COLOR_ROWS: [ColorKey, string, string, boolean][] = [
  ["bar", "Top bar", "The bar at the top of every page. Dark enough for white writing.", true],
  ["primary", "Main colour", "Buttons, links, the open page in the menu, the selected tab and the sales line on the dashboard. Dark enough for white writing.", true],
  ["second", "Second colour", "The marker of the open page, the counts in the menu and on the bell, the loading line and the tab underline.", false],
  ["third", "Third colour", "Selected filters, the icons of the dashboard figures, report and survey tiles, and the line under the top bar.", false],
];
const HEX = /^#[0-9a-f]{6}$/i;

export default function Settings({ me, onCrumb, refreshMe }: { me: Me; onCrumb: (text: string) => void; refreshMe: () => void }) {
  const { t, lang } = useLang();
  const owner = `${me.user.id}@${me.business.username}`;
  const { data: s, stale, error, loading, reload } = useCached<SettingsPage>(owner, "/settings");
  useEffect(() => onCrumb(s ? s.name : ""), [s, onCrumb]);
  const date = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(lang, { year: "numeric", month: "long", day: "numeric" }) : "—");
  const done = () => {
    reload();
    refreshMe();
  };

  return (
    <div className="page">
      <PageHead
        title={t("Settings")}
        sub={<Stale stale={stale} loading={loading} />}
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
      </PageHead>
      {error && !s && <div className="alert alert-bad">{error}</div>}
      {s && (
        <div className="settings-grid">
          <LogoCard s={s} onDone={done} />
          <DetailsCard s={s} since={date(s.since)} onDone={reload} />
          {s.branches && <BranchesCard b={s.branches} onDone={done} />}
          {s.receipts && <ReceiptsCard r={s.receipts} admin={s.admin} onDone={done} />}
          <ShareCard s={s} onDone={reload} />
          {s.admin && <ColorsCard s={s} me={me} onDone={done} />}
          <TimezoneCard s={s} onDone={done} />
          <ClockCard s={s} onDone={done} />
          <ManufacturingCard s={s} onDone={done} />
          {(s.features ?? []).length > 0 && <FeaturesCard s={s} />}
          {s.desktop && <DesktopCard s={s} onDone={done} />}
          {s.offline && (s.admin || s.offline.mode) && <OfflineCard s={s} onDone={done} />}
          <CurrencyCard s={s} date={date} onDone={done} />
          {s.owners && <OwnersCard s={s} date={date} onDone={reload} />}
        </div>
      )}
      {loading && !s && <p className="muted">{t("Loading…")}</p>}
    </div>
  );
}

/** "Change" at the top right of a settings part: it opens that part's pop-up */
function ChangeButton({ onClick, label, pri }: { onClick: () => void; label?: string; pri?: boolean }) {
  const { t } = useLang();
  return (
    <button type="button" className={`btn btn-sm${pri ? " btn-pri" : ""}`} onClick={onClick}>
      <Icon name={label ? "plus" : "edit"} size={14} />
      {label ?? t("Change")}
    </button>
  );
}

/** Cancel and Save at the bottom of a settings pop-up */
function SaveFoot({ onClose, onSave, busy, label, disabled }: { onClose: () => void; onSave: () => void; busy: boolean; label?: string; disabled?: boolean }) {
  const { t } = useLang();
  return (
    <>
      <button type="button" className="btn" onClick={onClose}>
        {t("Cancel")}
      </button>
      <button type="button" className="btn btn-pri" onClick={onSave} disabled={busy || disabled}>
        <Icon name="check" size={15} />
        {label ?? t("Save")}
      </button>
    </>
  );
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <div className="stat-rows">
      {rows.map(([k, v]) => (
        <div key={k}>
          <span>{k}</span>
          <b>{v}</b>
        </div>
      ))}
    </div>
  );
}

function LogoCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const upload = async () => {
    if (!file) return setErr(t("Choose a picture first."));
    const form = new FormData();
    form.append("logo", file);
    setBusy(true);
    const res = await webAction("settings/logo", form);
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      setFile(null);
      setErr("");
      setOpen(false);
      onDone();
    } else setErr(res.errors.logo_error ?? res.error ?? "");
  };
  return (
    <Card title={t("Logo")} extra={<span className={`status ${s.logo ? "status-good" : "status-off"}`}>{s.logo ? t("Your own") : t("CountWell One's")}</span>} className="settings-logo">
      <div className="logo-row">
        <div className="logo-box">{s.logo && s.logo_url ? <img src={s.logo_url} alt="" /> : <Logo size={56} />}</div>
        <p className="muted small">{t("Your logo replaces CountWell One's in the title bar, on your team's sign-in page and at the top of every report.")}</p>
      </div>
      <div className="btn-row">
        <button type="button" className="btn btn-pri" onClick={() => setOpen(true)}>
          <Icon name="upload" size={15} />
          {s.logo ? t("Change logo") : t("Upload logo")}
        </button>
        {s.logo && (
          <button type="button" className="btn btn-danger-ghost" onClick={() => setAsking(true)}>
            <Icon name="trash" size={15} />
            {t("Remove logo")}
          </button>
        )}
      </div>
      {open && (
        <Modal title={t("Logo")} sub={t("Shown in the title bar, on the sign-in page and on reports")} icon="camera" color="#0f766e" onClose={() => setOpen(false)} foot={<SaveFoot onClose={() => setOpen(false)} onSave={upload} busy={busy} disabled={!file} label={t("Upload")} />}>
          <label className="file-pick">
            <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <Icon name="upload" size={16} />
            <span className="ellipsis">{file ? file.name : t("Choose a picture…")}</span>
          </label>
          <p className="hint">{t("PNG (best: with a transparent background), JPEG or WebP, up to 4 MB. It is made at most 600 px.")}</p>
          {err && <div className="alert alert-bad">{t(err)}</div>}
        </Modal>
      )}
      {asking && (
        <Confirm
          title={t("Remove your logo?")}
          text={t("CountWell One's logo is shown again.")}
          action={t("Remove")}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act("settings/logo/delete");
            setAsking(false);
            if (res.ok) onDone();
          }}
        />
      )}
    </Card>
  );
}

function DetailsCard({ s, since, onDone }: { s: SettingsPage; since: string; onDone: () => void }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [v, setV] = useState(s.details);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act("settings/details", v);
    setBusy(false);
    setErrors(res.ok ? {} : res.errors);
    if (res.ok) {
      setOpen(false);
      onDone();
    }
  };
  const fields: [keyof SettingsPage["details"], string, string][] = [
    ["contact_phone", "Phone", "e.g. +250 788 000 000"],
    ["contact_email", "Email", "e.g. info@onetransport.rw"],
    ["contact_address", "Address", "e.g. KN 4 Ave, Kigali"],
    ["tax_id", "Tax ID", "Optional"],
  ];
  return (
    <Card
      title={t("Business and contact details")}
      className="settings-details"
      extra={
        <ChangeButton
          onClick={() => {
            setV(s.details);
            setErrors({});
            setOpen(true);
          }}
        />
      }
    >
      <Facts
        rows={[
          [t("Name"), s.name],
          [t("Business username"), <span className="mono">{s.username}</span>],
          [t("Your pages"), <span className="mono">{s.pages}</span>],
          [t("On CountWell One since"), since],
          ...fields.map(([key, label]) => [t(label), s.details[key] || "—"] as [string, ReactNode]),
        ]}
      />
      <p className="hint">{t("Printed at the top of your reports. To change the name or username, contact the CountWell One team.")}</p>
      {open && (
        <Modal title={t("Business and contact details")} sub={t("Printed at the top of your reports")} icon="building" color="#0f766e" onClose={() => setOpen(false)} foot={<SaveFoot onClose={() => setOpen(false)} onSave={save} busy={busy} label={t("Save details")} />}>
          <div className="form-grid">
            {fields.map(([key, label, ph]) => (
              <Field key={key} label={t(label)} error={errors[key] ? t(errors[key]) : null}>
                <input className="input" value={v[key]} placeholder={t(ph)} onChange={(e) => setV({ ...v, [key]: e.target.value })} />
              </Field>
            ))}
          </div>
        </Modal>
      )}
    </Card>
  );
}

function ShareCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(s.share.text);
  const [busy, setBusy] = useState(false);
  return (
    <Card
      title={t("Link preview")}
      className="span-2"
      extra={
        <ChangeButton
          onClick={() => {
            setText(s.share.text);
            setOpen(true);
          }}
        />
      }
    >
      <p className="muted small">{t("When someone shares your address on WhatsApp, Telegram, Facebook or by email, this is what people see. Only your name, your logo and this text are shown.")}</p>
      <p className="mono small strong">{s.share.address}</p>
      <div className="share-preview">
        <div className="share-preview-body">
          <div>
            <b>{s.name}</b>
            <span className="muted small">{s.share.text.trim() || s.share.default}</span>
          </div>
          {s.share.image && <img src={s.share.image} alt="" />}
        </div>
        <span className="faint small">{s.share.address}</span>
      </div>
      <p className="hint">{s.logo ? t("The picture is your logo.") : t("You have no logo yet, so the picture is the first letters of your name on your top bar colour.")}</p>
      {open && (
        <Modal
          title={t("Link preview")}
          sub={t("The text under your name when your address is shared")}
          icon="send"
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <SaveFoot
              onClose={() => setOpen(false)}
              busy={busy}
              label={t("Save text")}
              onSave={async () => {
                setBusy(true);
                const res = await act("settings/share", { share_text: text });
                setBusy(false);
                if (res.ok) {
                  setOpen(false);
                  onDone();
                }
              }}
            />
          }
        >
          <Field label={t("Text under your name")}>
            <textarea className="input textarea" rows={3} maxLength={s.share.max} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("e.g. Passenger and cargo transport across Rwanda. Team sign-in.")} autoFocus />
          </Field>
          <p className="hint">
            {text.length} / {s.share.max} · {t("Left empty, it says:")} <i>{s.share.default}</i>
          </p>
        </Modal>
      )}
    </Card>
  );
}

function ColorsCard({ s, me, onDone }: { s: SettingsPage; me: Me; onDone: () => void }) {
  const { t } = useLang();
  const start = () => ({ bar: s.colors.bar ?? "", primary: s.colors.primary ?? "", second: s.colors.second ?? "", third: s.colors.third ?? "" });
  const [open, setOpen] = useState(false);
  const [v, setV] = useState<Record<ColorKey, string>>(start);
  const [busy, setBusy] = useState(false);
  const shown = (k: ColorKey) => (HEX.test(v[k]) ? v[k] : s.color_defaults[k]);
  const custom = Object.values(s.colors).some(Boolean);
  const save = async (fields: Record<string, string>) => {
    setBusy(true);
    const res = await act("settings/colors", fields);
    setBusy(false);
    if (res.ok) {
      setOpen(false);
      onDone();
    }
  };
  const preview = useMemo(
    () => ({ "--p-bar": shown("bar"), "--p-1": shown("primary"), "--p-2": shown("second"), "--p-3": shown("third") }) as CSSProperties,
    [v], // eslint-disable-line react-hooks/exhaustive-deps
  );
  return (
    <Card
      title={t("Business colours")}
      className="span-2"
      extra={
        <ChangeButton
          onClick={() => {
            setV(start());
            setOpen(true);
          }}
        />
      }
    >
      <p className="muted small">{t("Make CountWell One look like your business: choose the top bar and the three colours of your logo. Everyone in the business sees them.")}</p>
      <div className="color-now">
        {COLOR_ROWS.map(([key, label]) => (
          <div key={key}>
            <span className="color-now-swatch" style={{ background: s.colors[key] ?? s.color_defaults[key] }} />
            <span>
              <b>{t(label)}</b>
              <span className="mono muted small">
                {(s.colors[key] ?? s.color_defaults[key]).toUpperCase()}
                {!s.colors[key] && ` · ${t("CountWell One's")}`}
              </span>
            </span>
          </div>
        ))}
      </div>
      {open && (
        <Modal
          wide
          title={t("Business colours")}
          sub={t("Leave a box empty to keep CountWell One's colour")}
          icon="sparkle"
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <>
              {custom && (
                <button type="button" className="btn foot-left" disabled={busy} onClick={() => save({ reset: "1" })}>
                  {t("Back to CountWell One's colours")}
                </button>
              )}
              <SaveFoot onClose={() => setOpen(false)} onSave={() => save(v)} busy={busy} label={t("Save colours")} />
            </>
          }
        >
          <div className="colors-grid">
            <div className="color-rows">
              {COLOR_ROWS.map(([key, label, help, dark]) => (
                <div key={key} className="color-row">
                  <div className="color-row-head">
                    <span className="color-dot" style={{ background: shown(key) }} />
                    <b>{t(label)}</b>
                  </div>
                  <p className="hint">{t(help)}</p>
                  <div className="color-picks">
                    {(dark ? s.dark_suggested : s.any_suggested).map((c) => (
                      <button
                        type="button"
                        key={c}
                        className={`swatch${v[key].toLowerCase() === c.toLowerCase() ? " on" : ""}`}
                        style={{ background: c }}
                        onClick={() => setV({ ...v, [key]: c.toUpperCase() })}
                        aria-label={c}
                        data-tip={c.toUpperCase()}
                      />
                    ))}
                    <label className="color-any">
                      <input type="color" value={shown(key)} onChange={(e) => setV({ ...v, [key]: e.target.value.toUpperCase() })} aria-label={t(label)} />
                      {t("Any colour")}
                    </label>
                    <label className="color-any">
                      {t("or its code")}
                      <input
                        className="input input-code mono"
                        value={v[key]}
                        maxLength={7}
                        spellCheck={false}
                        placeholder={s.color_defaults[key].toUpperCase()}
                        onChange={(e) => setV({ ...v, [key]: e.target.value.trim().toUpperCase() })}
                        aria-label={t("Colour code, e.g. #14213D")}
                      />
                    </label>
                  </div>
                </div>
              ))}
            </div>
            <div>
              <span className="field-label">{t("Preview")}</span>
              <div className="color-preview" style={preview}>
                <div className="cp-bar">
                  {s.logo && s.logo_url ? <img src={s.logo_url} alt="" /> : <Logo size={20} />}
                  <b>{me.business.name}</b>
                  <span className="cp-bell">
                    <Icon name="bell" size={15} />
                    <i>3</i>
                  </span>
                </div>
                <div className="cp-line" />
                <div className="cp-body">
                  <div className="cp-menu">
                    <span className="cp-on">
                      <i />
                      {t("Dashboard")}
                    </span>
                    <span>
                      {t("Orders")}
                      <i className="cp-count">2</i>
                    </span>
                    <span>{t("Stock")}</span>
                  </div>
                  <div className="cp-main">
                    <div className="cp-chips">
                      <span className="cp-chip-on">{t("Today")}</span>
                      <span>{t("Week")}</span>
                    </div>
                    <div className="cp-kpi">
                      <Icon name="chart" size={16} />
                      {t("Orders")}
                      <b>48,000</b>
                    </div>
                    <div className="cp-actions">
                      <span className="cp-btn">{t("New order")}</span>
                      <span className="cp-link">{t("See all")}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Modal>
      )}
    </Card>
  );
}

function TimezoneCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [zone, setZone] = useState(s.timezone);
  const [busy, setBusy] = useState(false);
  return (
    <Card
      title={t("Time zone")}
      className="span-2"
      extra={
        s.admin && (
          <ChangeButton
            onClick={() => {
              setZone(s.timezone);
              setOpen(true);
            }}
          />
        )
      }
    >
      <p className="muted small">{t("For everyone who hasn't chosen their own (in their Profile, or on the Team page). Work reports are counted by day in it, and their reminder comes at 10 PM.")}</p>
      <Facts rows={[[t("Time zone"), s.timezone.replace(/_/g, " ")]]} />
      {open && (
        <Modal
          title={t("Time zone")}
          sub={t("For everyone who hasn't chosen their own")}
          icon="clock"
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <SaveFoot
              onClose={() => setOpen(false)}
              busy={busy}
              disabled={zone === s.timezone}
              label={t("Save time zone")}
              onSave={async () => {
                setBusy(true);
                const res = await act("settings/timezone", { timezone: zone });
                setBusy(false);
                if (res.ok) {
                  setOpen(false);
                  onDone();
                }
              }}
            />
          }
        >
          <select className="input" value={zone} onChange={(e) => setZone(e.target.value)} aria-label={t("Time zone")}>
            {s.zones.map((z) => (
              <option key={z.name} value={z.name}>
                {z.label}
              </option>
            ))}
          </select>
        </Modal>
      )}
    </Card>
  );
}

/** A settings part with two choices (Clock in, Manufacturing): what is chosen, and Change opens the choice */
function ChoiceCard({ title, text, admin, value, options, modalSub, icon, onSave }: {
  title: string;
  text: string;
  admin: boolean;
  value: boolean;
  options: [boolean, string, string][];
  modalSub: string;
  icon: string;
  onSave: (on: boolean) => Promise<boolean>;
}) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [on, setOn] = useState(value);
  const [busy, setBusy] = useState(false);
  const now = options.find(([v]) => v === value)!;
  return (
    <Card
      title={t(title)}
      className="span-2"
      extra={
        admin && (
          <ChangeButton
            onClick={() => {
              setOn(value);
              setOpen(true);
            }}
          />
        )
      }
    >
      <p className="muted small">{t(text)}</p>
      <Facts rows={[[t(title), t(now[1])]]} />
      {open && (
        <Modal
          title={t(title)}
          sub={t(modalSub)}
          icon={icon}
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <SaveFoot
              onClose={() => setOpen(false)}
              busy={busy}
              disabled={on === value}
              onSave={async () => {
                setBusy(true);
                const ok = await onSave(on);
                setBusy(false);
                if (ok) setOpen(false);
              }}
            />
          }
        >
          <div className="stack">
            {options.map(([v, label, help]) => (
              <label key={label} className={`choice-row${on === v ? " on" : ""}`}>
                <input type="radio" name={title} checked={on === v} onChange={() => setOn(v)} />
                <span>
                  <b>{t(label)}</b>
                  <span className="muted small">{t(help)}</span>
                </span>
              </label>
            ))}
          </div>
        </Modal>
      )}
    </Card>
  );
}

function ManufacturingCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  return (
    <ChoiceCard
      title="Manufacturing"
      text="For businesses that make what they sell: a bakery, a carpentry, soap or juice. Turned on, the Stock page gets recipes and a Make button, and Reports gets Production."
      admin={s.admin}
      value={Boolean(s.manufacturing)}
      icon="factory"
      modalSub="Recipes, Make and the Production report"
      options={[
        [false, "We buy and sell", "The app as it is: buy stock, sell it."],
        [true, "We also make what we sell", "Recipes (what one batch takes), Make (the inputs leave stock, what you made arrives at what it really cost) and the Production report."],
      ]}
      onSave={async (on) => {
        const res = await act("settings/manufacturing", { on: on ? "1" : "" });
        if (res.ok) onDone();
        return res.ok;
      }}
    />
  );
}

function ClockCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  return (
    <ChoiceCard
      title="Clock in"
      text="People clock in and out in Reports → Punch. Choose whether that is required here."
      admin={s.admin}
      value={s.clock_in_required}
      icon="clock"
      modalSub="Whether people must clock in before using the app"
      options={[
        [false, "Optional", "A reminder on the first page of the day; it can be closed."],
        [true, "Required", "Nobody can use the app until they have clocked in that day: a pop-up covers every page and takes them to Punch."],
      ]}
      onSave={async (on) => {
        const res = await act("settings/clock-in", { required: on ? "1" : "" });
        if (res.ok) onDone();
        return res.ok;
      }}
    />
  );
}

function CurrencyCard({ s, date, onDone }: { s: SettingsPage; date: (iso: string | null) => string; onDone: () => void }) {
  const { t } = useLang();
  const c = s.currency;
  const [code, setCode] = useState(c.code);
  const [understood, setUnderstood] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  return (
    <Card
      title={t("Currency")}
      className="span-2"
      extra={
        <>
          <span className={`status ${c.locked ? "status-good" : "status-warn"}`}>{c.locked ? t("Set") : t("Waiting for you")}</span>
          {!c.locked && s.admin && <ChangeButton pri label={t("Confirm currency")} onClick={() => setOpen(true)} />}
        </>
      }
    >
      {c.locked ? (
        <>
          <div className="currency-row">
            <span className="currency-code">{c.code}</span>
            <div>
              <b>{c.name}</b>
              <p className="muted small">
                {t("Every amount in {name} is in {code}.", { name: s.name, code: c.code })} {c.confirmed_at ? t("Confirmed on {date}.", { date: date(c.confirmed_at) }) : t("Set by your first records.")}
              </p>
            </div>
          </div>
          <p className="note-box">
            <Icon name="lock" size={15} /> {t("The currency can't be changed any more: your sales, stock, money and salaries are all recorded in it. If it is wrong, contact the CountWell One team.")}
          </p>
        </>
      ) : (
        <>
          <div className="alert alert-warn">
            <b>{t("Confirm your currency before you record anything.")}</b>
            <p className="small">
              {t("When {name} was created, its currency was set to {code} ({currency}). Keep it or pick another one. After you confirm — or as soon as anyone records a sale, a stock purchase, a money entry or a salary — it can't be changed.", {
                name: s.name,
                code: c.code,
                currency: c.name,
              })}
            </p>
          </div>
          {!s.admin && <p className="hint">{t("Only an administrator can confirm or change the currency.")}</p>}
          {open && (
            <Modal
              title={t("Currency")}
              sub={t("It can't be changed after this")}
              icon="cash"
              color="#0f766e"
              onClose={() => setOpen(false)}
              foot={
                <SaveFoot
                  onClose={() => setOpen(false)}
                  busy={busy}
                  label={t("Confirm currency")}
                  onSave={async () => {
                    setBusy(true);
                    const res = await act("settings/currency", { currency: code, understood: understood ? "y" : "" });
                    setBusy(false);
                    setErrors(res.ok ? {} : res.errors);
                    if (res.ok) {
                      setOpen(false);
                      onDone();
                    }
                  }}
                />
              }
            >
              <div className="stack">
                <Field label={t("Currency")} error={errors.currency ? t(errors.currency) : null} hint={t("Every amount (prices, orders, expenses, salaries) will be in this currency. Currencies with cents, like USD or KES, take 2 decimals (12.50); RWF, UGX and BIF are whole numbers.")}>
                  <select className="input" value={code} onChange={(e) => setCode(e.target.value)}>
                    {c.choices.map((x) => (
                      <option key={x.key} value={x.key}>
                        {x.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <label className="check">
                  <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
                  {t("I understand the currency can't be changed after this.")}
                </label>
                {errors.understood && <div className="field-err">{t(errors.understood)}</div>}
              </div>
            </Modal>
          )}
        </>
      )}
    </Card>
  );
}

function OwnersCard({ s, date, onDone }: { s: SettingsPage; date: (iso: string | null) => string; onDone: () => void }) {
  const { t } = useLang();
  const [approving, setApproving] = useState<OwnerLink | null>(null);
  const [coding, setCoding] = useState<OwnerLink | null>(null);
  const [ending, setEnding] = useState<OwnerLink | null>(null);
  const [adding, setAdding] = useState(false);
  return (
    <Card
      title={t("Owners")}
      extra={
        <button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>
          <Icon name="plus" size={14} />
          {t("Add an owner")}
        </button>
      }
      className="span-2"
    >
      <p className="muted small">
        {t("Add an owner here, and money they put in or take out — on the Finance page — is recorded right away. An owner who uses CountWell Personal can instead link it to {business}: money is then recorded on both sides once both confirm it, and you only see what they send or receive.", { business: s.name })}
      </p>
      {(s.owners ?? []).length ? (
        (s.owners ?? []).map((o) => (
          <div key={o.code} className="owner-row">
            <span className="owner-letter">{o.name.slice(0, 1).toUpperCase()}</span>
            <div className="grow">
              <b>{o.name}</b>
              <div className="muted small">{o.email || t("No CountWell Personal")}</div>
              {o.status === "asked" && (
                <div className="hint">{t("Asked {date}. Approve only if you know this person is an owner: you choose them from the team, then confirm with your password and a code sent to your email.", { date: date(o.asked_at) })}</div>
              )}
            </div>
            {o.status === "asked" ? (
              <>
                <span className="pill pill-warn">{t("Asks to link")}</span>
                <button type="button" className="btn btn-sm btn-pri" onClick={() => setApproving(o)}>
                  <Icon name="check" size={14} />
                  {t("Approve")}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={async () => {
                    const res = await act(`settings/owners/${o.code}/decline`);
                    if (res.ok) onDone();
                  }}
                >
                  {t("Decline")}
                </button>
              </>
            ) : (
              <>
                {o.personal ? <span className="pill pill-good">{t("Linked")}</span> : <span className="pill">{t("Added")}</span>}
                {o.decided_at && <span className="faint small">{t("since {date}", { date: date(o.decided_at) })}</span>}
                <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => setEnding(o)}>
                  {o.personal ? t("Remove link") : t("Remove")}
                </button>
              </>
            )}
          </div>
        ))
      ) : (
        <p className="note-box">{t("No owners yet. Add one, or an owner links from their CountWell Personal: Accounts → Link a business, with your address {address}. You approve it here.", { address: s.username })}</p>
      )}
      {approving && (
        <ApproveOwner
          link={approving}
          team={s.owner_link_team ?? []}
          onClose={() => setApproving(null)}
          onSent={() => {
            setCoding(approving);
            setApproving(null);
          }}
        />
      )}
      {coding && (
        <OwnerCode
          link={coding}
          business={s.name}
          onClose={() => {
            setCoding(null);
            onDone();
          }}
        />
      )}
      {adding && <AddOwner team={s.owner_team ?? []} onClose={() => setAdding(false)} onDone={() => { setAdding(false); onDone(); }} />}
      {ending && (
        <Confirm
          title={ending.personal ? t("Remove the link?") : t("Remove this owner?")}
          text={
            ending.personal
              ? t("Money between {business} and {name} will no longer be recorded on both sides. Transfers still waiting are cancelled. They are told.", { business: s.name, name: ending.name })
              : t("{name} will no longer be listed as an owner.", { name: ending.name })
          }
          action={ending.personal ? t("Remove link") : t("Remove")}
          onClose={() => setEnding(null)}
          onYes={async () => {
            const res = await act(`settings/owners/${ending.code}/end`);
            setEnding(null);
            if (res.ok) onDone();
          }}
        />
      )}
    </Card>
  );
}

function AddOwner({ team, onClose, onDone }: { team: { id: number; name: string; job: string }[]; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const now = new Date();
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const [employee, setEmployee] = useState(team[0] ? String(team[0].id) : "");
  const [since, setSince] = useState(todayIso);
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      title={t("Add an owner")}
      sub={t("A team member without CountWell Personal")}
      icon="plus"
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
            disabled={busy || !employee || !since}
            onClick={async () => {
              setBusy(true);
              const res = await act("settings/owners/add", { employee, since });
              setBusy(false);
              if (res.ok) onDone();
            }}
          >
            <Icon name="check" size={16} />
            {t("Add")}
          </button>
        </>
      }
    >
      <div className="form-grid">
        {team.length ? (
          <Field label={t("Team member")}>
            <select className="input" value={employee} onChange={(e) => setEmployee(e.target.value)} autoFocus>
              {team.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} · {m.job}
                </option>
              ))}
            </select>
          </Field>
        ) : (
          <p className="note-box">{t("Everyone on the team is already an owner. Add the person to the team first.")}</p>
        )}
        <Field label={t("Owner since")}>
          <input className="input" type="date" value={since} max={todayIso} onChange={(e) => setSince(e.target.value)} />
        </Field>
      </div>
      <p className="hint">{t("Money they put in or take out is recorded in Finance right away, by the business alone.")}</p>
    </Modal>
  );
}

function ApproveOwner({ link, team, onClose, onSent }: { link: OwnerLink; team: { id: number; name: string; job: string; owner: boolean }[]; onClose: () => void; onSent: () => void }) {
  const { t } = useLang();
  const same = team.find((m) => m.name.toLowerCase() === link.name.toLowerCase());
  const [employee, setEmployee] = useState(same ? String(same.id) : "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    const res = await act(`settings/owners/${link.code}/approve`, { employee, secret_check: password });
    setBusy(false);
    setPassword("");
    if (res.ok && /owners\/code/.test(res.location ?? "")) onSent();
  };
  return (
    <Modal
      title={t("Approve an owner")}
      sub={t("Your password, then a code sent to your email")}
      icon="lock"
      color="#10b981"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={send} disabled={busy || !password || !employee}>
            {t("Send me a code")}
          </button>
        </>
      }
    >
      <p>{t("{name} will be a linked owner: money between you and them is recorded on both sides once both confirm.", { name: link.name })}</p>
      <Field label={t("Which team member is this?")}>
        <select className="input" value={employee} onChange={(e) => setEmployee(e.target.value)}>
          <option value="">{t("Choose…")}</option>
          {team.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name} · {m.job}
              {m.owner ? ` · ${t("already an owner")}` : ""}
            </option>
          ))}
        </select>
      </Field>
      <p className="hint">{t("Every owner is on the team. If they are already an owner, they become linked and keep what was recorded.")}</p>
      <Field label={t("Your password")}>
        <input className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => e.key === "Enter" && password && employee && send()} />
      </Field>
    </Modal>
  );
}

function OwnerCode({ link, business, onClose }: { link: OwnerLink; business: string; onClose: () => void }) {
  const { t } = useLang();
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const check = async (value = code) => {
    if (value.length !== 6) return;
    setBusy(true);
    const res = await webAction("settings/owners/code", { code: value });
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onClose();
    } else if (res.errors.error) {
      setErr(res.errors.error);
      setCode("");
    } else {
      // Expired or too many tries: the website ended the approval.
      toast(res.error ?? t("This approval has expired. Start again from Settings."), "bad");
      onClose();
    }
  };
  return (
    <Modal
      title={t("Enter the code from your email")}
      sub={t("The code works for 10 minutes, once.")}
      icon="key"
      color="#10b981"
      onClose={async () => {
        await act("settings/owners/code/cancel", {}, { quiet: true });
        onClose();
      }}
      foot={
        <>
          <button
            type="button"
            className="btn"
            onClick={async () => {
              await act("settings/owners/code/resend");
            }}
          >
            {t("Send a new code")}
          </button>
          <button type="button" className="btn btn-pri" onClick={() => check()} disabled={busy || code.length !== 6}>
            <Icon name="check" size={15} />
            {t("Approve")}
          </button>
        </>
      }
    >
      <p>{t("You are approving {name} ({email}) as a linked owner of {business}. We sent a 6-digit code to your email.", { name: link.name, email: link.email, business })}</p>
      <input
        className={`input code-input mono${err ? " input-bad" : ""}`}
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={6}
        value={code}
        autoFocus
        aria-label={t("Code")}
        onChange={(e) => {
          const v = e.target.value.replace(/\D/g, "").slice(0, 6);
          setCode(v);
          setErr("");
          if (v.length === 6) check(v);
        }}
      />
      {err && <div className="field-err">{t(err)}</div>}
    </Modal>
  );
}

/** CountWell One features: what the business pays for on top of its subscription, and until when. */
function FeaturesCard({ s }: { s: SettingsPage }) {
  const { t, lang } = useLang();
  // "2027-01-06" is a calendar day: read it as local midnight, not UTC (which would show the day before here)
  const date = (iso: string | null) =>
    iso ? new Date(iso + "T00:00").toLocaleDateString(lang, { year: "numeric", month: "long", day: "numeric" }) : "—";
  return (
    <Card title={t("CountWell One features")} extra={<span className="muted small">{t("Added to your subscription, paid by the month")}</span>} className="span-2">
      <div className="feature-list">
        {(s.features ?? []).map((f) => (
          <div key={f.key} className={`feature-row${f.on ? " on" : ""}`}>
            <Icon name={f.key === "desktop" ? "monitor" : "globe"} size={20} />
            <div>
              <b>{t(f.name)}</b> <span className="muted small">· {f.price ? `${f.price} ${t("a month")}` : t("ask CountWell One for the price")}</span>
              <span className="block muted small">{t(f.what)}</span>
              <span className={`block small ${f.on ? "good" : f.blocked ? "warn" : "muted"}`}>
                {f.on
                  ? t("On until {date}", { date: date(f.until) }) + (f.free_now ? ` · ${t("free month")}` : "")
                  : f.blocked
                    ? t("Paid until {date}, but it needs the {other}", { date: date(f.until), other: t(f.needs ?? "") })
                    : f.ended
                      ? t("Off since {date}. To turn it back on, pay CountWell One.", { date: date(f.ended) })
                      : t("Not on. To add it, contact CountWell One.") + (f.free_left ? ` ${t("Your first month is free.")}` : "")}
              </span>
            </div>
          </div>
        ))}
      </div>
      <p className="muted small">{t("Each feature runs from the day it was bought: not renewed, it simply switches off that day. Nothing is ever owed.")}</p>
    </Card>
  );
}

/** Desktop app: one code per computer, given to a person for good (then they can download and sign in). */
function DesktopCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  const { t, lang } = useLang();
  const d = s.desktop!;
  const [person, setPerson] = useState("");
  const [giving, setGiving] = useState(false);
  const [asking, setAsking] = useState(false);
  const chosen = d.people.find((p) => p.username === person);
  const role = (r: string) => t(r.charAt(0).toUpperCase() + r.slice(1));
  return (
    <Card
      title={t("Desktop app")}
      className="span-2"
      extra={
        <>
          <span className={`status ${d.left === 0 ? "status-good" : "status-off"}`}>{t("{n} of {total} given", { n: d.given.length, total: d.count })}</span>
          {d.next && d.on && <ChangeButton pri label={t("Give a code")} onClick={() => setGiving(true)} />}
        </>
      }
    >
      <p className="muted small">
        {t("One code per computer, agreed with CountWell One. Give each code to the person who will use the desktop app: they then find Download for Windows in their account menu, and may sign in to the app. A given code can't be taken back, and administrators need one too.")}
      </p>
      {d.next ? (
        d.on ? (
          <p className="muted small">{d.left > 1 ? t("{n} codes left", { n: d.left }) : t("One code left.")}</p>
        ) : (
          <p className="small warn">{t("The desktop app is off (not paid), so codes can't be given now.")}</p>
        )
      ) : d.count === 0 ? (
        <p className="muted small">{t("CountWell One hasn't set your number of computers yet. Contact them.")}</p>
      ) : (
        <p className="muted small">{t("All codes are given. For more computers, contact CountWell One.")}</p>
      )}
      {d.given.length > 0 && (
        <div>
          <span className="sub-head">{t("Who has the desktop app")}</span>
          <div className="outbox">
            {d.given.map((g) => (
              <div key={g.last4} className="outbox-row">
                <span className="mono muted small">…{g.last4}</span>
                <span className="grow"><b>{g.name}</b> <span className="muted small">{role(g.role)}</span></span>
                <span className="muted small">{g.at ? new Date(g.at).toLocaleDateString(lang, { month: "short", day: "numeric", year: "numeric" }) : ""}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      {giving && d.next && (
        <Modal
          title={t("Give a code")}
          sub={t("It becomes theirs for good: it can't be taken back or given to someone else.")}
          icon="monitor"
          color="#0f766e"
          onClose={() => setGiving(false)}
          foot={<SaveFoot onClose={() => setGiving(false)} onSave={() => setAsking(true)} busy={false} disabled={!person} label={t("Give")} />}
        >
          <div className="stack">
            <Facts rows={[[t("Code"), <span className="mono">••••-••••-••••-{d.next.last4}</span>]]} />
            <Field label={t("Give to")} hint={d.left > 1 ? t("{n} left after this one", { n: d.left - 1 }) : t("This is the last code.")}>
              <select className="input" value={person} onChange={(e) => setPerson(e.target.value)}>
                <option value="" disabled>{t("Choose a person")}</option>
                {d.people.map((p) => (
                  <option key={p.username} value={p.username}>{p.name} · {role(p.role)}</option>
                ))}
              </select>
            </Field>
          </div>
        </Modal>
      )}
      {asking && chosen && d.next && (
        <Confirm
          title={t("Give this code?")}
          text={t("It becomes theirs for good: it can't be taken back or given to someone else.") + ` (${chosen.name})`}
          action={t("Give code")}
          danger={false}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act("settings/desktop/give", { code: String(d.next!.id), person: chosen.username });
            setAsking(false);
            if (res.ok) {
              setPerson("");
              setGiving(false);
              onDone();
            }
          }}
        />
      )}
    </Card>
  );
}

/** Working offline: turned on and given to people by the administrator; shows who is offline, with End session. */
function OfflineCard({ s, onDone }: { s: SettingsPage; onDone: () => void }) {
  const { t, lang } = useLang();
  const [asking, setAsking] = useState(false);
  const o = s.offline!;
  const lock = o.lock;
  const since = lock?.since ? new Date(lock.since).toLocaleString(lang, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  const [open, setOpen] = useState(false);
  const [want, setWant] = useState(o.enabled);
  const [busy, setBusy] = useState(false);
  const pill = !o.mode || !o.enabled ? ["status-off", t("Fully online")] : lock ? ["status-warn", t("Someone is offline")] : ["status-good", t("Allowed")];
  return (
    <Card
      title={t("Working offline")}
      className="span-2"
      extra={
        <>
          <span className={`status ${pill[0]}`}>{pill[1]}</span>
          {o.mode && s.admin && (
            <ChangeButton
              onClick={() => {
                setWant(o.enabled);
                setOpen(true);
              }}
            />
          )}
        </>
      }
    >
      {!o.mode ? (
        <p className="muted small">
          {t("This business works online only: nobody can work without internet. Working offline (one person at a time, in the desktop app) is the Offline work feature: see CountWell One features above.")}
        </p>
      ) : (
        <>
          <p className="muted small">
            {t("One person at a time can work without internet in the desktop app. Meanwhile everyone else, administrators included, can only view the business; messages, clock in and their own profile still work. In the desktop app: the account menu → Work offline.")}
          </p>
          {s.admin && o.enabled && (
            <div>
              <span className="sub-head">{t("Who may work offline")}</span>
              <div className="outbox">
                <div className="outbox-row">
                  <span className="grow">{t("Administrators")}</span>
                  <span className="muted small">{t("Always")}</span>
                </div>
                {o.people.length ? (
                  o.people.map((p) => (
                    <div key={p.ref} className="outbox-row">
                      <span className="grow">
                        {p.name} <span className="muted small">· {t(p.role === "manager" ? "Manager" : "Staff")}</span>
                      </span>
                      <button
                        type="button"
                        className={`btn btn-sm${p.allowed ? " on-brand-text" : ""}`}
                        onClick={async () => {
                          const res = await act(`employees/${p.ref}/offline`, { allow: p.allowed ? "" : "1" });
                          if (res.ok) onDone();
                        }}
                      >
                        {p.allowed ? t("Allowed") : t("Not allowed")}
                      </button>
                    </div>
                  ))
                ) : (
                  <p className="hint">{t("No managers or staff yet.")}</p>
                )}
              </div>
            </div>
          )}
        </>
      )}
      {lock && (
        <div className="offline-row" data-offline-open>
          <Icon name="globe" size={18} />
          <span className="grow">
            <b>{lock.by}</b> · {t("working offline since")} {since}
          </span>
          {s.admin && !lock.mine && (
            <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => setAsking(true)}>
              <Icon name="x" size={14} />
              {t("End session")}
            </button>
          )}
        </div>
      )}
      {open && (
        <Modal
          title={t("Working offline")}
          sub={t("One person at a time, in the desktop app")}
          icon="globe"
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <SaveFoot
              onClose={() => setOpen(false)}
              busy={busy}
              disabled={want === o.enabled}
              onSave={async () => {
                setBusy(true);
                const res = await act("settings/offline", { enabled: want ? "1" : "" });
                setBusy(false);
                if (res.ok) {
                  setOpen(false);
                  onDone();
                }
              }}
            />
          }
        >
          <div className="stack">
            {(
              [
                [false, "Fully online", "Nobody can work offline."],
                [true, "Allow working offline", "Administrators, and the people you choose."],
              ] as const
            ).map(([value, title, text]) => (
              <label key={title} className={`choice-row${want === value ? " on" : ""}`}>
                <input type="radio" name="offline" checked={want === value} onChange={() => setWant(value)} />
                <span>
                  <b>{t(title)}</b>
                  <span className="muted small">{t(text)}</span>
                </span>
              </label>
            ))}
          </div>
        </Modal>
      )}
      {asking && lock && (
        <Confirm
          title={t("End {name}'s offline session?", { name: lock.by })}
          text={t("Everything {name} recorded offline is thrown away and will not be sent, even if their computer comes back online. Use this if their computer is lost or they can't come back online. This can't be undone.", { name: lock.by })}
          action={t("End session")}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act("settings/offline/end");
            setAsking(false);
            if (res.ok) onDone();
          }}
        />
      )}
    </Card>
  );
}

// ---- Receipts and tax (the company's, for every branch) ---------------------------------------------------

type Receipts = NonNullable<SettingsPage["receipts"]>;

function ReceiptsCard({ r, admin, onDone }: { r: Receipts; admin: boolean; onDone: () => void }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [country, setCountry] = useState(r.country || "RW");
  const [vat, setVat] = useState(r.vat_registered);
  const [footer, setFooter] = useState(r.footer);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Receipts["rates"][number] | "new" | null>(null);
  const [removing, setRemoving] = useState<Receipts["rates"][number] | null>(null);
  const countryName = r.countries.find((c) => c.key === (r.country || "RW"))?.label ?? r.country;
  return (
    <Card
      title={t("Receipts and tax")}
      className="span-2"
      extra={
        <>
          <span className={`status ${r.vat_registered ? "status-good" : "status-off"}`}>{r.vat_registered ? t("Tax on receipts") : t("No tax on receipts")}</span>
          {admin && (
            <ChangeButton
              onClick={() => {
                setCountry(r.country || "RW");
                setVat(r.vat_registered);
                setFooter(r.footer);
                setOpen(true);
              }}
            />
          )}
        </>
      }
    >
      <p className="muted small">{t("After every order, a receipt is ready to print. Your prices already include the tax: an item sold at 11,800 with 18% VAT has 1,800 of tax inside it, and the receipt shows it.")}</p>
      <Facts
        rows={[
          [t("Country"), t(countryName)],
          [t("Line at the bottom of receipts"), r.footer || "—"],
          [t("Registered for VAT"), r.vat_registered ? t("Yes") : t("No")],
        ]}
      />
      {(r.vat_registered || r.rates.length > 0) && (
        <>
          <div className="rates-head">
            <b>{t("Tax rates")}</b>
            <span className="hint grow">{t("Each product uses the default unless you choose another in Stock → Price.")}</span>
            {admin && <ChangeButton label={t("Add rate")} onClick={() => setEditing("new")} />}
          </div>
          <div className="rate-list">
            {r.rates.length ? (
              r.rates.map((x) => (
                <div key={x.id} className="rate-row">
                  {x.code && <span className="rate-code mono">{x.code}</span>}
                  <span className="grow small">
                    <b>{x.name}</b> <span className="muted">· {x.rate === "" ? t("Exempt") : `${x.rate}%`}</span>
                  </span>
                  {x.default && <span className="status status-good">{t("Default")}</span>}
                  {admin && (
                    <span className="row-actions">
                      <button type="button" className="icon-btn" data-menu-main data-menu-label={t("Change")} onClick={() => setEditing(x)} aria-label={t("Change")}>
                        <Icon name="edit" size={16} />
                      </button>
                      {!x.default && (
                        <button type="button" className="btn btn-sm" data-menu-label={t("Make default")} onClick={async () => (await act("settings/taxes", { action: "default", id: x.id })).ok && onDone()}>
                          {t("Make default")}
                        </button>
                      )}
                      <button type="button" className="icon-btn danger" data-menu-label={t("Remove")} onClick={() => setRemoving(x)} aria-label={t("Remove")}>
                        <Icon name="trash" size={16} />
                      </button>
                    </span>
                  )}
                </div>
              ))
            ) : (
              <p className="hint rate-none">{t("No tax rates yet. Add the ones you charge with Add rate.")}</p>
            )}
          </div>
          <p className="hint">{t("Leave the rate empty for goods that are exempt. A change applies to new orders; receipts already made keep the tax they had.")}</p>
        </>
      )}
      {open && (
        <Modal
          title={t("Receipts and tax")}
          sub={t("The country, the line under every receipt and VAT")}
          icon="file"
          color="#0f766e"
          onClose={() => setOpen(false)}
          foot={
            <SaveFoot
              onClose={() => setOpen(false)}
              busy={busy}
              onSave={async () => {
                setBusy(true);
                const res = await act("settings/receipts", { country, vat_registered: vat ? "1" : "", receipt_footer: footer });
                setBusy(false);
                if (res.ok) {
                  setOpen(false);
                  onDone();
                }
              }}
            />
          }
        >
          <div className="form-grid">
            <Field label={t("Country")}>
              <select className="input" value={country} onChange={(e) => setCountry(e.target.value)}>
                {r.countries.map((c) => (
                  <option key={c.key} value={c.key}>
                    {t(c.label)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t("Line at the bottom of receipts")}>
              <input className="input" maxLength={200} value={footer} onChange={(e) => setFooter(e.target.value)} placeholder={t("Thank you for your business!")} />
            </Field>
          </div>
          <label className={`choice-row${vat ? " on" : ""}`}>
            <input type="checkbox" checked={vat} onChange={(e) => setVat(e.target.checked)} />
            <span>
              <b>{t("Registered for VAT")}</b>
              <span className="muted small">{t("Receipts show the tax inside each price. Leave it off if you are not registered: receipts then show no tax.")}</span>
            </span>
          </label>
        </Modal>
      )}
      {editing && (
        <TaxRateModal
          rate={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            onDone();
          }}
        />
      )}
      {removing && (
        <Confirm
          title={t("Remove {name}?", { name: removing.label })}
          text={t("Products that use it go back to the default rate. Past receipts don't change.")}
          action={t("Remove")}
          onClose={() => setRemoving(null)}
          onYes={async () => {
            await act("settings/taxes", { action: "delete", id: removing.id });
            setRemoving(null);
            onDone();
          }}
        />
      )}
    </Card>
  );
}

function TaxRateModal({ rate, onClose, onSaved }: { rate: Receipts["rates"][number] | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [code, setCode] = useState(rate?.code ?? "");
  const [name, setName] = useState(rate?.name ?? "");
  const [value, setValue] = useState(rate?.rate ?? "");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      title={t("Tax rate")}
      sub={t("A change applies to new orders only")}
      icon="file"
      color="#0f766e"
      onClose={onClose}
      foot={
        <SaveFoot
          onClose={onClose}
          busy={busy}
          disabled={!name.trim()}
          onSave={async () => {
            setBusy(true);
            const res = await act("settings/taxes", { action: "save", ...(rate ? { id: rate.id } : {}), code, name, rate: value });
            setBusy(false);
            if (res.ok) onSaved();
          }}
        />
      }
    >
      <div className="form-grid form-grid-3">
        <Field label={t("Code")}>
          <input className="input mono" maxLength={4} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
        </Field>
        <Field label={t("Name")}>
          <input className="input" maxLength={40} value={name} placeholder={t("e.g. VAT")} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <Field label={`${t("Rate")} (%)`}>
          <input className="input" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} placeholder={t("Exempt")} />
        </Field>
      </div>
      <p className="hint">{t("Leave the rate empty for goods that are exempt.")}</p>
    </Modal>
  );
}

// ---- Branches (company administrators, from the main branch) ---------------------------------------------

type Branches = NonNullable<SettingsPage["branches"]>;
type BranchRow = Branches["list"][number];
const shortName = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 20);

function BranchesCard({ b, onDone }: { b: Branches; onDone: () => void }) {
  const { t } = useLang();
  const [editing, setEditing] = useState<BranchRow | "new" | null>(null);
  const [removing, setRemoving] = useState<BranchRow | null>(null);
  const [summary, setSummary] = useState(false);
  return (
    <Card
      title={t("Branches")}
      className="span-2"
      extra={
        <>
          <span className="muted small">{t("{n} of {limit} used", { n: b.list.length, limit: b.limit })}</span>
          {b.list.length > 1 && (
            <button type="button" className="btn btn-sm" onClick={() => setSummary(true)}>
              <Icon name="chart" size={14} />
              {t("All branches")}
            </button>
          )}
        </>
      }
    >
      <p className="muted small">{t("Each branch has its own stock, sales, money and team. Everyone signs in at the same business username.")}</p>
      <div className="table-wrap">
        <table className="table">
          <tbody>
            {b.list.map((x) => (
              <tr key={x.key}>
                <td>
                  <b>{x.name}</b>
                  <div className="mono muted small">{x.key}</div>
                </td>
                <td className="muted small">{[x.address, x.phone].filter(Boolean).join(" · ") || "—"}</td>
                <td className="row-actions">
                  {!x.main && (
                    <>
                      <button type="button" className="icon-btn" onClick={() => setEditing(x)} data-tip={t("Edit")} aria-label={t("Edit")}>
                        <Icon name="edit" size={16} />
                      </button>
                      <button type="button" className="icon-btn danger" onClick={() => setRemoving(x)} data-tip={t("Delete")} aria-label={t("Delete")}>
                        <Icon name="trash" size={16} />
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {b.can_add ? (
        <button type="button" className="btn btn-pri self-start" onClick={() => setEditing("new")}>
          <Icon name="plus" size={15} />
          {t("Create branch")}
        </button>
      ) : (
        <p className="hint">{t("You have all the branches your subscription allows. Contact CountWell One for more.")}</p>
      )}
      {editing && <BranchModal branch={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); onDone(); }} />}
      {removing && <DeleteBranch branch={removing} onClose={() => setRemoving(null)} onDone={() => { setRemoving(null); onDone(); }} />}
      {summary && <AllBranches onClose={() => setSummary(false)} />}
    </Card>
  );
}

function BranchModal({ branch, onClose, onSaved }: { branch: BranchRow | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [name, setName] = useState(branch?.name ?? "");
  const [slug, setSlug] = useState(branch?.key ?? "");
  const [touched, setTouched] = useState(Boolean(branch));
  const [address, setAddress] = useState(branch?.address ?? "");
  const [phone, setPhone] = useState(branch?.phone ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError("");
    const res = await act(branch ? `settings/branches/${encodeURIComponent(branch.key)}/edit` : "settings/branches", { name, slug, address, phone }, { quiet: true });
    setBusy(false);
    const bad = res.messages.find((m) => m.tone === "bad");
    if (res.ok && !bad) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onSaved();
    } else setError(bad?.text ?? res.error ?? "");
  };
  return (
    <Modal
      title={branch ? t("Branch") : t("Create branch")}
      sub={t("It starts empty: no products, stock or money yet.")}
      icon="building"
      color="#0f9488"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy || !name.trim()}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      <div className="form-grid">
        <Field label={t("Name")}>
          <input
            className="input"
            maxLength={40}
            value={name}
            autoFocus
            onChange={(e) => {
              setName(e.target.value);
              if (!touched) setSlug(shortName(e.target.value));
            }}
            placeholder={t("e.g. Nyamata")}
          />
        </Field>
        <Field label={t("Short name")} hint={t("Letters and numbers, shown as [b] next to the business")}>
          <input className="input mono" maxLength={20} value={slug} onChange={(e) => { setTouched(true); setSlug(shortName(e.target.value)); }} />
        </Field>
        <Field label={t("Address")}>
          <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} />
        </Field>
        <Field label={t("Phone")}>
          <input className="input" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

function DeleteBranch({ branch, onClose, onDone }: { branch: BranchRow; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      title={t("Delete the branch {name}?", { name: branch.name })}
      sub={t("Everything in it goes: its stock, sales, money and team. This can't be undone.")}
      icon="trash"
      color="#ef4444"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={busy || typed.trim().toLowerCase() !== branch.key}
            onClick={async () => {
              setBusy(true);
              const res = await act(`settings/branches/${encodeURIComponent(branch.key)}/delete`, { confirm: typed });
              setBusy(false);
              if (res.ok) onDone();
            }}
          >
            <Icon name="trash" size={16} />
            {t("Delete branch")}
          </button>
        </>
      }
    >
      <Field label={t("Type {key} to be sure", { key: branch.key })}>
        <input className="input mono" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
      </Field>
    </Modal>
  );
}

interface SummaryRow {
  key: string;
  name: string;
  here: boolean;
  sales: number;
  orders: number;
  money_in: number;
  money_out: number;
  owed: number;
  stock: number;
  low: number;
}

function AllBranches({ onClose }: { onClose: () => void }) {
  const { t } = useLang();
  const [data, setData] = useState<{ currency: string; month_label: string; rows: SummaryRow[]; total: Omit<SummaryRow, "key" | "name" | "here"> } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    call<NonNullable<typeof data>>("/branches/summary").then(setData, (e) => setError((e as Error).message));
  }, []);
  const cur = data?.currency ?? "";
  return (
    <Modal wide title={t("All branches")} sub={data ? data.month_label : ""} icon="building" color="#0f9488" onClose={onClose}
      foot={<button type="button" className="btn" onClick={onClose}>{t("Close")}</button>}>
      {error && <div className="alert alert-bad">{error}</div>}
      {data && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{t("Branch")}</th>
                <th className="num">{t("Sales")} ({cur})</th>
                <th className="num">{t("Money in")}</th>
                <th className="num">{t("Money out")}</th>
                <th className="num">{t("Owed")}</th>
                <th className="num">{t("Stock value")}</th>
                <th className="num">{t("Low")}</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.key}>
                  <td>
                    <b>{r.name}</b>
                    <div className="mono muted small">{r.key}</div>
                  </td>
                  <td className="num">
                    {amount(r.sales)}
                    <div className="muted small">{t(r.orders === 1 ? "{n} sale" : "{n} sales", { n: r.orders })}</div>
                  </td>
                  <td className="num tone-good">{amount(r.money_in)}</td>
                  <td className="num tone-bad">{amount(r.money_out)}</td>
                  <td className="num">{amount(r.owed)}</td>
                  <td className="num">{amount(r.stock)}</td>
                  <td className={`num${r.low ? " tone-bad" : ""}`}>{r.low}</td>
                </tr>
              ))}
              <tr>
                <td>
                  <b>{t("All branches")}</b>
                </td>
                <td className="num strong">{amount(data.total.sales)}</td>
                <td className="num strong">{amount(data.total.money_in)}</td>
                <td className="num strong">{amount(data.total.money_out)}</td>
                <td className="num strong">{amount(data.total.owed)}</td>
                <td className="num strong">{amount(data.total.stock)}</td>
                <td className="num strong">{data.total.low}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

