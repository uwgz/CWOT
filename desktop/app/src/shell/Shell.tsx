// The frame: the business's bar on top, the pages on the left, and where you are.
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { call, callBlobUrl, setToken, type Me } from "../api";
import { LANGUAGES, useLang } from "../i18n";
import { avatarColor, initials, today } from "../format";
import Dropdown from "../components/Dropdown";
import Icon from "../components/Icon";
import LanguageMenu from "../components/LanguageMenu";
import WindowControls from "../components/WindowControls";
import Dashboard from "../pages/Dashboard";
import Finance from "../pages/Finance";
import Sales from "../pages/Sales";
import Stock from "../pages/Stock";
import Manufacture from "../pages/Manufacture";
import Surveys from "../pages/Surveys";
import Settings from "../pages/Settings";
import Messages from "../pages/Messages";
import Employees from "../pages/Employees";
import Org from "../pages/Org";
import Reports from "../pages/Reports";
import Documents from "../pages/Documents";
import Notes from "../pages/Notes";
import Notifications from "../pages/Notifications";
import Partners from "../pages/Partners";
import Insights from "../pages/Insights";
import ChatAbout from "../components/ChatAbout";
import { setNavigator } from "./nav";
import { PasswordModal, ProfileModal } from "./Account";
import PageGuard from "../components/PageGuard";
import ClockReminder from "./ClockReminder";
import Live from "./Live";
import { LockBanner, LockedModal, useOfflineLock } from "./OfflineLock";
import { BackOnlineModal, DiscardedModal, GoOfflineModal, OfflineBanner, OutboxModal, useOfflineWork } from "./OfflineWork";
import { checkStillActive, setOwner } from "../offline";
import { toast } from "../components/ui";
import { refreshPages, warm } from "../cache";
import { applyUpdate, onUpdateReady } from "../host";

const COUNTS_EVERY_MS = 60_000;
const WARM_EVERY_MS = 5 * 60_000; // the pages not on screen, loaded again in the background

/** What each page asks the website for when it opens (the same addresses, so what is loaded ahead is what it shows). */
function pagePaths(me: Me, lang: string): string[] {
  const has = (key: string) => me.pages.some((p) => p.key === key);
  let days = "7";
  try {
    days = localStorage.getItem("cw.dashRange") ?? "7";
  } catch {
    /* the default */
  }
  const out: string[] = [];
  if (has("dashboard")) out.push(`/dashboard?days=${days}`);
  if (has("sales")) out.push("/sales?q=&price=&step=");
  if (has("partners")) out.push("/partners?q=&kind=");
  if (has("stock")) out.push("/stock?q=&where=");
  if (has("manufacture")) out.push("/manufacture?days=30");
  if (has("finance")) out.push("/finance?period=7&kind=all&q=");
  if (has("insights")) out.push("/insights");
  if (has("reports")) out.push("/reports", "/work-reports", "/trackers", "/punch?days=14");
  if (has("employees")) out.push("/employees");
  if (has("org")) out.push("/org");
  if (has("documents")) out.push("/documents");
  if (has("surveys")) out.push("/surveys", ...(me.user.role === "admin" ? ["/audits"] : []));
  if (has("notes")) out.push(`/notes?lang=${lang}`);
  if (has("settings")) out.push("/settings");
  return out;
}
// The pages the app has; the server says which ones the person may open.
const BUILT = new Set(["dashboard", "sales", "partners", "stock", "manufacture", "finance", "insights", "reports", "employees", "org", "documents",
  "surveys", "notes", "settings"]);
const RAIL_KEY = "cw.rail";
const RAIL_HIDDEN_KEY = "cw.rail.hidden";
// Pages reached from the top bar (not in the list on the left)
const TOP = { messages: { label: "Messages", icon: "chat" }, notifications: { label: "Notifications", icon: "bell" } } as const;

interface Props {
  me: Me;
  dark: boolean;
  onToggleTheme: () => void;
  onMe: (me: Me) => void;
  onSignOut: (forget?: boolean) => void;
}

function wideRail(): boolean {
  try {
    return localStorage.getItem(RAIL_KEY) === "wide";
  } catch {
    return false;
  }
}

function Avatar({ name, photo, size, onBroken }: { name: string; photo: string | null; size: number; onBroken?: () => void }) {
  return photo ? (
    <img className="avatar" src={photo} alt="" style={{ width: size, height: size }} onError={onBroken} />
  ) : (
    <span className="avatar" style={{ width: size, height: size, background: avatarColor(name), fontSize: size * 0.38 }}>
      {initials(name)}
    </span>
  );
}

export default function Shell({ me, dark, onToggleTheme, onMe, onSignOut }: Props) {
  const { t, lang, setLang } = useLang();
  const first = me.pages.find((p) => BUILT.has(p.key)) ?? me.pages[0];
  const [page, setPage] = useState<string>(first?.key ?? "dashboard");
  const [wide, setWide] = useState(wideRail);
  const [railHidden, setRailHidden] = useState(() => {
    try {
      return localStorage.getItem(RAIL_HIDDEN_KEY) === "1";
    } catch {
      return false;
    }
  });
  const toggleRailHidden = () => {
    const next = !railHidden;
    setRailHidden(next);
    try {
      localStorage.setItem(RAIL_HIDDEN_KEY, next ? "1" : "0");
    } catch {
      /* this time only */
    }
  };
  const [crumb, setCrumb] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const top = page in TOP ? { key: page, ...TOP[page as keyof typeof TOP] } : null;
  const current = top ?? me.pages.find((p) => p.key === page) ?? first;
  const [modal, setModal] = useState<"" | "profile" | "password">("");

  /** Ask for the person, the counts and the pages again (after a change that moves the numbers). */
  /** Work in another branch: a new sign-in for the person's row there; every page then shows that branch. */
  const switchBranch = async (key: string, name: string) => {
    if (offline.session) {
      toast(t("Come back online first (Back online): signing in again needs the internet."), "bad");
      return;
    }
    try {
      const res = await call<{ token: string; me: Me }>(`/branches/${encodeURIComponent(key)}`, { method: "POST", body: {} });
      setToken(res.token);
      onMe(res.me);
      toast(t("You are now in {name}.", { name }));
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  const refreshMe = useCallback(() => {
    call<Me>("/me", { background: true }).then(onMe).catch(() => undefined);
  }, [onMe]);

  /** Open another page of the app ("sales", "messages" …); a page this app doesn't have opens on the website. */
  const go = useCallback(
    (key: string) => {
      if (key in TOP || me.pages.some((p) => p.key === key)) setPage(key);
    },
    [me.pages],
  );

  // every page loaded in the background after sign-in and every few minutes while in sight (not activity)
  const owner = `${me.user.id}@${me.business.username}`;
  const pathsKey = pagePaths(me, lang).join("|");
  useEffect(() => {
    let alive = true;
    let last = 0;
    const run = () => {
      last = Date.now();
      warm(owner, pathsKey.split("|").filter(Boolean), () => alive);
    };
    const start = window.setTimeout(run, 1500); // after the first page has its own answer
    const timer = window.setInterval(() => document.visibilityState === "visible" && run(), WARM_EVERY_MS);
    const back = () => document.visibilityState === "visible" && Date.now() - last > WARM_EVERY_MS && run();
    document.addEventListener("visibilitychange", back);
    return () => {
      alive = false;
      window.clearTimeout(start);
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", back);
    };
  }, [owner, pathsKey]);

  // The numbers on the top bar, now and then (in the background: not activity)
  useEffect(() => {
    const timer = window.setInterval(refreshMe, COUNTS_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [refreshMe]);

  // The person's picture (loaded with the token)
  useEffect(() => {
    let url: string | null = null;
    let alive = true;
    if (me.user.photo) {
      callBlobUrl("/photo").then((u) => {
        url = u;
        if (alive) setPhoto(u);
      });
    } else {
      setPhoto(null);
    }
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [me.user.photo, me.user.photo_version]);

  useEffect(() => setCrumb(""), [page]);

  // Clock in: Reports → Punch (opened afresh, even from Reports)
  const [visit, setVisit] = useState(0);
  const goPunch = () => {
    if (!me.pages.some((p) => p.key === "reports")) return;
    try {
      localStorage.setItem("cw.reports.tab", "punch");
    } catch {
      /* the first tab, then */
    }
    setPage("reports");
    setVisit((v) => v + 1);
  };

  // Another part of the app opens a page (a chat card about an order opens Orders on it): afresh, so its search applies
  useEffect(() => {
    setNavigator(
      (key) => {
        if (!(key in TOP || me.pages.some((p) => p.key === key))) return false;
        setPage(key);
        setVisit((v) => v + 1);
        return true;
      },
      me.business.username,
      page,
    );
    return () => setNavigator(null);
  }, [me.pages, me.business.username, page]);

  // Working offline on this computer (offline.ts): the session and what waits to be sent
  useEffect(() => setOwner(owner), [owner]);
  const offline = useOfflineWork();
  const [offlineModal, setOfflineModal] = useState<"" | "go" | "list" | "back">("");
  const [discardedBy, setDiscardedBy] = useState<string | null>(null);
  const serverLock = me.offline.lock;
  // the website no longer shows this computer's session as active (an administrator ended it): ask, and say so
  useEffect(() => {
    if (!offline.session || (serverLock && serverLock.mine)) return;
    checkStillActive().then((by) => by && setDiscardedBy(by));
  }, [offline.session, serverLock, me]);

  // Someone works offline: everyone else only views (the personal pages stay open)
  const lock = offline.session ? null : serverLock;
  const mainRef = useRef<HTMLElement>(null);
  const [lockedModal, setLockedModal] = useState(false);
  const lastFocusRefresh = useRef(Date.now());

  // a downloaded update (Updater.cs): "Restart to update" — not while offline work waits to be sent
  const [update, setUpdate] = useState<string | null>(null);
  useEffect(() => onUpdateReady(setUpdate), []);

  // keep pages fresh (cache.ts refreshPages): after saves, on coming back, and every minute in sight
  useEffect(() => {
    let others = 0;
    const saved = () => {
      refreshPages(300);
      refreshMe();
      window.clearTimeout(others);
      others = window.setTimeout(() => warm(owner, pathsKey.split("|").filter(Boolean)), 1500);
    };
    let hiddenAt = 0;
    const seen = () => {
      if (document.visibilityState === "hidden") {
        hiddenAt = Date.now();
        return;
      }
      if (hiddenAt && Date.now() - hiddenAt > 15_000) {
        refreshPages(0);
        refreshMe();
      }
      hiddenAt = 0;
    };
    const focus = () => {
      // (the window was behind another one: visibilitychange doesn't fire for that)
      if (Date.now() - lastFocusRefresh.current > 30_000) {
        lastFocusRefresh.current = Date.now();
        refreshPages(0);
        refreshMe();
      }
    };
    const minute = window.setInterval(() => document.visibilityState === "visible" && refreshPages(0), 60_000);
    window.addEventListener("cw-saved", saved);
    document.addEventListener("visibilitychange", seen);
    window.addEventListener("focus", focus);
    return () => {
      window.clearTimeout(others);
      window.clearInterval(minute);
      window.removeEventListener("cw-saved", saved);
      document.removeEventListener("visibilitychange", seen);
      window.removeEventListener("focus", focus);
    };
  }, [owner, pathsKey, refreshMe]);

  const showLocked = useCallback(() => setLockedModal(true), []);
  const lockedHere = Boolean(lock && !lock.mine && !["messages", "notifications", "documents"].includes(page));
  useOfflineLock(mainRef, lockedHere, showLocked, `${page}.${visit}`);
  useEffect(() => {
    const again = () => refreshMe();
    window.addEventListener("cw-offline-lock", again);
    return () => window.removeEventListener("cw-offline-lock", again);
  }, [refreshMe]);


  const toggleRail = () => {
    const next = !wide;
    setWide(next);
    try {
      localStorage.setItem(RAIL_KEY, next ? "wide" : "narrow");
    } catch {
      /* this time only */
    }
  };

  const pageLabel = (key: string, label: string) => t(label) || key;

  return (
    <div className={`shell${wide ? " shell-wide" : ""}${railHidden ? " shell-norail" : ""}`}>
      <header className="topbar drag">
        <div className="topbar-business">
          {/* as on the website: the business's own logo, else CountWell One's with its name */}
          {me.business.logo ? (
            <img className="topbar-logo topbar-own-logo" src={me.business.logo} alt={me.business.name} />
          ) : (
            <>
              <img className="topbar-logo topbar-cw" src="./countwell.svg" alt="" />
              <span className="topbar-name">CountWell One</span>
            </>
          )}
          <span className="topbar-sep" />
          <span className="topbar-name topbar-biz">{me.business.name}</span>
          <span className="topbar-user">@{me.business.username}</span>
          {(me.branches?.length ?? 0) > 1 && me.branch && (
            <span className="topbar-user" title={t("Branch: {name}", { name: me.branch.name })}>b · {me.branch.key}</span>
          )}
        </div>
        <div className="topbar-actions">
          <LanguageMenu buttonClass="bar-btn bar-lang bar-extra" />
          <button type="button" className="bar-btn bar-extra" onClick={onToggleTheme} data-tip={t("Day / night mode")} aria-label={t("Day / night mode")}>
            <Icon name={dark ? "sun" : "moon"} size={19} />
          </button>
          <button type="button" className={`bar-btn bar-extra${page === "messages" ? " on" : ""}`} onClick={() => setPage("messages")} data-tip={t("Messages")} aria-label={t("Messages")}>
            <Icon name="chat" size={19} />
            {me.counts.messages > 0 && <span className="bar-badge">{me.counts.messages > 99 ? "99+" : me.counts.messages}</span>}
          </button>
          <button
            type="button"
            className={`bar-btn bar-extra${page === "notifications" ? " on" : ""}`}
            onClick={() => setPage("notifications")}
            data-tip={t("Notifications")}
            aria-label={t("Notifications")}
          >
            <Icon name="bell" size={19} />
            {me.counts.notifications > 0 && (
              <span className="bar-badge">{me.counts.notifications > 99 ? "99+" : me.counts.notifications}</span>
            )}
          </button>
          <Dropdown
            buttonClass="bar-person"
            label={me.user.name}
            panelClass="dd-account"
            button={() => (
              <>
                <span className="bar-person-pic">
                  <Avatar name={me.user.name} photo={photo} size={30} onBroken={() => setPhoto(null)} />
                  {update && <i className="update-dot" aria-label={t("A new version is ready")} />}
                  {/* a narrow window: messages and notifications are in this menu, so their count shows here */}
                  {me.counts.messages + me.counts.notifications > 0 && <i className="bar-extra-dot">{Math.min(me.counts.messages + me.counts.notifications, 99)}</i>}
                </span>
                <span className="bar-person-name">{me.user.first_name}</span>
              </>
            )}
          >
            {(close) => (
              <>
                <div className="dd-person">
                  <Avatar name={me.user.name} photo={photo} size={44} onBroken={() => setPhoto(null)} />
                  <div>
                    <b>{me.user.name}</b>
                    <small>
                      @{me.user.username} · {t(me.user.role_label)}
                    </small>
                  </div>
                </div>
                {/* a narrow window: the top bar's buttons move here, so the business name stays */}
                <div className="dd-extra">
                  <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setPage("messages"); }}>
                    <Icon name="chat" size={18} />
                    <span className="grow">{t("Messages")}</span>
                    {me.counts.messages > 0 && <span className="dd-count">{me.counts.messages > 99 ? "99+" : me.counts.messages}</span>}
                  </button>
                  <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setPage("notifications"); }}>
                    <Icon name="bell" size={18} />
                    <span className="grow">{t("Notifications")}</span>
                    {me.counts.notifications > 0 && <span className="dd-count">{me.counts.notifications > 99 ? "99+" : me.counts.notifications}</span>}
                  </button>
                  <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); onToggleTheme(); }}>
                    <Icon name={dark ? "sun" : "moon"} size={18} />
                    {dark ? t("Day mode") : t("Night mode")}
                  </button>
                  <div className="dd-item dd-icon dd-langs">
                    <Icon name="globe" size={18} />
                    {Object.entries(LANGUAGES).map(([code, name]) => (
                      <button key={code} type="button" lang={code} className={`dd-lang${code === lang ? " on" : ""}`} onClick={() => { close(); setLang(code); }}>
                        {name}
                      </button>
                    ))}
                  </div>
                  <hr className="dd-sep" />
                </div>
                <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setModal("profile"); }}>
                  <Icon name="user" size={18} />
                  {t("Profile")}
                </button>
                {update && (
                  <button
                    type="button"
                    role="menuitem"
                    className="dd-item dd-icon dd-update"
                    onClick={() => {
                      close();
                      if (offline.waiting.length) toast(t("Send what is waiting first (Back online), then restart."), "bad");
                      else applyUpdate();
                    }}
                  >
                    <Icon name="refresh" size={18} />
                    <span className="grow">{t("Restart to update")}</span>
                    <small className="dd-update-v">{update}</small>
                  </button>
                )}
                <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setModal("password"); }}>
                  <Icon name="key" size={18} />
                  {t("Change password")}
                </button>
                {offline.session ? (
                  <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setOfflineModal("back"); }}>
                    <Icon name="send" size={18} />
                    {t("Back online")}
                  </button>
                ) : (
                  me.offline.allowed &&
                  !serverLock && (
                    <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); setOfflineModal("go"); }}>
                      <Icon name="globe" size={18} />
                      {t("Work offline")}
                    </button>
                  )
                )}
                {(me.branches ?? []).filter((b) => !b.here).map((b) => (
                  <button key={b.key} type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); switchBranch(b.key, b.name); }}>
                    <Icon name="building" size={18} />
                    <span className="grow">{t("Switch to {name}", { name: b.name })}</span>
                  </button>
                ))}
                <button type="button" role="menuitem" className="dd-item dd-icon" onClick={() => { close(); if (offline.session) toast(t("Come back online first (Back online): signing in again needs the internet."), "bad"); else onSignOut(true); }}>
                  <Icon name="swap" size={18} />
                  {t("Switch business")}
                </button>
                <button type="button" role="menuitem" className="dd-item dd-icon dd-danger" onClick={() => { close(); if (offline.session) toast(t("Come back online first (Back online): signing in again needs the internet."), "bad"); else onSignOut(); }}>
                  <Icon name="logout" size={18} />
                  {t("Sign out")}
                </button>
              </>
            )}
          </Dropdown>
          <WindowControls onBar />
        </div>
      </header>

      <nav className="rail" aria-label="Pages">
        {me.pages.map((p, i) => {
          const on = p.key === current?.key;
          return (
            <Fragment key={p.key}>
              {i > 0 && p.group !== me.pages[i - 1].group && <hr className="rail-divider" />}
              <button
                type="button"
                className={`rail-item${on ? " on" : ""}`}
                onClick={() => setPage(p.key)}
                aria-current={on ? "page" : undefined}
                data-tip={wide ? undefined : pageLabel(p.key, p.label)}
              >
                <Icon name={p.icon} size={21} />
                <span className="rail-label">{pageLabel(p.key, p.label)}</span>
                {(p.badge ?? 0) > 0 && (
                  <span className="rail-badge" data-tip={t("Not seen by an administrator yet")}>
                    {(p.badge ?? 0) > 99 ? "99+" : p.badge}
                  </span>
                )}
              </button>
            </Fragment>
          );
        })}
      </nav>

      <div className="crumbs">
        <button
          type="button"
          className={`crumb-menu${railHidden ? " on" : ""}`}
          onClick={toggleRailHidden}
          aria-pressed={railHidden}
          aria-label={t("Hide or show the side menu")}
          data-tip={t("Hide or show the side menu")}
        >
          <Icon name="sidebar" size={19} />
        </button>
        <button type="button" className="crumb-menu" onClick={toggleRail} aria-label={t("Open the menu")} data-tip={t("Open the menu")}>
          <Icon name="menu" size={20} />
        </button>
        <span className="muted">{me.business.name}</span>
        <span className="crumb-sep">›</span>
        <b>{current ? pageLabel(current.key, current.label) : ""}</b>
        {crumb && <span className="muted crumb-extra"> — {crumb}</span>}
        <span className="crumb-date muted">{today()}</span>
      </div>

      <main className="content" key={`${page}.${visit}`} ref={mainRef}>
        {offline.session ? (
          <OfflineBanner session={offline.session} waiting={offline.waiting.length} onList={() => setOfflineModal("list")} onBack={() => setOfflineModal("back")} />
        ) : (
          lock && <LockBanner lock={lock} admin={me.user.role === "admin"} onSettings={() => go("settings")} />
        )}
        <PageGuard
          title={t("This page couldn't be shown")}
          text={t("Something in its data was unexpected. Make sure the website has the latest CountWell One, then try again.")}
          again={t("Try again")}
        >
        {current?.key === "dashboard" ? (
          <Dashboard me={me} onCrumb={setCrumb} go={go} />
        ) : current?.key === "sales" ? (
          <Sales me={me} onCrumb={setCrumb} refreshMe={refreshMe} go={go} />
        ) : current?.key === "partners" ? (
          <Partners me={me} onCrumb={setCrumb} />
        ) : current?.key === "insights" ? (
          <Insights me={me} onCrumb={setCrumb} go={go} />
        ) : current?.key === "stock" ? (
          <Stock me={me} onCrumb={setCrumb} refreshMe={refreshMe} />
        ) : current?.key === "manufacture" ? (
          <Manufacture me={me} onCrumb={setCrumb} />
        ) : current?.key === "finance" ? (
          <Finance me={me} onCrumb={setCrumb} go={go} refreshMe={refreshMe} />
        ) : current?.key === "reports" ? (
          <Reports me={me} onCrumb={setCrumb} refreshMe={refreshMe} />
        ) : current?.key === "documents" ? (
          <Documents me={me} onCrumb={setCrumb} />
        ) : current?.key === "notes" ? (
          <Notes me={me} onCrumb={setCrumb} />
        ) : current?.key === "employees" ? (
          <Employees me={me} onCrumb={setCrumb} go={go} refreshMe={refreshMe} />
        ) : current?.key === "org" ? (
          <Org me={me} onCrumb={setCrumb} go={go} />
        ) : current?.key === "messages" ? (
          <Messages onCrumb={setCrumb} refreshMe={refreshMe} />
        ) : current?.key === "notifications" ? (
          <Notifications me={me} onCrumb={setCrumb} refreshMe={refreshMe} go={go} />
        ) : current?.key === "surveys" ? (
          <Surveys me={me} onCrumb={setCrumb} />
        ) : current?.key === "settings" ? (
          <Settings me={me} onCrumb={setCrumb} refreshMe={refreshMe} />
        ) : current ? (
          <div className="not-ready">
            <span className="not-ready-icon">
              <Icon name={current.icon} size={56} />
            </span>
            <h1>{pageLabel(current.key, current.label)}</h1>
            <p className="muted">{t("This page needs a newer CountWell One app. Update the app to open it.")}</p>
          </div>
        ) : null}
        </PageGuard>
      </main>
      <ClockReminder me={me} onPunch={() => goPunch()} refreshMe={refreshMe} />
      <Live onRefresh={refreshMe} paused={Boolean(offline.session)} />
      <ChatAbout />
      {lockedModal && lock && <LockedModal lock={lock} onClose={() => setLockedModal(false)} />}
      {offlineModal === "go" && (
        <GoOfflineModal
          me={{ name: me.user.name }}
          prepare={() => warm(owner, pagePaths(me, lang))}
          onClose={() => setOfflineModal("")}
          onStarted={() => {
            setOfflineModal("");
            refreshMe();
          }}
        />
      )}
      {offlineModal === "list" && <OutboxModal waiting={offline.waiting} onClose={() => setOfflineModal("")} />}
      {offlineModal === "back" && (
        <BackOnlineModal
          onClose={() => setOfflineModal("")}
          onDone={() => {
            refreshMe();
            warm(owner, pagePaths(me, lang));
          }}
        />
      )}
      {discardedBy && (
        <DiscardedModal
          by={discardedBy}
          onClose={() => {
            setDiscardedBy(null);
            refreshMe();
            warm(owner, pagePaths(me, lang));
          }}
        />
      )}
      {modal === "profile" && <ProfileModal me={me} photo={photo} onClose={() => setModal("")} onChanged={refreshMe} />}
      {modal === "password" && <PasswordModal onClose={() => setModal("")} />}
    </div>
  );
}
