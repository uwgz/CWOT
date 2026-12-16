// Sign in: business, username and password, then the emailed code.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, call, type BusinessCard, type Me } from "../api";
import { API_BASE, canKeepPassword, openExternal, rememberSignIn, savedSignIn } from "../host";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import { avatarColor, initials } from "../format";
import AuthLayout, { AuthField } from "./AuthLayout";

const BUSINESS_KEY = "cw.business";
const DEVICE = "Windows desktop app";

type Step = "business" | "password" | "code";

interface Props {
  notice?: string;
  dark: boolean;
  onToggleTheme: () => void;
  onSignedIn: (token: string, me: Me) => void;
}

function remembered(): string {
  try {
    return localStorage.getItem(BUSINESS_KEY) ?? "";
  } catch {
    return "";
  }
}

/** Six boxes, one per digit; the real field lies invisibly on top, so typing and pasting work. */
function CodeBoxes({ value, onChange, bad }: { value: string; onChange: (v: string) => void; bad: boolean }) {
  const [focused, setFocused] = useState(true);
  return (
    <div className="cw-code">
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <div
          key={i}
          className={`cw-code-box${bad ? " bad" : ""}${focused && i === Math.min(value.length, 5) ? " on" : ""}`}
        >
          {value[i] ?? ""}
        </div>
      ))}
      <input
        id="code"
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={6}
        autoFocus
        aria-describedby="codeError"
      />
    </div>
  );
}

export default function SignIn({ notice, dark, onToggleTheme, onSignedIn }: Props) {
  const { t, tm } = useLang();
  const [step, setStep] = useState<Step>("business");
  const [business, setBusiness] = useState<BusinessCard | null>(null);
  const [businessName, setBusinessName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  // Remember the username and password on this computer (the Windows app keeps them encrypted by Windows)
  const [keep, setKeep] = useState(() => {
    try {
      return localStorage.getItem("cw.keepSignIn") !== "0";
    } catch {
      return true;
    }
  });
  const signInButton = useRef<HTMLButtonElement>(null);
  const [code, setCode] = useState("");
  const [challenge, setChallenge] = useState("");
  const [email, setEmail] = useState("");
  const [info, setInfo] = useState<string | null>(null);
  const [signedOut, setSignedOut] = useState<string | undefined>(() =>
    notice === "idle"
      ? t("You were signed out after {minutes} minutes without activity, to keep your money safe. Sign in again to continue where you were.", { minutes: 60 })
      : notice,
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const started = useRef(false);

  // Signed in to a business before on this computer: start at its username and password
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const last = remembered();
    if (last) findBusiness(last, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  function findBusiness(name: string, quiet = false) {
    return run(async () => {
      try {
        const res = await call<{ business: BusinessCard }>("/auth/business", {
          method: "POST",
          body: { business: name.trim() },
        });
        setBusiness(res.business);
        try {
          localStorage.setItem(BUSINESS_KEY, res.business.username);
        } catch {
          /* not remembered */
        }
        const saved = await savedSignIn(res.business.username);
        setUsername(saved?.username ?? "");
        setPassword(saved?.password ?? "");
        setStep("password");
        if (saved?.username && saved.password) setTimeout(() => signInButton.current?.focus(), 60);   // Enter signs in
      } catch (e) {
        if (!quiet) throw e;
      }
    });
  }

  const submitBusiness = (e: FormEvent) => {
    e.preventDefault();
    setSignedOut(undefined);
    if (businessName.trim()) findBusiness(businessName);
    else setError(t("Please enter your business username."));
  };

  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    if (!business) return;
    setSignedOut(undefined);
    if (!username.trim() || !password) {
      setError(t(!username.trim() ? "Please enter your username." : "Please enter your password."));
      return;
    }
    run(async () => {
      const res = await call<{ challenge: string; email: string; message: string | null }>("/auth/password", {
        method: "POST",
        body: { business: business.username, username, password, device: DEVICE },
      });
      rememberSignIn(business.username, username, password, keep);   // the password was right: keep it for next time
      setChallenge(res.challenge);
      setEmail(res.email);
      setInfo(res.message);
      setPassword("");
      setCode("");
      setStep("code");
    });
  };

  const sendCode = (value: string) =>
    run(async () => {
      try {
        const res = await call<{ token: string; me: Me }>("/auth/code", {
          method: "POST",
          body: { challenge, code: value, device: DEVICE },
        });
        onSignedIn(res.token, res.me);
      } catch (err) {
        setCode("");
        if (err instanceof ApiError && err.status === 410) {
          setStep("password");
          setInfo(null);
        }
        throw err;
      }
    });

  const typeCode = (value: string) => {
    if (error) setError(null);
    setCode(value);
    if (value.length === 6 && !busy) sendCode(value); // the 6th digit signs in by itself
  };

  const resend = () =>
    run(async () => {
      const res = await call<{ challenge: string; message: string }>("/auth/resend", {
        method: "POST",
        body: { challenge },
      });
      setChallenge(res.challenge);
      setInfo(res.message);
    });

  const changeBusiness = () => {
    setBusiness(null);
    setBusinessName("");
    setStep("business");
    setInfo(null);
    setError(null);
    try {
      localStorage.removeItem(BUSINESS_KEY);
    } catch {
      /* fine */
    }
  };

  const needAccount = t("Need an account? Ask your business administrator to create one for you.");
  const foot =
    step === "business" ? (
      <>
        {needAccount}
        <span className="cw-foot-line">
          {t("Your own money?")}{" "}
          <button type="button" className="cw-link" onClick={() => openExternal(`${API_BASE}/private/login`)}>
            {t("CountWell Personal")}
          </button>
        </span>
      </>
    ) : step === "code" ? (
      <button type="button" className="cw-link" onClick={() => setStep("password")}>
        ← {t("Back to sign in")}
      </button>
    ) : (
      needAccount
    );

  return (
    <AuthLayout
      dark={dark}
      onToggleTheme={onToggleTheme}
      step={step === "business" ? 1 : step === "password" ? 2 : undefined}
      business={step === "business" ? null : business}
      signedOut={signedOut}
      foot={foot}
    >
      {step === "business" && (
        <form onSubmit={submitBusiness} noValidate autoComplete="off">
          <h1 className="cw-h1 cw-h1-gap">{t("Sign in to your business")}</h1>
          <AuthField
            id="business"
            label={t("Business username")}
            icon="building"
            value={businessName}
            onChange={setBusinessName}
            placeholder={t("e.g. onetransport")}
            autoComplete="organization"
            autoFocus
          />
          <div className="cw-err" role="alert">
            {error}
          </div>
          <button className="cw-primary" type="submit" disabled={busy}>
            {busy ? t("Checking…") : t("Continue")} {!busy && <Icon name="arrow" size={18} />}
          </button>
        </form>
      )}

      {step === "password" && business && (
        <form onSubmit={submitPassword} noValidate autoComplete="off">
          <h1 className="cw-h1 cw-h1-gap">{t("Welcome back")}</h1>
          <div className="cw-biz">
            <span className="cw-avatar" style={{ background: avatarColor(business.name) }}>
              {initials(business.name)}
            </span>
            <div>
              <b>{business.name}</b>
              <small>@{business.username}</small>
            </div>
            <button type="button" className="cw-link cw-biz-change" onClick={changeBusiness}>
              {t("Change")}
            </button>
          </div>
          <AuthField
            id="username"
            label={t("Username")}
            icon="user"
            value={username}
            onChange={setUsername}
            placeholder={t("e.g. jody.d")}
            autoComplete="username"
            autoFocus
          />
          <AuthField
            id="password"
            label={t("Password")}
            icon="lock"
            type="password"
            value={password}
            onChange={setPassword}
            placeholder="••••••••"
            autoComplete="current-password"
          />
          <div className="cw-forgot">
            {canKeepPassword() && (
              <label className="cw-keep">
                <input
                  type="checkbox"
                  checked={keep}
                  onChange={(e) => {
                    setKeep(e.target.checked);
                    try {
                      localStorage.setItem("cw.keepSignIn", e.target.checked ? "1" : "0");
                    } catch {
                      /* fine */
                    }
                    if (!e.target.checked) rememberSignIn(business.username, username, "", false);   // forget it now
                  }}
                />
                {t("Remember me on this computer")}
              </label>
            )}
            <button
              type="button"
              className="cw-link"
              onClick={() => openExternal(`${API_BASE}/${business.username}/login/forgot/`)}
            >
              {t("Forgot password?")}
            </button>
          </div>
          <div className="cw-err" role="alert">
            {error}
          </div>
          <button className="cw-primary" type="submit" disabled={busy} ref={signInButton}>
            {busy ? t("Signing in…") : t("Sign in")}
          </button>
        </form>
      )}

      {step === "code" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (code.length === 6) sendCode(code);
          }}
          noValidate
          autoComplete="off"
        >
          <div className="cw-lock">
            <Icon name="lock" size={28} />
          </div>
          <h1 className="cw-h1 cw-center">{t("Check your email")}</h1>
          <p className="cw-sub cw-center">
            {tm("We sent a 6-digit code to {email}. Enter it to finish signing in. It works for {minutes} minutes.", {
              email: <b key="e">{email}</b>,
              minutes: "10",
            })}
          </p>
          {info && (
            <div className="cw-note">
              <Icon name="info" size={16} />
              <span>{info}</span>
            </div>
          )}
          <div className="cw-field">
            <label htmlFor="code">{t("Code")}</label>
            <CodeBoxes value={code} onChange={typeCode} bad={Boolean(error)} />
          </div>
          <div className="cw-err cw-err-code" id="codeError" role="alert">
            {error}
          </div>
          <button className="cw-primary" type="submit" disabled={busy || code.length !== 6}>
            {busy ? t("Checking…") : t("Sign in")}
          </button>
          <p className="cw-resend">
            {tm("Nothing after a minute? Look in {spam}, or {resend}.", {
              spam: <b key="s">{t("Spam")}</b>,
              resend: (
                <button key="r" type="button" className="cw-link" onClick={resend} disabled={busy}>
                  {t("send a new code")}
                </button>
              ),
            })}
          </p>
        </form>
      )}
    </AuthLayout>
  );
}
