import { useCallback, useEffect, useState } from "react";
import { FluentProvider } from "@fluentui/react-components";
import { call, getToken, onSignedOut, setToken, type Me } from "./api";
import { darkTheme, lightTheme } from "./theme";
import { useTheme } from "./prefs";
import { useActivity } from "./session";
import { LanguageProvider } from "./i18n";
import SignIn from "./auth/SignIn";
import ChangePassword from "./auth/ChangePassword";
import Shell from "./shell/Shell";
import Logo from "./components/Logo";
import WindowControls from "./components/WindowControls";
import { setChromeColor } from "./host";
import { applyBusinessColors } from "./brand";
import { setCurrency } from "./format";
import { clearCache } from "./cache";
import { workingOffline } from "./offline";
import TipLayer from "./components/TipLayer";
import ContextMenuLayer from "./components/ContextMenu";
import { ToastLayer } from "./components/ui";

type State = { phase: "loading" } | { phase: "signedOut"; message?: string } | { phase: "signedIn"; me: Me };

function Main() {
  const { dark, toggle } = useTheme();
  const [state, setState] = useState<State>(() => (getToken() ? { phase: "loading" } : { phase: "signedOut" }));

  // Already signed in from last time? Ask who we are.
  useEffect(() => {
    if (state.phase !== "loading") return;
    call<Me>("/me")
      .then((me) => setState({ phase: "signedIn", me }))
      .catch((e) => setState({ phase: "signedOut", message: e.status === 401 ? e.message : undefined }));
  }, [state.phase]);

  useEffect(
    () =>
      onSignedOut((message) => {
        clearCache();
        setState({ phase: "signedOut", message });
      }),
    [],
  );

  const signOut = useCallback(async (message?: string, forgetBusiness = false) => {
    if (forgetBusiness) {
      try {
        localStorage.removeItem("cw.business"); // Switch business: start at "which business?"
      } catch {
        /* fine */
      }
    }
    try {
      await call("/auth/logout", { method: "POST" });
    } catch {
      /* already signed out on the server */
    }
    setToken(null);
    clearCache();
    setState({ phase: "signedOut", message });
  }, []);

  // (not while working offline: signing in again needs the internet — offline.ts)
  useActivity(state.phase === "signedIn", () => !workingOffline() && signOut("idle"));

  // Amounts in the business's currency: 12.50 USD, 46,000 RWF (format.ts) — before the pages draw
  if (state.phase === "signedIn") setCurrency(state.me.business.currency);

  // The business's own colours, once we know the business
  const css = state.phase === "signedIn" ? state.me.business.css : null;
  useEffect(() => applyBusinessColors(css), [css?.[0], css?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  // The thin strip above the page (to grab the window's top edge) matches what is under it
  const inShell = state.phase === "signedIn" && !state.me.user.must_change_password;
  useEffect(() => {
    const value = getComputedStyle(document.documentElement).getPropertyValue(inShell ? "--c-bar" : "--c-canvas").trim();
    setChromeColor(/^#[0-9a-f]{6}$/i.test(value) ? value : dark ? "#1a1b1e" : "#f3f4f6");
  }, [inShell, dark, css?.[0], css?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  const gotMe = useCallback((me: Me) => setState({ phase: "signedIn", me }), []);

  const signedIn = (token: string, me: Me) => {
    setToken(token);
    setState({ phase: "signedIn", me });
  };

  let content;
  if (state.phase === "loading") {
    content = (
      <div className="splash">
        <div className="titlebar-space drag" />
        <WindowControls />
        <Logo size={56} />
      </div>
    );
  } else if (state.phase === "signedOut") {
    content = <SignIn notice={state.message} dark={dark} onToggleTheme={toggle} onSignedIn={signedIn} />;
  } else if (state.me.user.must_change_password) {
    content = (
      <ChangePassword me={state.me} dark={dark} onToggleTheme={toggle} onDone={gotMe} onSignOut={() => signOut()} />
    );
  } else {
    content = (
      <Shell
        me={state.me}
        dark={dark}
        onToggleTheme={toggle}
        onMe={gotMe}
        onSignOut={(forget) => signOut(undefined, forget)}
      />
    );
  }

  return (
    <FluentProvider theme={dark ? darkTheme : lightTheme} className="app-root">
      {content}
      <TipLayer />
      <ContextMenuLayer />
      <ToastLayer />
    </FluentProvider>
  );
}

export default function App() {
  return (
    <LanguageProvider>
      <Main />
    </LanguageProvider>
  );
}
