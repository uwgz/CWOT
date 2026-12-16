// Messages: Everyone and one conversation per colleague, refreshed every few seconds; replies and deletes;
// administrators choose colours and a background.
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { call, ApiError, webAction, webFileUrl } from "../api";
import { useLang } from "../i18n";
import { ago, avatarColor, initials } from "../format";
import Icon from "../components/Icon";
import { Confirm, Modal, toast } from "../components/ui";
import { openPage, pageOfLink } from "../shell/nav";

const POLL_MS = 25_000;
const OPEN_POLL_MS = 6_000;

interface Conversation {
  code: string;
  name: string;
  everyone: boolean;
  unread: number;
  role: string | null;
  last: { body: string; mine: boolean; sender: string; at: string | null; deleted: boolean } | null;
}

interface InboxList {
  conversations: Conversation[];
  unread: number;
  admin: boolean;
  delete_minutes: number;
  most: number;
  colors: { mine: string | null; theirs: string | null; bg: string | null };
  choices: { mine: string[]; theirs: Record<string, [string, string]>; bg: Record<string, [string, string]> };
  photo: number;
}

interface Message {
  id: number;
  mine: boolean;
  sender: string;
  sender_id: number;
  body: string;
  at: string | null;
  deleted: boolean;
  deleted_by_admin: boolean;
  reply: { id: number; sender: string; body: string; deleted: boolean } | null;
  delete_until: number | null;
}

interface Thread {
  title: string;
  role: string | null;
  messages: Message[];
  reads: { name: string; last: number }[];
  deleted: number[];
  last: number;
  unread: number;
}

function when(iso: string | null, lang: string): string {
  return iso ? new Date(iso).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit", hour12: false }) : "";
}

function dayLabel(iso: string | null, lang: string, t: (s: string) => string): string {
  if (!iso) return "";
  const d = new Date(iso);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return t("Today");
  const y = new Date(now);
  y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return t("Yesterday");
  return d.toLocaleDateString(lang, { weekday: "long", month: "long", day: "numeric", year: d.getFullYear() === now.getFullYear() ? undefined : "numeric" });
}

function Face({ name, everyone, size = 40 }: { name: string; everyone?: boolean; size?: number }) {
  return everyone ? (
    <span className="avatar avatar-everyone" style={{ width: size, height: size }}>
      <Icon name="people" size={size * 0.5} />
    </span>
  ) : (
    <span className="avatar" style={{ width: size, height: size, background: avatarColor(name), fontSize: size * 0.36 }}>
      {initials(name)}
    </span>
  );
}

export default function Messages({ onCrumb, refreshMe }: { onCrumb: (text: string) => void; refreshMe: () => void }) {
  const { t, lang } = useLang();
  const [list, setList] = useState<InboxList | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const [styling, setStyling] = useState(false);
  const [bgUrl, setBgUrl] = useState<string | null>(null);

  const loadList = useCallback(
    (background = false) =>
      call<InboxList>("/messages", { background })
        .then((l) => {
          setList(l);
          setError("");
          return l;
        })
        .catch((e) => {
          if (!background) setError((e as Error).message);
          return null;
        }),
    [],
  );

  useEffect(() => {
    loadList().then((l) => {
      if (l && !open) setOpen(l.conversations[0]?.code ?? null);
    });
    const timer = window.setInterval(() => loadList(true), POLL_MS);
    return () => window.clearInterval(timer);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => onCrumb(list ? (list.unread ? t(list.unread === 1 ? "{n} unread message" : "{n} unread messages", { n: list.unread }) : t("All read")) : ""), [list, onCrumb, t]);

  // The background photo (administrators choose it; everyone sees it)
  useEffect(() => {
    let made: string | null = null;
    let alive = true;
    if (list?.photo) {
      webFileUrl(`messages/background.jpg?v=${list.photo}`).then((u) => {
        made = u;
        if (alive) setBgUrl(u);
      });
    } else setBgUrl(null);
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [list?.photo]);

  const style = useMemo(() => {
    const out: Record<string, string> = {};
    if (!list) return out;
    const { colors, choices } = list;
    if (colors.mine && choices.mine.includes(colors.mine)) out["--my-bubble"] = colors.mine;
    if (colors.theirs && choices.theirs[colors.theirs]) {
      out["--their-day"] = choices.theirs[colors.theirs][0];
      out["--their-night"] = choices.theirs[colors.theirs][1];
    }
    if (colors.bg && choices.bg[colors.bg]) {
      out["--bg-day"] = choices.bg[colors.bg][0];
      out["--bg-night"] = choices.bg[colors.bg][1];
    }
    if (bgUrl) out["--chat-photo"] = `url("${bgUrl}")`;
    return out;
  }, [list, bgUrl]);

  const shown = (list?.conversations ?? []).filter((c) => !find || c.name.toLowerCase().includes(find.toLowerCase()));
  const current = list?.conversations.find((c) => c.code === open) ?? null;

  return (
    <div className="page page-full">
      {error && !list && <div className="alert alert-bad">{error}</div>}
      <div className="chat" style={style as CSSProperties}>
        <aside className="chat-list">
          <div className="chat-list-head">
            <div>
              <h1>{t("Messages")}</h1>
              <p className="muted tiny">{t("Write to one person, or to everyone in the business.")}</p>
            </div>
            {list?.admin && (
              <button type="button" className="icon-btn" onClick={() => setStyling(true)} data-tip={t("Chat colours and background")} aria-label={t("Chat colours and background")}>
                <Icon name="sparkle" size={18} />
              </button>
            )}
          </div>
          {(list?.conversations.length ?? 0) > 10 && (
            <label className="search search-full">
              <Icon name="search" size={16} />
              <input value={find} onChange={(e) => setFind(e.target.value)} placeholder={t("Find a colleague…")} />
            </label>
          )}
          <div className="chat-people">
            {shown.map((c) => (
              <button type="button" key={c.code} className={`chat-person${c.code === open ? " on" : ""}${c.unread ? " unread" : ""}`} onClick={() => setOpen(c.code)}>
                <Face name={c.name} everyone={c.everyone} />
                <span className="chat-person-text">
                  <span className="chat-person-top">
                    <b>{c.everyone ? t("Everyone") : c.name}</b>
                    <small>{c.last ? ago(c.last.at, lang, t) : ""}</small>
                  </span>
                  <span className="chat-person-last">
                    {c.last ? (
                      c.last.deleted ? (
                        <i>{t("Message deleted")}</i>
                      ) : (
                        <>
                          {c.last.mine ? `${t("You")}: ` : c.everyone ? `${c.last.sender.split(" ")[0]}: ` : ""}
                          {plainMessage(c.last.body)}
                        </>
                      )
                    ) : (
                      <span className="muted">{c.everyone ? t("The whole business") : t(c.role ?? "")}</span>
                    )}
                  </span>
                </span>
                {c.unread > 0 && <span className="chat-badge">{c.unread > 99 ? "99+" : c.unread}</span>}
              </button>
            ))}
            {list && !shown.length && <p className="hint">{t("Nobody matches.")}</p>}
          </div>
        </aside>
        {current ? (
          <ThreadView
            key={current.code}
            conv={current}
            list={list as InboxList}
            onActivity={() => {
              loadList(true);
              refreshMe();
            }}
          />
        ) : (
          <div className="chat-thread chat-empty">
            <Icon name="chat" size={48} />
            <p className="muted">{t("Choose a conversation.")}</p>
          </div>
        )}
      </div>
      {styling && list && (
        <ChatStyle
          list={list}
          hasPhoto={Boolean(list.photo)}
          onClose={() => setStyling(false)}
          onChanged={() => loadList(true)}
        />
      )}
    </div>
  );
}

function ThreadView({ conv, list, onActivity }: { conv: Conversation; list: InboxList; onActivity: () => void }) {
  const { t, lang } = useLang();
  const [thread, setThread] = useState<Thread | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const [reply, setReply] = useState<Message | null>(null);
  const [sending, setSending] = useState(false);
  const [removing, setRemoving] = useState<Message | null>(null);
  const [, tick] = useState(0);
  const last = useRef(0);
  const first = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const stick = useRef(true);

  const scrollDown = () => {
    window.requestAnimationFrame(() => {
      if (box.current && stick.current) box.current.scrollTop = box.current.scrollHeight;
    });
  };

  const load = useCallback(
    async (background: boolean) => {
      try {
        const q = new URLSearchParams({ after: String(last.current), first: String(first.current) });
        const got = await call<Thread>(`/messages/${encodeURIComponent(conv.code)}?${q}`, { background });
        const th = { ...got, messages: Array.isArray(got.messages) ? got.messages : [], deleted: Array.isArray(got.deleted) ? got.deleted : [] };
        setThread(th);
        setError("");
        setMessages((old) => {
          const gone = new Set(th.deleted);
          const merged = old.map((m) => (gone.has(m.id) && !m.deleted ? { ...m, deleted: true, body: "" } : m));
          const known = new Set(merged.map((m) => m.id));
          const added = th.messages.filter((m) => !known.has(m.id));
          const all = [...merged, ...added];
          if (all.length && !first.current) first.current = all[0].id;
          return all;
        });
        if (th.messages.length) {
          last.current = th.last;
          scrollDown();
          onActivity();
        }
      } catch (e) {
        if (!background) setError(e instanceof ApiError ? e.message : String(e));
      }
    },
    [conv.code], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // open at the newest messages, and stay there as they grow unless you scrolled up
  const opened = useRef(false);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || !messages.length) return;
    if (!opened.current) {
      opened.current = true;
      stick.current = true;
    }
    if (stick.current) el.scrollTop = el.scrollHeight;
  }, [messages]);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (stick.current) el.scrollTop = el.scrollHeight;
    });
    watch.observe(el);
    Array.from(el.children).forEach((child) => watch.observe(child));
    return () => watch.disconnect();
  }, [messages.length]);

  useEffect(() => {
    stick.current = true;
    load(false).then(() => input.current?.focus());
    const timer = window.setInterval(() => document.visibilityState === "visible" && load(true), OPEN_POLL_MS);
    // the bin goes away when the time to delete is over
    const clock = window.setInterval(() => tick((n) => n + 1), 30_000);
    return () => {
      window.clearInterval(timer);
      window.clearInterval(clock);
    };
  }, [load]);

  const send = async () => {
    const body = text.trim();
    if (!body || sending) return;
    if (body.length > list.most) {
      toast(t("A message can be at most {n} characters.", { n: list.most }), "bad");
      return;
    }
    setSending(true);
    try {
      await call<{ message: Message }>(`/messages/${encodeURIComponent(conv.code)}`, { method: "POST", body: { body, reply_to: reply?.id ?? null } });
      setText("");
      setReply(null);
      stick.current = true;
      await load(true);
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "bad");
    } finally {
      setSending(false);
      input.current?.focus();
    }
  };

  const canDelete = (m: Message) => !m.deleted && m.delete_until !== null && (m.delete_until === 0 || m.delete_until > Date.now());

  // "Seen" under my last messages: who has read up to where
  const seenBy = (m: Message) => (thread?.reads ?? []).filter((r) => r.last >= m.id).map((r) => r.name);
  const lastMine = [...messages].reverse().find((m) => m.mine && !m.deleted);

  let lastDay = "";
  return (
    <section className="chat-thread">
      <header className="chat-head">
        <Face name={conv.name} everyone={conv.everyone} size={38} />
        <div>
          <b>{conv.everyone ? t("Everyone") : conv.name}</b>
          <small className="muted">{conv.everyone ? t("Everyone in the business sees these messages") : `${t(conv.role ?? "")} · ${t("only the two of you see these messages")}`}</small>
        </div>
      </header>
      <div
        className="chat-body"
        ref={box}
        onScroll={(e) => {
          const el = e.currentTarget;
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
      >
        {error && <div className="alert alert-bad">{error}</div>}
        {thread && !messages.length && (
          <div className="chat-hello">
            <Icon name="chat" size={36} />
            <p>{conv.everyone ? t("Say hello to everyone in the business.") : t("No messages yet. Say hello to {name}.", { name: conv.name.split(" ")[0] })}</p>
          </div>
        )}
        {messages.map((m) => {
          const label = dayLabel(m.at, lang, t);
          const newDay = label !== lastDay;
          lastDay = label;
          const seen = m === lastMine ? seenBy(m) : [];
          return (
            <Fragment key={m.id}>
              {newDay && <div className="chat-day">{label}</div>}
              <div className={`msg${m.mine ? " mine" : ""}${m.deleted ? " gone" : ""}`}>
                {!m.mine && conv.everyone && <Face name={m.sender} size={30} />}
                <div className="msg-col">
                  {!m.mine && conv.everyone && <span className="msg-name">{m.sender}</span>}
                  <div className="bubble">
                    {m.reply && !m.deleted && (
                      <div className="msg-quote">
                        <b>{m.reply.sender}</b>
                        <span>{m.reply.deleted ? t("Message deleted") : plainMessage(m.reply.body)}</span>
                      </div>
                    )}
                    {m.deleted ? (
                      <i className="msg-gone">
                        <Icon name="trash" size={13} />
                        {m.deleted_by_admin ? t("Deleted by an administrator") : t("Message deleted")}
                      </i>
                    ) : (
                      <MessageText text={m.body} />
                    )}
                    <span className="msg-time">{when(m.at, lang)}</span>
                  </div>
                  {seen.length > 0 && (
                    <span className="msg-seen">
                      <Icon name="check_all" size={14} />
                      {conv.everyone ? t("Seen by {names}", { names: seen.join(", ") }) : t("Seen")}
                    </span>
                  )}
                </div>
                {!m.deleted && (
                  <div className="msg-tools">
                    <button type="button" className="icon-btn" onClick={() => { setReply(m); input.current?.focus(); }} data-tip={t("Reply")} aria-label={t("Reply")}>
                      <Icon name="undo" size={15} />
                    </button>
                    {canDelete(m) && (
                      <button type="button" className="icon-btn danger" onClick={() => setRemoving(m)} data-tip={t("Delete")} aria-label={t("Delete")}>
                        <Icon name="trash" size={15} />
                      </button>
                    )}
                  </div>
                )}
              </div>
            </Fragment>
          );
        })}
      </div>
      <footer className="chat-compose">
        {reply && (
          <div className="chat-replying">
            <Icon name="undo" size={15} />
            <div>
              <b>{t("Replying to {name}", { name: reply.mine ? t("yourself") : reply.sender })}</b>
              <span>{plainMessage(reply.body).slice(0, 140)}</span>
            </div>
            <button type="button" className="icon-btn" onClick={() => setReply(null)} aria-label={t("Cancel")}>
              <Icon name="x" size={15} />
            </button>
          </div>
        )}
        <div className="chat-input">
          <textarea
            ref={input}
            value={text}
            rows={1}
            maxLength={list.most}
            placeholder={t("Write a message… (Enter to send, Shift+Enter for a new line)")}
            onChange={(e) => {
              setText(e.target.value);
              e.target.style.height = "auto";
              e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send();
              } else if (e.key === "Escape" && reply) setReply(null);
            }}
          />
          <button type="button" className="btn btn-pri chat-send" onClick={send} disabled={sending || !text.trim()} aria-label={t("Send")} data-tip={t("Send")}>
            <Icon name="send" size={18} />
          </button>
        </div>
      </footer>
      {removing && (
        <Confirm
          title={t("Delete this message?")}
          text={removing.mine ? t("It is deleted for everyone in the conversation.") : t("{name}'s message is deleted for everyone.", { name: removing.sender })}
          action={t("Delete")}
          onClose={() => setRemoving(null)}
          onYes={async () => {
            try {
              await call(`/messages/${encodeURIComponent(conv.code)}/delete`, { method: "POST", body: { id: removing.id } });
              setMessages((ms) => ms.map((m) => (m.id === removing.id ? { ...m, deleted: true, body: "", deleted_by_admin: !removing.mine } : m)));
              setRemoving(null);
              onActivity();
            } catch (e) {
              toast(e instanceof Error ? e.message : String(e), "bad");
              setRemoving(null);
            }
          }}
        />
      )}
    </section>
  );
}

function ChatStyle({ list, hasPhoto, onClose, onChanged }: { list: InboxList; hasPhoto: boolean; onClose: () => void; onChanged: () => void }) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const pick = async (what: "mine" | "theirs" | "bg", value: string) => {
    try {
      await call("/messages/color", { method: "POST", body: { what, value } });
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "bad");
    }
  };
  const photo = async (f: File | null) => {
    const form = new FormData();
    if (f) form.append("photo", f, f.name);
    else form.append("remove", "1");
    setBusy(true);
    const res = await webAction("messages/background", form, { fetchHeader: true });
    setBusy(false);
    const j = res.json as { ok?: boolean; error?: string } | null;
    if (res.ok) {
      toast(f ? t("The background photo is saved.") : t("The background photo is removed."));
      onChanged();
    } else toast(j?.error || res.error || t("Something went wrong. Try again."), "bad");
  };
  const row = (what: "theirs" | "bg", label: string) => (
    <div className="swatch-row">
      <span className="field-label">{label}</span>
      <div className="swatches">
        <button type="button" className={`swatch swatch-none${!list.colors[what] ? " on" : ""}`} onClick={() => pick(what, "")} data-tip={t("Default")} aria-label={t("Default")} />
        {Object.entries(list.choices[what]).map(([name, [day]]) => (
          <button type="button" key={name} className={`swatch${list.colors[what] === name ? " on" : ""}`} style={{ background: day }} onClick={() => pick(what, name)} data-tip={t(name)} aria-label={name} />
        ))}
      </div>
    </div>
  );
  return (
    <Modal
      title={t("Chat colours and background")}
      sub={t("For everyone in the business")}
      icon="sparkle"
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose}>
          {t("Done")}
        </button>
      }
    >
      <div className="swatch-row">
        <span className="field-label">{t("My messages")}</span>
        <div className="swatches">
          <button type="button" className={`swatch swatch-none${!list.colors.mine ? " on" : ""}`} onClick={() => pick("mine", "")} data-tip={t("Default")} aria-label={t("Default")} />
          {list.choices.mine.map((c) => (
            <button type="button" key={c} className={`swatch${list.colors.mine === c ? " on" : ""}`} style={{ background: c }} onClick={() => pick("mine", c)} aria-label={c} />
          ))}
        </div>
      </div>
      {row("theirs", t("Other people's messages"))}
      {row("bg", t("Background"))}
      <div className="swatch-row">
        <span className="field-label">{t("Background photo")}</span>
        <div className="btn-row">
          <button type="button" className="btn btn-sm" onClick={() => file.current?.click()} disabled={busy}>
            <Icon name="upload" size={15} />
            {hasPhoto ? t("Change photo") : t("Add a photo")}
          </button>
          {hasPhoto && (
            <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => photo(null)} disabled={busy}>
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
            if (f) photo(f);
          }}
        />
      </div>
    </Modal>
  );
}

// ---- a shared line: "\n\n↪ what it is about\nhttps://…/<business>/sales/?q=S-INV-12" shows as a card ----

const REF = /\n\n↪ ([^\n]{1,200})\n(https?:\/\/[^\s]+)\s*$/;
const URLS = /(https?:\/\/[^\s<>"']+|www\.[^\s<>"']+)/gi;

function reference(text: string): { body: string; about: string | null; link: string | null } {
  const m = REF.exec(text || "");
  return m ? { body: text.slice(0, m.index), about: m[1], link: m[2] } : { body: text, about: null, link: null };
}

/** A message in one line (the conversation list, a quoted message): "↪ what it is about", never the address. */
export function plainMessage(text: string): string {
  const { body, about } = reference(text);
  if (about === null) return text;
  return (body.trim() ? body.trimEnd() + " " : "") + "↪ " + about;
}

function openOutside(url: string) {
  window.open(url, "_blank", "noopener,noreferrer");
}

/** The words with their web addresses as links, then the card of a shared line. */
function MessageText({ text }: { text: string }) {
  const { t } = useLang();
  const { body, about, link } = reference(text);
  const parts: ReactNode[] = [];
  let last = 0;
  for (const m of body.matchAll(URLS)) {
    let url = m[0];
    let trail = "";
    while (url && ".,;:!?)]}'\"".includes(url[url.length - 1])) {
      trail = url[url.length - 1] + trail;
      url = url.slice(0, -1);
    }
    const href = /^https?:/i.test(url) ? url : `https://${url}`;
    parts.push(body.slice(last, m.index));
    parts.push(
      <a key={m.index} href={href} className="msg-link" onClick={(e) => { e.preventDefault(); openOutside(href); }}>
        {url}
      </a>,
    );
    parts.push(trail);
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(body.slice(last));
  const open = () => {
    if (!link) return;
    const target = pageOfLink(link);
    if (!target || !openPage(target.page, target.find)) openOutside(link); // a page the app doesn't have
  };
  return (
    <span className="msg-text">
      {parts}
      {about !== null && (
        <button type="button" className="msg-ref" onClick={open} data-tip={t("Open")}>
          <span>{t("Open")}</span>
          <b>{about}</b>
        </button>
      )}
    </span>
  );
}
