// "Chat about this" (right-click › Chat): a message about the line with a link back to it (messages/share).
import { useEffect, useMemo, useRef, useState } from "react";
import { call, ApiError } from "../api";
import { useLang } from "../i18n";
import Icon from "./Icon";
import { Modal, toast } from "./ui";

interface Person {
    code: string;
    name: string;
    role?: string;
    everyone?: boolean;
}

const EVENT = "cw-chat-about";

/** Open the window about a line: what it is ("Order S-INV-212 — Concrete Works Ltd — 840,000 RWF") and its link. */
export function chatAbout(about: string, link: string): void {
    window.dispatchEvent(new CustomEvent(EVENT, { detail: { about, link } }));
}

export default function ChatAbout() {
    const [open, setOpen] = useState<{ about: string; link: string } | null>(null);
    useEffect(() => {
        const show = (e: Event) => setOpen((e as CustomEvent<{ about: string; link: string }>).detail);
        window.addEventListener(EVENT, show);
        return () => window.removeEventListener(EVENT, show);
    }, []);
    return open ? <ChatWindow about={open.about} link={open.link} onClose={() => setOpen(null)} /> : null;
}

function ChatWindow({ about, link, onClose }: { about: string; link: string; onClose: () => void }) {
    const { t } = useLang();
    const [people, setPeople] = useState<Person[] | null>(null);
    const [failed, setFailed] = useState("");
    const [chosen, setChosen] = useState<Person[]>([]);
    const [typed, setTyped] = useState("");
    const [listOpen, setListOpen] = useState(false);
    const [body, setBody] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const nameBox = useRef<HTMLInputElement>(null);

    useEffect(() => {
        call<{ people: Person[] }>("/chat/people")
            .then((d) => setPeople(Array.isArray(d.people) ? d.people : []))
            .catch((e) => setFailed((e as Error).message));
        window.setTimeout(() => nameBox.current?.focus(), 60);
    }, []);

    const shown = useMemo(() => {
        const q = typed.trim().toLowerCase();
        return (people ?? []).filter((p) => !chosen.some((c) => c.code === p.code) && (!q || p.name.toLowerCase().includes(q)));
    }, [people, chosen, typed]);
    const others = (people ?? []).filter((p) => !p.everyone);

    const pick = (p: Person) => {
        // Everyone already includes each person; a person after Everyone replaces it, and the other way round
        setChosen((c) => (p.everyone ? [p] : [...c.filter((x) => !x.everyone), p]));
        setTyped("");
        setListOpen(false);
        nameBox.current?.focus();
    };

    const send = async () => {
        if (!chosen.length) return setError(t("Choose who gets it."));
        if (!body.trim()) return setError(t("Write a message first."));
        setBusy(true);
        setError("");
        try {
            await call("/chat/share", { method: "POST", body: { to: chosen.map((c) => c.code), body: body.trim(), about, link } });
            toast(t("Sent."));
            onClose();
        } catch (e) {
            setError(e instanceof ApiError ? e.message : t("Something went wrong. Please try again."));
        } finally {
            setBusy(false);
        }
    };

    return (
        <Modal
            title={t("Chat about this")}
            sub={about}
            icon="chat"
            onClose={onClose}
            foot={
                <>
                    <button type="button" className="btn" onClick={onClose}>
                        {t("Cancel")}
                    </button>
                    <button type="button" className="btn btn-pri" onClick={send} disabled={busy || !people}>
                        <Icon name="chat" size={16} />
                        {busy ? t("Sending…") : t("Send")}
                    </button>
                </>
            }
        >
            {failed && <div className="alert alert-bad">{failed}</div>}
            <div className="field">
                <span className="field-label">{t("To")}</span>
                <div className="to-box" onClick={() => nameBox.current?.focus()}>
                    {chosen.map((c) => (
                        <span className="to-chip" key={c.code}>
                            {c.name}
                            <button type="button" onClick={() => setChosen((all) => all.filter((x) => x.code !== c.code))} aria-label={t("Remove")}>
                                <Icon name="x" size={12} />
                            </button>
                        </span>
                    ))}
                    <input
                        ref={nameBox}
                        className="to-input"
                        value={typed}
                        placeholder={chosen.length ? "" : t("Type a name…")}
                        onChange={(e) => {
                            setTyped(e.target.value);
                            setListOpen(true);
                        }}
                        onFocus={() => setListOpen(true)}
                        onBlur={() => window.setTimeout(() => setListOpen(false), 150)}
                        onKeyDown={(e) => {
                            if (e.key === "Enter" && shown.length) {
                                e.preventDefault();
                                pick(shown[0]);
                            } else if (e.key === "Backspace" && !typed && chosen.length) {
                                setChosen((all) => all.slice(0, -1));
                            }
                        }}
                        role="combobox"
                        aria-expanded={listOpen}
                        autoComplete="off"
                    />
                    {listOpen && people && (
                        <div className="to-list" role="listbox">
                            {!others.length ? (
                                <p className="hint">{t("Nobody else is in this business yet.")}</p>
                            ) : shown.length ? (
                                shown.slice(0, 8).map((p) => (
                                    <button type="button" key={p.code} role="option" aria-selected={false} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(p)}>
                                        <b>{p.name}</b>
                                        {p.role && <span className="muted">{p.role}</span>}
                                    </button>
                                ))
                            ) : (
                                <p className="hint">{t("Nobody by that name.")}</p>
                            )}
                        </div>
                    )}
                </div>
            </div>
            <label className="field">
                <span className="field-label">{t("Message")}</span>
                <textarea className="input" rows={4} maxLength={1500} value={body} onChange={(e) => setBody(e.target.value)} placeholder={t("e.g. Is this one paid?")} />
            </label>
            <p className="hint">{t("A link to this line goes with the message.")}</p>
            {error && <div className="field-err">{error}</div>}
        </Modal>
    );
}
