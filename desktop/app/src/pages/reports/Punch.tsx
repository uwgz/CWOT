// Punch: clock in and out, today's stretches, the last 14 days, everyone's for administrators.
import { useState } from "react";
import { call } from "../../api";
import { useCached } from "../../cache";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { Card, PageHead, toast } from "../../components/ui";

interface PunchPage {
  in: boolean;
  since: string;
  first: string;
  worked: string;
  times: number;
  today: string;
  rows: { in: string; out: string; open: boolean; time: string }[];
  history: { day: string; in: string; out: string; hours: string; missing: boolean; times: number }[];
  can_report: boolean;
  admin: boolean;
  ranges: { days: number; label: string }[];
  team: {
    range: number;
    working: number;
    today: number;
    missing: number;
    total: string;
    more: boolean;
    people: string[];
    days: { day: string; count: number; total: string; rows: { name: string; role: string; username: string; in: string; out: string; time: string; status: "done" | "working" | "missing" }[] }[];
  } | null;
}

// "Sat 12 Dec" (and the year when asked), as on the website
const dayLabel = (iso: string, lang: string, year = false) =>
  new Intl.DateTimeFormat(lang, { weekday: "short", day: "2-digit", month: "short", year: year ? "numeric" : undefined })
    .formatToParts(new Date(`${iso}T12:00:00`))
    .filter((p) => p.type !== "literal")
    .sort((a, b) => ["weekday", "day", "month", "year"].indexOf(a.type) - ["weekday", "day", "month", "year"].indexOf(b.type))
    .map((p) => p.value.replace(/\.$/, ""))
    .join(" ");

const STATUS: Record<string, [string, string]> = { working: ["Working now", "status-good"], missing: ["No clock-out", "status-bad"], done: ["Done", "status-off"] };

export default function Punch({ owner, onAttendance, refreshMe }: { owner: string; onAttendance: () => void; refreshMe: () => void }) {
  const { t, lang } = useLang();
  const [days, setDays] = useState(14);
  const { data, error, reload } = useCached<PunchPage>(owner, `/punch?days=${days}`);
  const [busy, setBusy] = useState(false);
  const [who, setWho] = useState("");
  const c = data;

  const tap = async () => {
    if (!c) return;
    setBusy(true);
    try {
      const next = await call<PunchPage>(`/punch?days=${days}`, { method: "POST", body: { action: c.in ? "out" : "in" } });
      toast(next.in ? t("Clocked in. Have a good day!") : t("Clocked out. {time} worked today.", { time: next.worked }));
      reload();
      refreshMe();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-offline-open style={{ display: "contents" }}>
      <PageHead title={t("Punch")} sub={t("Clock in when you start work and clock out when you stop. Only the time is kept.")} />
      {error && !c && <div className="alert alert-bad">{error}</div>}
      {c && (
        <>
          <section className={`card clock-card${c.in ? " on" : ""}`}>
            <span className="clock-face">
              <Icon name="clock" size={44} />
            </span>
            {c.in ? (
              <>
                <b className="clock-title">
                  <i className="live-dot" />
                  {t("Clocked in since {time}", { time: c.since })}
                </b>
                <span className="muted">{t("{time} worked today", { time: c.worked })}</span>
                <button type="button" className="btn btn-danger btn-huge" onClick={tap} disabled={busy}>
                  <Icon name="clock" size={18} />
                  {t("Clock out")}
                </button>
              </>
            ) : c.times ? (
              <>
                <b className="clock-title">{t("You are clocked out")}</b>
                <span className="muted">
                  {t("{time} worked today", { time: c.worked })} · {t("first clock-in at {time}", { time: c.first })}
                </span>
                <button type="button" className="btn btn-pri btn-huge" onClick={tap} disabled={busy}>
                  <Icon name="clock" size={18} />
                  {t("Clock in")}
                </button>
              </>
            ) : (
              <>
                <b className="clock-title">{t("Not clocked in yet today")}</b>
                <span className="muted">{t("Tap Clock in when you start work, and Clock out when you stop.")}</span>
                <button type="button" className="btn btn-pri btn-huge" onClick={tap} disabled={busy}>
                  <Icon name="clock" size={18} />
                  {t("Clock in")}
                </button>
              </>
            )}
          </section>

          <div className="grid">
            <Card className="span-6" title={t("Today")}>
              {c.rows.length ? (
                <table className="table table-tight table-plain">
                  <thead>
                    <tr>
                      <th>{t("Clock in")}</th>
                      <th>{t("Clock out")}</th>
                      <th className="num">{t("Time")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.rows.map((r, i) => (
                      <tr key={i}>
                        <td>{r.in}</td>
                        <td>{r.open ? <b className="tone-good">{t("Working now")}</b> : r.out}</td>
                        <td className="num">{r.time}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="hint">{t("Nothing yet today.")}</p>
              )}
            </Card>
            <Card
              className="span-6"
              title={t("Last 14 days")}
              extra={
                c.can_report && (
                  <button type="button" className="link" onClick={onAttendance}>
                    {t("Everyone: Attendance report")} →
                  </button>
                )
              }
            >
              {c.history.length ? (
                <table className="table table-tight table-plain">
                  <thead>
                    <tr>
                      <th>{t("Date")}</th>
                      <th>{t("Clock in")}</th>
                      <th>{t("Clock out")}</th>
                      <th className="num">{t("Hours")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.history.map((d) => (
                      <tr key={d.day}>
                        <td className="nowrap">{dayLabel(d.day, lang)}</td>
                        <td>{d.in}</td>
                        <td>{d.missing ? <b className="tone-bad">{t("No clock-out")}</b> : d.out}</td>
                        <td className="num">{d.hours}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="hint">{t("No days yet. They appear here once you clock in.")}</p>
              )}
            </Card>
          </div>

          {c.team && (
            <Card
              title={t("Everyone")}
              extra={
                <select className="input input-auto" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t("Period")}>
                  {c.ranges.map((r) => (
                    <option key={r.days} value={r.days}>
                      {t("Last {n} days", { n: r.days })}
                    </option>
                  ))}
                </select>
              }
            >
              <p className="muted small">{t("Every clock-in and clock-out, by everyone. Only administrators see this.")}</p>
              <div className="mini-kpis">
                {(
                  [
                    ["Working now", c.team.working, "tone-good"],
                    ["Clocked in today", c.team.today, ""],
                    ["No clock-out", c.team.missing, c.team.missing ? "tone-bad" : ""],
                    ["Hours in the period", c.team.total, ""],
                  ] as [string, string | number, string][]
                ).map(([label, value, tone]) => (
                  <div key={label}>
                    <span className="muted small">{t(label)}</span>
                    <b className={tone}>{value}</b>
                  </div>
                ))}
              </div>
              {c.team.days.length ? (
                <>
                  {c.team.people.length > 1 && (
                    <label className="field who-pick">
                      <span className="field-label">{t("Person")}</span>
                      <select className="input input-auto" value={who} onChange={(e) => setWho(e.target.value)}>
                        <option value="">{t("Everyone")}</option>
                        {c.team.people.map((p) => (
                          <option key={p}>{p}</option>
                        ))}
                      </select>
                    </label>
                  )}
                  <div className="table-wrap">
                    <table className="table table-tight table-plain">
                      <thead>
                        <tr>
                          <th>{t("Person")}</th>
                          <th>{t("Role")}</th>
                          <th>{t("Clock in")}</th>
                          <th>{t("Clock out")}</th>
                          <th className="num">{t("Time")}</th>
                          <th>{t("Status")}</th>
                        </tr>
                      </thead>
                      {c.team.days.map((g) => {
                        const rows = g.rows.filter((r) => !who || r.name === who);
                        if (!rows.length) return null;
                        return (
                          <tbody key={g.day}>
                            <tr className="day-row">
                              <td colSpan={6}>
                                <b>{dayLabel(g.day, lang, true)}</b>
                                <span className="muted small">
                                  {g.count === 1 ? t("1 person") : t("{n} people", { n: g.count })} · {g.total}
                                </span>
                              </td>
                            </tr>
                            {rows.map((r, i) => (
                              <tr key={i}>
                                <td>
                                  <b>{r.name}</b> {r.username && <span className="muted small">@{r.username}</span>}
                                </td>
                                <td className="muted">{t(r.role)}</td>
                                <td>{r.in}</td>
                                <td>{r.out || "—"}</td>
                                <td className="num">{r.time || "—"}</td>
                                <td>
                                  <span className={`status ${STATUS[r.status][1]}`}>
                                    <i />
                                    {t(STATUS[r.status][0])}
                                  </span>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        );
                      })}
                    </table>
                  </div>
                  <p className="hint">
                    {c.team.more ? `${t("Showing the latest 1000.")} ` : ""}
                    {t("Times are in your time zone. A stretch never clocked out has no hours.")}{" "}
                    <button type="button" className="link" onClick={onAttendance}>
                      {t("Attendance report (PDF or Excel)")} →
                    </button>
                  </p>
                </>
              ) : (
                <p className="hint">{t("Nobody clocked in during this period.")}</p>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
