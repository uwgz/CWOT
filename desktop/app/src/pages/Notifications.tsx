// Notifications: new first; opening one marks it read and goes to its page.
import { useCallback, useEffect, useState } from "react";
import { call, type Me } from "../api";
import { useLang } from "../i18n";
import { ago } from "../format";
import Icon from "../components/Icon";
import { Card, Confirm, PageHead, toast } from "../components/ui";

interface Note {
  id: number;
  title: string;
  body: string;
  kind: string;
  icon: string | null;
  color: string | null;
  read: boolean;
  at: string | null;
  page?: string;
  web?: string;
}

const COLORS: Record<string, string> = {
  red: "#ef4444", bad: "#ef4444", orange: "#f97316", amber: "#f59e0b", warn: "#f59e0b", yellow: "#eab308",
  green: "#10b981", good: "#10b981", blue: "#3b82f6", info: "#3b82f6", purple: "#8b5cf6", sky: "#0ea5e9", slate: "#64748b",
};

export default function Notifications({ onCrumb, refreshMe, go }: {
  me: Me;
  onCrumb: (text: string) => void;
  refreshMe: () => void;
  go: (page: string) => void;
}) {
  const { t, lang } = useLang();
  const [items, setItems] = useState<Note[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [clearing, setClearing] = useState(false);

  const load = useCallback((background = false) => {
    setLoading(true);
    return call<{ items: Note[] }>("/notifications", { background })
      .then((d) => {
        setItems(d.items);
        setError("");
      })
      .catch((e) => !background && setError((e as Error).message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(() => load(true), 60_000);
    return () => window.clearInterval(timer);
  }, [load]);

  const unread = (items ?? []).filter((n) => !n.read);
  const earlier = (items ?? []).filter((n) => n.read);
  useEffect(() => onCrumb(items ? (unread.length ? t(unread.length === 1 ? "{n} new" : "{n} new", { n: unread.length }) : t("Nothing new")) : ""), [items, unread.length, onCrumb, t]);

  const post = async (path: string) => {
    try {
      await call(path, { method: "POST" });
      refreshMe();
      return true;
    } catch (e) {
      toast((e as Error).message, "bad");
      return false;
    }
  };

  const openNote = async (n: Note) => {
    if (!n.read) {
      setItems((list) => list?.map((x) => (x.id === n.id ? { ...x, read: true } : x)) ?? null);
      await post(`/notifications/${n.id}/read`);
    }
    if (n.page) go(n.page);
  };

  const remove = async (n: Note) => {
    if (await post(`/notifications/${n.id}/delete`)) setItems((list) => list?.filter((x) => x.id !== n.id) ?? null);
  };

  const row = (n: Note) => {
    const color = (n.color && (COLORS[n.color] ?? (n.color.startsWith("#") ? n.color : null))) || "#3b82f6";
    return (
      <div key={n.id} className={`note${n.read ? "" : " note-new"}`}>
        <button type="button" className="note-main" onClick={() => openNote(n)}>
          <span className="note-icon" style={{ background: `${color}1f`, color }}>
            <Icon name={n.icon || "bell"} size={19} />
          </span>
          <span className="note-text">
            <b>{t(n.title)}</b>
            {n.body && <span>{t(n.body)}</span>}
            <small className="muted">
              {ago(n.at, lang, t)}
            </small>
          </span>
          {!n.read && <i className="note-dot" />}
        </button>
        <button type="button" className="icon-btn danger" onClick={() => remove(n)} data-tip={t("Delete")} aria-label={t("Delete")}>
          <Icon name="trash" size={16} />
        </button>
      </div>
    );
  };

  return (
    <div className="page page-narrow">
      <PageHead title={t("Notifications")}>
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => load()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
      </PageHead>
      {error && !items && <div className="alert alert-bad">{error}</div>}
      {items && !items.length && (
        <Card>
          <div className="empty-big">
            <Icon name="bell" size={44} />
            <b>{t("You're all caught up")}</b>
            <p>{t("Low stock, salaries to pay, your salary payments and when an administrator has seen your work show up here.")}</p>
          </div>
        </Card>
      )}
      {items && items.length > 0 && (
        <Card>
          <div className="note-head">
            <h3>
              {t("New")} {unread.length > 0 && <span className="muted">· {unread.length}</span>}
            </h3>
            {unread.length > 0 && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={async () => {
                  if (await post("/notifications/read-all")) setItems((list) => list?.map((x) => ({ ...x, read: true })) ?? null);
                }}
              >
                <Icon name="check_all" size={15} />
                {t("Mark all as read")}
              </button>
            )}
          </div>
          {unread.length ? unread.map(row) : <p className="faint small note-none">{t("Nothing new — you're all caught up.")}</p>}
          {earlier.length > 0 && (
            <>
              <div className="note-head note-head-later">
                <h3>
                  {t("Earlier")} <span className="muted">· {earlier.length}</span>
                </h3>
                <button type="button" className="btn btn-sm" onClick={() => setClearing(true)}>
                  <Icon name="trash" size={15} />
                  {t("Delete read")}
                </button>
              </div>
              {earlier.map(row)}
            </>
          )}
        </Card>
      )}
      {clearing && (
        <Confirm
          title={t("Delete the read notifications?")}
          text={t("{n} notifications you have already read are deleted. New ones stay.", { n: earlier.length })}
          action={t("Delete read")}
          onClose={() => setClearing(false)}
          onYes={async () => {
            if (await post("/notifications/delete-read")) setItems((list) => list?.filter((x) => !x.read) ?? null);
            setClearing(false);
          }}
        />
      )}
    </div>
  );
}
