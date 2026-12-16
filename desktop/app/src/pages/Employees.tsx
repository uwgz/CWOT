// Employees: the team, staff by job, salary payments, and every action of the website's page.
import { useEffect, useState } from "react";
import { type Credentials, type EmployeeRow, type EmployeesPage, type Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, avatarColor, day, shortAmount } from "../format";
import Icon from "../components/Icon";
import Kpi from "../components/dashboard/Kpi";
import { act, Avatar, Card, Confirm, PageHead, SearchBox, Stale } from "../components/ui";
import { PaySalary } from "./finance/Actions";
import { CredentialsModal, EmployeeModal, StatusModal, TimezoneModal, UsernameModal } from "./employees/Modals";
import { takeFind } from "../shell/nav";

type Doing =
  | { kind: "add" }
  | { kind: "edit" | "status" | "username" | "timezone" | "reset"; person: EmployeeRow }
  | { kind: "pay"; person?: EmployeeRow }
  | { kind: "creds"; creds: Credentials }
  | null;

const STATUS_TONE: Record<string, string> = { Active: "status-good", Invited: "status-brand", Inactive: "status-warn", Left: "status-bad" };

export default function Employees({ me, onCrumb, go, refreshMe }: { me: Me; onCrumb: (text: string) => void; go: (page: string) => void; refreshMe: () => void }) {
  const { t } = useLang();
  const { data, stale, error, loading, reload } = useCached<EmployeesPage>(`${me.user.id}@${me.business.username}`, "/employees");
  const [doing, setDoing] = useState<Doing>(null);
  const [offlineFor, setOfflineFor] = useState<EmployeeRow | null>(null);
  const [find, setFind] = useState(() => takeFind("employees"));
  const done = () => {
    setDoing(null);
    reload();
    refreshMe();
  };
  const k = data?.kpis;
  useEffect(() => onCrumb(data ? t(k?.headcount === 1 ? "{n} person" : "{n} people", { n: k?.headcount ?? 0 }) : ""), [data, k, onCrumb, t]);
  const cur = data?.currency ?? me.business.currency;
  const shown = (data?.people ?? []).filter((p) => !find || `${p.name} ${p.job_title} ${p.email} ${p.username}`.toLowerCase().includes(find.toLowerCase()));

  return (
    <div className="page">
      <PageHead
        title={t("Team")}
        sub={
          <>
            {me.business.name} · {t("staff and their sign-in accounts")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {data?.admin && (
          <button type="button" className="btn btn-big" onClick={() => setDoing({ kind: "pay" })} disabled={!data.salary?.staff.length}>
            <Icon name="wallet" size={16} />
            {t("Pay salary")}
          </button>
        )}
        <button type="button" className="btn btn-pri btn-big" onClick={() => setDoing({ kind: "add" })} disabled={!data}>
          <Icon name="user_plus" size={17} />
          {t("Add team member")}
        </button>
      </PageHead>

      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data && k && (
        <>
          <div className="kpis kpis-4">
            <Kpi icon="people" label={t("Headcount")} value={String(k.headcount)} note={t("Current staff")} />
            <Kpi icon="cash" label={t("Monthly payroll")} value={shortAmount(k.payroll)} unit={cur} note={t("Total salaries")} tip={`${amount(k.payroll, cur)} ${t("a month")}`} />
            <Kpi icon="key" label={t("Invited")} value={String(k.invited)} note={t("Not signed in yet")} tip={t("Have a temporary password and have not signed in yet")} />
            <Kpi icon="chart" label={t("Average salary")} value={shortAmount(k.average)} unit={cur} note={t("Per person with a salary")} />
          </div>

          {data.people.length ? (
            <div className="grid">
              <Card className="span-12" extra={find ? <SearchBox value={find} onSearch={setFind} placeholder={t("Find a person…")} /> : undefined}>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{t("Name")}</th>
                        <th>{t("Contact")}</th>
                        <th>{t("Started")}</th>
                        <th className="num">
                          {t("Salary")} ({cur})
                        </th>
                        <th>{t("Access")}</th>
                        {data.admin && <th>{t("Last seen")}</th>}
                        <th>{t("Status")}</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((p) => (
                        <tr key={p.id} className={p.status === "left" ? "row-off" : ""} data-tip={p.username ? `${p.name} · ${t("signs in as {u}", { u: p.username })}` : p.name}>
                          <td>
                            <span className="who">
                              <Avatar name={p.name} size={34} />
                              <span>
                                <b>{p.name}</b>
                                <div className="muted small">{p.job_title}</div>
                              </span>
                            </span>
                          </td>
                          <td>
                            {p.email || "—"}
                            <div className="muted small nowrap">{p.phone || t("No phone")}</div>
                          </td>
                          <td className="nowrap">{p.start_date ? day(p.start_date) : "—"}</td>
                          <td className="num">{amount(p.salary)}</td>
                          <td>{p.access_label ? t(p.access_label) : "—"}</td>
                          {data.admin && (
                            <td className="nowrap">
                              {p.seen && p.seen.how !== "never" && p.seen.device && (
                                <span
                                  className="seen-device"
                                  data-tip={t(p.seen.device === "phone" ? "On a phone" : p.seen.device === "app" ? "On the Windows app" : "On a computer")}
                                  aria-label={t(p.seen.device === "phone" ? "On a phone" : p.seen.device === "app" ? "On the Windows app" : "On a computer")}
                                >
                                  <Icon name={p.seen.device === "phone" ? "phone" : "monitor"} size={15} />
                                </span>
                              )}
                              {!p.seen ? (
                                <span className="faint">—</span>
                              ) : p.seen.how === "live" ? (
                                <span className="live-dot" data-tip={t("Live: using the app now")} aria-label={t("Live")} />
                              ) : p.seen.how === "never" ? (
                                <span className="faint" data-tip={t("Has not signed in yet")}>
                                  —
                                </span>
                              ) : (
                                <span
                                  className={`mono ${p.seen.tone === "bad" ? "tone-bad strong" : p.seen.tone === "warn" ? "tone-warn strong" : "muted"}`}
                                  data-tip={p.seen.at ? `${t("Last used the app")}: ${new Date(p.seen.at).toLocaleString()}` : undefined}
                                >
                                  {p.seen.label}
                                </span>
                              )}
                            </td>
                          )}
                          <td>
                            <span className={`status ${STATUS_TONE[p.display_status] ?? "status-good"}`}>
                              <i />
                              {t(p.display_status)}
                            </span>
                          </td>
                          <td className="row-actions">
                            {p.can.edit && (
                              <button type="button" className="icon-btn" data-menu-main data-menu-label={t("Edit")} onClick={() => setDoing({ kind: "edit", person: p })} data-tip={t("Edit name, contact, job, salary or access")} aria-label={t("Edit")}>
                                <Icon name="edit" size={17} />
                              </button>
                            )}
                            {p.can.pay && (
                              <button type="button" className="btn btn-sm" data-menu-label={t("Pay salary")} onClick={() => setDoing({ kind: "pay", person: p })} data-tip={t("Pay {name}", { name: p.name })}>
                                {t("Pay")}
                              </button>
                            )}
                            {data.admin && p.offline !== null && p.offline !== undefined && (
                              <button
                                type="button"
                                className={`icon-btn${p.offline ? " on-brand" : ""}`}
                                onClick={() => setOfflineFor(p)}
                                data-tip={p.offline ? t("May work offline (desktop app): click to stop") : t("May not work offline: click to allow")}
                                aria-label={t("Working offline")}
                                data-menu-label={p.offline ? t("Stop offline work") : t("Allow offline work")}
                              >
                                <Icon name="globe" size={17} />
                              </button>
                            )}
                            {p.can.status && (
                              <button type="button" className="btn btn-sm" data-menu-label={t("Change status")} onClick={() => setDoing({ kind: "status", person: p })} data-tip={t("Active, inactive or left")}>
                                {t("Status")}
                              </button>
                            )}
                            {p.can.manage ? (
                              <>
                                <button type="button" className="icon-btn" onClick={() => setDoing({ kind: "username", person: p })} data-tip={`${t("Change username")} (${p.username})`} aria-label={t("Change username")}>
                                  <Icon name="user" size={17} />
                                </button>
                                <button
                                  type="button"
                                  className="icon-btn"
                                  onClick={() => setDoing({ kind: "timezone", person: p })}
                                  data-tip={`${t("Time zone")}: ${(p.timezone || t("same as the business")).replace(/_/g, " ")}`}
                                  aria-label={t("Time zone")}
                                >
                                  <Icon name="clock" size={17} />
                                </button>
                                <button
                                  type="button"
                                  className="icon-btn"
                                  onClick={() => setDoing({ kind: "reset", person: p })}
                                  data-tip={t("Reset password — give {name} a new temporary password", { name: p.first_name })}
                                  aria-label={t("Reset password")}
                                >
                                  <Icon name="key" size={17} />
                                </button>
                              </>
                            ) : null}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {find && !shown.length && <p className="empty">{t("Nobody matches.")}</p>}
              </Card>

              <Card className={data.admin ? "span-6" : "span-12"} title={t("Staff by job")}>
                {data.jobs.length ? (
                  <JobBars jobs={data.jobs} />
                ) : (
                  <p className="hint">{t("No one yet.")}</p>
                )}
              </Card>
              {data.admin && (
                <Card
                  className="span-6"
                  title={t("Recent salary payments")}
                  extra={
                    <button type="button" className="link" onClick={() => go("finance")}>
                      {t("See all →")}
                    </button>
                  }
                >
                  {data.recent_payments.length ? (
                    data.recent_payments.map((p, i) => (
                      <div className="list-item" key={i} data-tip={`${p.period} · ${t("basic")} ${amount(p.basic)}${p.bonus ? ` · ${t("bonus")} ${amount(p.bonus)}` : ""}`}>
                        <Avatar name={p.name} />
                        <div className="list-meta">
                          <div>{p.name}</div>
                          <div>
                            {t(p.period)} · {day(p.date)}
                          </div>
                        </div>
                        <b>{amount(p.net)}</b>
                      </div>
                    ))
                  ) : (
                    <p className="hint">{t("No salary payments yet.")}</p>
                  )}
                </Card>
              )}
            </div>
          ) : (
            <Card>
              <div className="empty-big">
                <Icon name="people" size={44} />
                <b>{t("No team members yet")}</b>
                <p>{t("Add your first team member. They get a username and temporary password to sign in.")}</p>
                <button type="button" className="btn btn-pri" onClick={() => setDoing({ kind: "add" })}>
                  <Icon name="user_plus" size={16} />
                  {t("Add team member")}
                </button>
              </div>
            </Card>
          )}
        </>
      )}

      {data && doing?.kind === "add" && (
        <EmployeeModal page={data} person={null} onClose={() => setDoing(null)} onSaved={done} onCreated={(creds) => { reload(); setDoing({ kind: "creds", creds }); }} />
      )}
      {data && doing?.kind === "edit" && (
        <EmployeeModal page={data} person={doing.person} onClose={() => setDoing(null)} onSaved={done} onCreated={(creds) => setDoing({ kind: "creds", creds })} />
      )}
      {doing?.kind === "creds" && <CredentialsModal business={data?.business ?? me.business.username} creds={doing.creds} onClose={() => setDoing(null)} />}
      {offlineFor && (
        <Confirm
          title={offlineFor.offline ? t("Stop {name} working offline?", { name: offlineFor.first_name }) : t("Let {name} work offline?", { name: offlineFor.first_name })}
          text={
            offlineFor.offline
              ? t("They can no longer take the business offline. A session they already started goes on until it ends.")
              : t("They can take the business offline in the desktop app. Meanwhile everyone else, you included, can only view.")
          }
          action={offlineFor.offline ? t("Stop") : t("Allow")}
          danger={false}
          onClose={() => setOfflineFor(null)}
          onYes={async () => {
            const res = await act(`employees/${offlineFor.ref}/offline`, { allow: offlineFor.offline ? "" : "1" });
            setOfflineFor(null);
            if (res.ok) reload();
          }}
        />
      )}
      {doing?.kind === "status" && <StatusModal person={doing.person} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "username" && <UsernameModal person={doing.person} onClose={() => setDoing(null)} onSaved={done} />}
      {data && doing?.kind === "timezone" && <TimezoneModal page={data} person={doing.person} onClose={() => setDoing(null)} onSaved={done} />}
      {doing?.kind === "reset" && (
        <Confirm
          title={t("Give {name} a new temporary password?", { name: doing.person.first_name })}
          text={t("{name}'s current password stops working. You'll see the new one once, to give to them.", { name: doing.person.name })}
          action={t("Reset password")}
          danger={false}
          onClose={() => setDoing(null)}
          onYes={async () => {
            const res = await act(`employees/${encodeURIComponent(doing.person.ref)}/reset-password`);
            if (res.ok && res.credentials) setDoing({ kind: "creds", creds: res.credentials });
            else setDoing(null);
          }}
        />
      )}
      {data?.salary && doing?.kind === "pay" && (
        <PaySalary page={{ currency: data.currency, salary: data.salary }} employee={doing.person?.id} onClose={() => setDoing(null)} onSaved={done} />
      )}
    </div>
  );
}

function JobBars({ jobs }: { jobs: { name: string; count: number }[] }) {
  const { t } = useLang();
  const top = Math.max(1, ...jobs.map((j) => j.count));
  return (
    <div>
      {jobs.map((j) => (
        <div className="bar-row" key={j.name} data-tip={`${j.name}: ${t(j.count === 1 ? "{n} person" : "{n} people", { n: j.count })}`}>
          <span className="bar-name">{j.name}</span>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(j.count * 100) / top}%`, background: avatarColor(j.name) }} />
          </div>
          <b>{j.count}</b>
        </div>
      ))}
    </div>
  );
}
