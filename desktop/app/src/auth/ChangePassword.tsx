// A temporary password must be replaced before anything else.
import { useState, type FormEvent } from "react";
import { ApiError, call, type Me } from "../api";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import AuthLayout, { AuthField } from "./AuthLayout";
import { passwordChanged } from "../host";

interface Props {
  me: Me;
  dark: boolean;
  onToggleTheme: () => void;
  onDone: (me: Me) => void;
  onSignOut: () => void;
}

export default function ChangePassword({ me, dark, onToggleTheme, onDone, onSignOut }: Props) {
  const { t } = useLang();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [errors, setErrors] = useState<{ current?: string; new?: string; again?: string; other?: string }>({});
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!again) {
      setErrors({ again: t("Type the new password again.") });
      return;
    }
    if (next !== again) {
      setErrors({ again: "The two passwords don't match." });
      return;
    }
    setBusy(true);
    setErrors({});
    try {
      const res = await call<{ me: Me }>("/account/password", { method: "POST", body: { current, new: next } });
      passwordChanged(res.me.business.username, res.me.user.username, next);
      onDone(res.me);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Something went wrong. Try again.";
      const field = err instanceof ApiError ? err.field : undefined;
      if (field === "current") setErrors({ current: message });
      else if (field === "new") setErrors({ new: message });
      else setErrors({ other: message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      dark={dark}
      onToggleTheme={onToggleTheme}
      business={me.business}
      foot={
        <>
          {t("Not you?")}{" "}
          <button type="button" className="cw-link" onClick={onSignOut}>
            {t("Sign out")}
          </button>
        </>
      }
    >
      <form onSubmit={submit} noValidate autoComplete="off">
        <h1 className="cw-h1">{t("Choose your password")}</h1>
        <p className="cw-sub">
          Signed in to <b>{me.business.name}</b> as @{me.user.username}.
        </p>
        <div className="cw-note">
          <Icon name="key" size={18} />
          <span>{t("You signed in with a temporary password. Choose your own password to continue.")}</span>
        </div>
        <AuthField
          id="current"
          label={t("Current or temporary password")}
          icon="lock"
          type="password"
          value={current}
          onChange={setCurrent}
          autoComplete="current-password"
          autoFocus
          error={errors.current}
        />
        <AuthField
          id="new"
          label={t("New password")}
          icon="lock"
          type="password"
          value={next}
          onChange={setNext}
          autoComplete="new-password"
          error={errors.new}
        />
        <ul className="cw-rules">
          <li>
            <Icon name="check" size={14} />
            {t("At least 8 characters")}
          </li>
          <li>
            <Icon name="check" size={14} />
            {t("Includes a letter and a number")}
          </li>
        </ul>
        <AuthField
          id="again"
          label={t("Confirm new password")}
          icon="lock"
          type="password"
          value={again}
          onChange={setAgain}
          autoComplete="new-password"
          error={errors.again}
        />
        <div className="cw-err" role="alert">
          {errors.other}
        </div>
        <button className="cw-primary" type="submit" disabled={busy}>
          {busy ? t("Saving…") : t("Save password")}
        </button>
      </form>
    </AuthLayout>
  );
}
