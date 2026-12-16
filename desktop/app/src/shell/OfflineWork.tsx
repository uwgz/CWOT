// The offline person's side (offline.ts): Work offline, the banner with what is waiting to send, and Back online.
import { useEffect, useState } from "react";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import { Modal, toast } from "../components/ui";
import {
  backOnline,
  offlineSession,
  onOfflineChange,
  outbox,
  removeFromOutbox,
  startOffline,
  type OfflineSession,
  type OutboxItem,
  type SyncResult,
} from "../offline";

/** The offline session on this computer and its outbox, kept up to date. */
export function useOfflineWork(): { session: OfflineSession | null; waiting: OutboxItem[] } {
  const [state, setState] = useState(() => ({ session: offlineSession(), waiting: outbox() }));
  useEffect(() => {
    const update = () => setState({ session: offlineSession(), waiting: outbox() });
    const stop = onOfflineChange(update);
    // re-read the session and outbox now: the frame may have set who is signed in before this effect ran
    update();
    return stop;
  }, []);
  return state;
}

const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

export function OfflineBanner({ session, waiting, onList, onBack }: { session: OfflineSession; waiting: number; onList: () => void; onBack: () => void }) {
  const { t, lang } = useLang();
  return (
    <div className="offline-banner offline-mine" role="status" data-offline-open>
      <Icon name="globe" size={18} />
      <span className="grow">
        <b>{t("You are working offline")}</b> · {t("since {when}", { when: when(session.since, lang) })} ·{" "}
        {t("Everyone else can only view until you are back online.")}
      </span>
      <button type="button" className="btn btn-sm" onClick={onList}>
        {t(waiting === 1 ? "{n} waiting to send" : "{n} waiting to send", { n: waiting })}
      </button>
      <button type="button" className="btn btn-sm btn-pri" onClick={onBack}>
        <Icon name="send" size={14} />
        {t("Back online")}
      </button>
    </div>
  );
}

/** Before going offline: what it means, then every page is loaded and the session starts. */
export function GoOfflineModal({ me, prepare, onClose, onStarted }: { me: { name: string }; prepare: () => Promise<void>; onClose: () => void; onStarted: () => void }) {
  const { t } = useLang();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const go = async () => {
    setError("");
    try {
      setBusy(t("Loading every page on this computer…"));
      await prepare();
      setBusy(t("Taking the business offline…"));
      await startOffline(me.name);
      toast(t("You are working offline. Everyone else can only view until you are back online."));
      onStarted();
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
    }
  };
  return (
    <Modal
      title={t("Work offline?")}
      sub={t("For when there is no internet: one person at a time")}
      icon="globe"
      color="#f59e0b"
      onClose={busy ? () => undefined : onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={Boolean(busy)}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={go} disabled={Boolean(busy)}>
            <Icon name="globe" size={15} />
            {busy || t("Work offline")}
          </button>
        </>
      }
    >
      <ul className="offline-points">
        <li>{t("Every page is loaded on this computer first: keep the internet on until it says you are offline.")}</li>
        <li>{t("You record orders, payments, stock, money and salaries as usual. They are kept on this computer and sent when you are back online, through the same rules as always.")}</li>
        <li>{t("Meanwhile everyone else, administrators included, can only view. Messages and clock in still work for them.")}</li>
        <li>{t("Things that need the internet wait: adding a team member, passwords, owners, surveys, files.")}</li>
        <li>{t("If this computer is lost, an administrator can end your session in Settings: what you recorded offline is then thrown away.")}</li>
      </ul>
      {error && <div className="alert alert-bad">{t(error)}</div>}
    </Modal>
  );
}

/** "Waiting to send": what was recorded offline, oldest first; a line typed by mistake can be removed. */
export function OutboxModal({ waiting, onClose }: { waiting: OutboxItem[]; onClose: () => void }) {
  const { t, lang } = useLang();
  return (
    <Modal
      title={t("Waiting to send")}
      sub={t("Recorded offline, sent in this order when you are back online")}
      icon="send"
      wide
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose} data-offline-open>
          {t("Close")}
        </button>
      }
    >
      {waiting.length ? (
        <div className="outbox">
          {waiting.map((x, i) => (
            <div key={x.id} className="outbox-row">
              <span className="faint small">{i + 1}</span>
              <span className="grow">
                <b>{t(x.label)}</b>
                <span className="muted small"> · {when(x.at, lang)}</span>
              </span>
              <button type="button" className="icon-btn danger" onClick={() => removeFromOutbox(x.id)} data-offline-open aria-label={t("Remove")} data-tip={t("Remove: it will not be sent")}>
                <Icon name="trash" size={15} />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="empty">{t("Nothing yet. What you record now appears here.")}</p>
      )}
    </Modal>
  );
}

/** Back online: asks the website first, sends everything, shows what happened. */
export function BackOnlineModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [step, setStep] = useState<[number, number] | null>(null);
  const [result, setResult] = useState<SyncResult | null>(null);
  const [error, setError] = useState("");
  const send = async () => {
    setError("");
    setStep([0, outbox().length]);
    try {
      const r = await backOnline((done, total) => setStep([done, total]));
      setResult(r);
      if (!r.stopped) onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStep(null);
    }
  };
  const busy = step !== null;
  return (
    <Modal
      title={t("Back online")}
      sub={t("What you recorded offline is sent through the website's rules")}
      icon="send"
      onClose={busy ? () => undefined : onClose}
      foot={
        result && !result.stopped ? (
          <button type="button" className="btn btn-pri" onClick={onClose} data-offline-open>
            {t("Done")}
          </button>
        ) : (
          <>
            <button type="button" className="btn" onClick={onClose} disabled={busy}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={send} disabled={busy} data-offline-open>
              <Icon name="send" size={15} />
              {busy ? t("Sending {done} of {total}…", { done: (step?.[0] ?? 0) + 1, total: step?.[1] ?? 0 }) : result?.stopped ? t("Try again") : t("Send now")}
            </button>
          </>
        )
      }
    >
      {!result && !busy && <p>{t("Make sure the internet works, then send. {n} records are waiting.", { n: outbox().length })}</p>}
      {busy && step && (
        <div className="bar-track">
          <div className="bar-fill" style={{ width: `${step[1] ? Math.round((100 * step[0]) / step[1]) : 100}%`, background: "var(--c-brand)" }} />
        </div>
      )}
      {error && <div className="alert alert-bad">{t(error)}</div>}
      {result?.discarded && (
        <div className="alert alert-bad">
          {t("{name} ended your offline session while you were away, so what you recorded offline was not sent. The business is as everyone else left it.", { name: result.discarded })}
        </div>
      )}
      {result && !result.discarded && (
        <>
          <p>
            <b>{t(result.sent === 1 ? "{n} record sent." : "{n} records sent.", { n: result.sent })}</b>{" "}
            {result.stopped ? t("The internet went away again: the rest is still waiting. Try again when it is back.") : t("Everyone can change things again.")}
          </p>
          {result.refused.length > 0 && (
            <>
              <p className="hint">{t("The website refused these (record them again if they are still needed):")}</p>
              <div className="outbox">
                {result.refused.map((x, i) => (
                  <div key={i} className="outbox-row">
                    <Icon name="warn" size={16} />
                    <span className="grow">
                      <b>{t(x.label)}</b> <span className="tone-bad small">· {t(x.error)}</span>
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </Modal>
  );
}

/** The session was ended by an administrator while this computer was away. */
export function DiscardedModal({ by, onClose }: { by: string; onClose: () => void }) {
  const { t } = useLang();
  return (
    <Modal
      title={t("Your offline session was ended")}
      icon="warn"
      color="#ef4444"
      onClose={onClose}
      foot={
        <button type="button" className="btn btn-pri" onClick={onClose} data-offline-open>
          OK
        </button>
      }
    >
      <p className="confirm-text">
        {t("{name} ended your offline session while you were away, so what you recorded offline was not sent. The business is as everyone else left it.", { name: by })}
      </p>
    </Modal>
  );
}
