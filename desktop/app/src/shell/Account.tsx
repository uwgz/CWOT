// Profile (picture, time zone) and Change password, with the website's rules.
import { useEffect, useRef, useState } from "react";
import { ApiError, call, type Me } from "../api";
import { useLang } from "../i18n";
import { avatarColor, initials } from "../format";
import Icon from "../components/Icon";
import { act, Field, Modal, toast } from "../components/ui";
import { passwordChanged } from "../host";

interface ProfileData {
  timezone: string;
  zone_now: string;
  zones: { name: string; label: string }[];
  business_zone: string;
  photo: boolean;
}

export function ProfileModal({ me, photo, onClose, onChanged }: { me: Me; photo: string | null; onClose: () => void; onChanged: () => void }) {
  const { t } = useLang();
  const [data, setData] = useState<ProfileData | null>(null);
  const [zone, setZone] = useState("");
  const [error, setError] = useState("");
  const [zoneError, setZoneError] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    call<ProfileData>("/profile")
      .then((d) => {
        setData(d);
        setZone(d.timezone);
      })
      .catch((e) => setError((e as Error).message));
  }, []);
  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview);
  }, [preview]);

  const shown = preview ?? photo;

  const upload = async (f: File) => {
    setError("");
    if (f.size > 8 * 1024 * 1024) {
      setError(t("That picture is too big (8 MB at most)."));
      return;
    }
    const form = new FormData();
    form.append("photo", f, f.name);
    setBusy(true);
    const res = await act("account/photo", form);
    setBusy(false);
    if (res.ok) {
      setPreview(URL.createObjectURL(f));
      onChanged();
    } else setError(res.errors.error || res.error || t("Something went wrong. Try again."));
  };

  const remove = async () => {
    setBusy(true);
    const res = await act("account/photo/delete");
    setBusy(false);
    if (res.ok) {
      setPreview(null);
      onChanged();
      onClose();
    }
  };

  const saveZone = async () => {
    setZoneError("");
    setBusy(true);
    const res = await act("account/timezone", { timezone: zone });
    setBusy(false);
    if (res.ok) onClose();
    else setZoneError(res.errors.tz_error || res.error || "");
  };

  return (
    <Modal
      title={t("Profile")}
      sub={`${me.user.name} · @${me.user.username}`}
      icon="user"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Close")}
          </button>
          <button type="button" className="btn btn-pri" onClick={saveZone} disabled={busy || !data || zone === data.timezone}>
            <Icon name="check" size={16} />
            {t("Save time zone")}
          </button>
        </>
      }
    >
      <div className="profile-photo">
        {shown ? (
          <img className="avatar" src={shown} alt="" style={{ width: 96, height: 96 }} />
        ) : (
          <span className="avatar" style={{ width: 96, height: 96, background: avatarColor(me.user.name), fontSize: 36 }}>
            {initials(me.user.name)}
          </span>
        )}
        <div>
          <b>{t("Profile picture")}</b>
          <p className="muted small">{t("Shown in the top bar, menus and lists of your business. JPG or PNG.")}</p>
          <div className="btn-row">
            <button type="button" className="btn btn-sm" onClick={() => file.current?.click()} disabled={busy}>
              <Icon name="upload" size={15} />
              {shown ? t("Change picture") : t("Add a picture")}
            </button>
            {(shown || me.user.photo) && (
              <button type="button" className="btn btn-sm btn-danger-ghost" onClick={remove} disabled={busy}>
                <Icon name="trash" size={15} />
                {t("Remove")}
              </button>
            )}
          </div>
          <input
            ref={file}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) upload(f);
            }}
          />
          {error && <div className="field-err">{error}</div>}
        </div>
      </div>
      <hr className="sep" />
      {data ? (
        <Field
          label={t("Your time zone")}
          error={zoneError}
          hint={t("Your day, and the 10 PM work-report reminder, are counted in it. Now: {zone}.", { zone: data.zone_now })}
        >
          <select className="input" value={zone} onChange={(e) => setZone(e.target.value)}>
            <option value="">
              {t("Same as the business")} ({data.business_zone})
            </option>
            {data.zones.map((z) => (
              <option key={z.name} value={z.name}>
                {z.label}
              </option>
            ))}
          </select>
        </Field>
      ) : (
        !error && <p className="muted">{t("Loading…")}</p>
      )}
    </Modal>
  );
}

export function PasswordModal({ onClose }: { onClose: () => void }) {
  const { t } = useLang();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [show, setShow] = useState(false);
  const [errors, setErrors] = useState<{ current?: string; new?: string; again?: string; other?: string }>({});
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!current) return setErrors({ current: t("Type your current password.") });
    if (!next) return setErrors({ new: t("Type the new password.") });
    if (next !== again) return setErrors({ again: t("The two passwords don't match.") });
    setErrors({});
    setBusy(true);
    try {
      const res = await call<{ me: Me }>("/account/password", { method: "POST", body: { current, new: next } });
      if (res?.me) passwordChanged(res.me.business.username, res.me.user.username, next);
      toast(t("Your password is changed. Other computers and phones must sign in again."));
      onClose();
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      const field = e instanceof ApiError ? e.field : undefined;
      setErrors(field === "current" ? { current: message } : field === "new" ? { new: message } : { other: message });
    } finally {
      setBusy(false);
    }
  };
  const type = show ? "text" : "password";

  return (
    <Modal
      title={t("Change password")}
      sub={t("At least 8 characters, with a letter and a number.")}
      icon="key"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Change password")}
          </button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <Field label={t("Current password")} error={errors.current}>
          <input className="input" type={type} value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" autoFocus />
        </Field>
        <Field label={t("New password")} error={errors.new}>
          <input className="input" type={type} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
        </Field>
        <Field label={t("New password again")} error={errors.again}>
          <input className="input" type={type} value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" />
        </Field>
        <label className="check">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          {t("Show passwords")}
        </label>
        {errors.other && <div className="alert alert-bad">{errors.other}</div>}
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}
