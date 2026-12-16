// Settings → Clock in: required (a cover until clocked in; the top bar stays usable) or a daily reminder.
import { useEffect, useState } from "react";
import { call, type Me } from "../api";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import { toast } from "../components/ui";

const remindedKey = (id: number) => `cw-clock-reminded-${id}`;

export default function ClockReminder({ me, onPunch, refreshMe }: { me: Me; onPunch: () => void; refreshMe: () => void }) {
  const { t } = useLang();
  const clock = me.clock;
  const [hint, setHint] = useState(false);
  const [busy, setBusy] = useState(false);
  const name = me.user.first_name || me.user.name;
  const required = Boolean(clock?.required && !clock.in_today);

  // The reminder: once a day (the first time the app opens that day), only if not clocked in yet.
  useEffect(() => {
    if (!clock || clock.required || clock.in_today || !clock.today) return;
    try {
      if (localStorage.getItem(remindedKey(me.user.id)) === clock.today) return;
      localStorage.setItem(remindedKey(me.user.id), clock.today);
    } catch {
      /* remind this time */
    }
    setHint(true);
  }, [clock?.required, clock?.in_today, clock?.today, me.user.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (clock?.in_today) setHint(false);
  }, [clock?.in_today]);

  const clockIn = async () => {
    setBusy(true);
    try {
      await call("/punch", { method: "POST", body: { action: "in" } });
      toast(t("Clocked in. Have a good day!"));
      setHint(false);
      refreshMe();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  if (required)
    return (
      <div className="clock-cover" role="dialog" aria-modal="true" aria-label={t("Clock in")}>
        <div className="clock-box">
          <Icon name="clock" size={44} />
          <b>{t("{name}, clock in to start using the app today.", { name })}</b>
          <p className="muted small">{t("Nobody can use the app until they have clocked in that day.")}</p>
          <button type="button" className="btn btn-pri btn-big" onClick={clockIn} disabled={busy}>
            <Icon name="clock" size={16} />
            {t("Clock in now")}
          </button>
        </div>
      </div>
    );

  if (!hint) return null;
  return (
    <div className="clock-toast" role="status">
      <Icon name="clock" size={22} />
      <div className="grow">
        <b>{t("Good day, {name}. You haven't clocked in yet today.", { name })}</b>
        <div className="btn-row">
          <button type="button" className="btn btn-sm btn-pri" onClick={clockIn} disabled={busy}>
            {t("Clock in now")}
          </button>
          {me.pages.some((p) => p.key === "reports") && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setHint(false);
                onPunch();
              }}
            >
              {t("Open Punch")}
            </button>
          )}
        </div>
      </div>
      <button type="button" className="icon-btn" onClick={() => setHint(false)} aria-label={t("Close")} data-tip={t("Close")}>
        <Icon name="x" size={16} />
      </button>
    </div>
  );
}
