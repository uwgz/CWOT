// Sign-in pages, drawn like the website's: logo top left, About / language / day-night top right, one card.
import { useState, type ReactNode } from "react";
import type { BusinessCard } from "../api";
import { API_BASE, IN_WINDOWS_APP, openExternal } from "../host";
import { useLang } from "../i18n";
import LanguageMenu from "../components/LanguageMenu";
import Icon from "../components/Icon";
import Logo from "../components/Logo";
import WindowControls from "../components/WindowControls";

interface Props {
  dark: boolean;
  onToggleTheme: () => void;
  /** 1 or 2: the step bar (business, then username and password). None: no bar (the code, a new password). */
  step?: 1 | 2;
  /** Once the business is known, its own logo (when it has one) replaces CountWell One's. */
  business?: BusinessCard | null;
  /** The red "signed out" line at the top of the card. */
  signedOut?: string;
  foot: ReactNode;
  children: ReactNode;
}

export default function AuthLayout({ dark, onToggleTheme, step, business, signedOut, foot, children }: Props) {
  const { t } = useLang();
  const home = () => openExternal(`${API_BASE}/`);

  return (
    <div className={`cw-auth${IN_WINDOWS_APP ? " in-app" : ""}`}>
      {/* the top of the window: drag it to move the window (it has no Windows title bar) */}
      <div className="titlebar-space drag" />
      <WindowControls />
      <div className="cw-corner-left no-drag">
        <Logo onClick={home} />
      </div>
      <div className="cw-corner-right no-drag">
        <button type="button" className="cw-about" onClick={home}>
          {t("About CountWell One")}
        </button>
        <LanguageMenu buttonClass="cw-chip cw-lang-btn" />
        <button
          type="button"
          className="cw-chip cw-icon-btn"
          onClick={onToggleTheme}
          aria-label={t("Day / night mode")}
          title={t("Day / night mode")}
        >
          <Icon name={dark ? "sun" : "moon"} size={18} />
        </button>
      </div>

      <section className="cw-stage">
        <div className="cw-card">
          <div className="cw-brand">
            {business?.logo ? (
              <>
                <img className="cw-brand-logo" src={business.logo} alt="" />
                <div>
                  {business.name}
                  <small>{t("on CountWell One")}</small>
                </div>
              </>
            ) : (
              <>
                <img className="cw-brand-mark" src="./countwell.svg" alt="" />
                <div>
                  CountWell One
                  <small>{t("Your business accountant")}</small>
                </div>
              </>
            )}
          </div>
          {step && (
            <div className="cw-steps" aria-hidden="true">
              <i className="on" />
              <i className={step >= 2 ? "on" : ""} />
            </div>
          )}
          {signedOut && (
            <div role="alert" className="cw-alert">
              <Icon name="clock" size={16} />
              <span>{signedOut}</span>
            </div>
          )}
          <div className="cw-pop" key={`${step ?? "x"}`}>
            {children}
          </div>
          <div className="cw-foot">{foot}</div>
        </div>
      </section>
    </div>
  );
}

/** A box with an icon, a field and (for passwords) the eye button, like the website's sign-in fields. */
export function AuthField(props: {
  id: string;
  label: string;
  icon: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "password";
  placeholder?: string;
  autoComplete?: string;
  autoFocus?: boolean;
  error?: string | null;
}) {
  const { t } = useLang();
  const [shown, setShown] = useState(false);
  const password = props.type === "password";
  return (
    <div className="cw-field">
      <label htmlFor={props.id}>{props.label}</label>
      <div className={`cw-input${props.error ? " cw-input-bad" : ""}`}>
        <Icon name={props.icon} size={18} />
        <input
          id={props.id}
          type={password && !shown ? "password" : "text"}
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
          placeholder={props.placeholder}
          autoComplete={props.autoComplete ?? "off"}
          autoFocus={props.autoFocus}
          spellCheck={false}
          autoCapitalize="none"
        />
        {password && (
          <button type="button" className="cw-eye" onClick={() => setShown(!shown)} aria-label={t("Show or hide password")}>
            <Icon name={shown ? "eye_off" : "eye"} size={18} />
          </button>
        )}
      </div>
      {props.error && <div className="cw-field-err">{props.error}</div>}
    </div>
  );
}
