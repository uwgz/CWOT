// Org chart: partners above, who reports to whom below (managers set it, no loops; administrators manage partners).
import { useEffect, useMemo, useState } from "react";
import { type Me, type OrgPage } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import Kpi from "../components/dashboard/Kpi";
import { act, Avatar, Card, Confirm, Field, Modal, PageHead, Stale } from "../components/ui";
import { PartnerForm } from "./Partners";

type Person = OrgPage["people"][number];
type Partner = OrgPage["partners"][number];

export default function Org({ me, onCrumb, go }: { me: Me; onCrumb: (text: string) => void; go: (page: string) => void }) {
  const { t } = useLang();
  const { data, stale, error, loading, reload } = useCached<OrgPage>(`${me.user.id}@${me.business.username}`, "/org");
  const [moving, setMoving] = useState<Person | null>(null);
  const [partner, setPartner] = useState<Partner | null | undefined>(undefined);
  const byId = useMemo(() => new Map((data?.people ?? []).map((p) => [p.id, p])), [data]);
  useEffect(() => onCrumb(data ? t(data.people.length === 1 ? "{n} person" : "{n} people", { n: data.people.length }) : ""), [data, onCrumb, t]);
  const canSeeEmployees = me.pages.some((p) => p.key === "employees");

  const node = (id: number) => {
    const p = byId.get(id);
    if (!p || !data) return null;
    const kids = data.children[String(id)] ?? [];
    const boss = p.manager_id ? byId.get(p.manager_id) : undefined;
    return (
      <li key={id}>
        <div
          className="org-node"
          data-tip={`${p.name} · ${p.job_title}${p.role ? ` · ${t(p.role)}` : ""}${kids.length ? ` · ${t(kids.length === 1 ? "{n} report" : "{n} reports", { n: kids.length })}` : ""}`}
        >
          <Avatar name={p.name} size={40} />
          <b>{p.name}</b>
          <span className="muted small">{p.job_title}</span>
          {data.can_edit && (
            <button type="button" className="link small" onClick={() => setMoving(p)}>
              {boss ? `${t("Reports to")} ${boss.first_name}` : t("Set who they report to")}
            </button>
          )}
        </div>
        {kids.length > 0 && <ul>{kids.map(node)}</ul>}
      </li>
    );
  };

  return (
    <div className="page">
      <PageHead
        title={t("Org chart")}
        sub={
          <>
            {me.business.name} · {t("partners, and who reports to whom")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {data?.can_edit && canSeeEmployees && (
          <button type="button" className="btn btn-big" onClick={() => go("employees")}>
            <Icon name="people" size={16} />
            {t("Team")}
          </button>
        )}
        {data?.can_edit_partners && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setPartner(null)}>
            <Icon name="handshake" size={16} />
            {t("Add partner")}
          </button>
        )}
      </PageHead>

      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data && (data.people.length || data.partners.length ? (
        <>
          <div className="kpis kpis-4">
            <Kpi icon="people" label={t("People")} value={String(data.people.length)} note={t("Current staff")} />
            <Kpi icon="org" label={t("Managers")} value={String(data.managers)} note={t("People with a team")} tip={t("Team members who have at least one person reporting to them")} />
            <Kpi icon="chart" label={t("Largest team")} value={String(data.biggest)} unit={t("people")} note={t("Reporting to one person")} />
            <Kpi icon="handshake" label={t("Partners")} value={String(data.partners.length)} note={t("Outside the business")} />
          </div>
          <Card className="org-card">
            <div className="org-wrap">
              {data.partners.length > 0 && (
                <>
                  <ul className="org-up">
                    {data.partners.map((pt) => {
                      const inner = (
                        <>
                          <span className="org-partner-icon" style={{ background: `${pt.color}1f`, color: pt.color }}>
                            <Icon name={pt.icon} size={18} />
                          </span>
                          <b>{pt.name}</b>
                          <span className="muted small">{t(pt.kind)}</span>
                          {pt.contact && <span className="faint small">{pt.contact}</span>}
                        </>
                      );
                      const tip = `${pt.name} · ${t(pt.kind)}${pt.note ? ` · ${pt.note}` : ""}`;
                      return (
                        <li key={pt.id}>
                          {data.can_edit_partners ? (
                            <button type="button" className="org-partner clickable" onClick={() => setPartner(pt)} data-tip={`${tip} · ${t("click to edit")}`}>
                              {inner}
                            </button>
                          ) : (
                            <div className="org-partner" data-tip={tip}>
                              {inner}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                  <div className="org-stem" />
                </>
              )}
              <div className="org-tree">
                <ul>
                  <li>
                    <div className="org-node org-business" data-tip={`${data.business} · ${data.people.length} ${t("people")} · ${data.partners.length} ${t("partners")}`}>
                      <span className="org-business-icon">
                        <Icon name="building" size={20} />
                      </span>
                      <b>{data.business}</b>
                      <span className="small">{t("This business")}</span>
                    </div>
                    {data.roots.length > 0 && <ul>{data.roots.map(node)}</ul>}
                  </li>
                </ul>
              </div>
            </div>
          </Card>
          <p className="hint">
            {data.can_edit ? `${t("Click “Reports to” under a person to move them.")} ` : ""}
            {data.can_edit_partners ? `${t("Click a partner to edit or remove it.")} ` : ""}
            {t("New team members start at the top until you set who they report to.")}
          </p>
        </>
      ) : (
        <Card>
          <div className="empty-big">
            <Icon name="org" size={44} />
            <b>{t("No one on the chart yet")}</b>
            <p>{t("Add team members first. Then set who each person reports to and the chart draws itself.")}</p>
            {data.can_edit && canSeeEmployees && (
              <button type="button" className="btn btn-pri" onClick={() => go("employees")}>
                <Icon name="user_plus" size={16} />
                {t("Add team members")}
              </button>
            )}
          </div>
        </Card>
      ))}

      {data && moving && (
        <ManagerModal
          page={data}
          person={moving}
          onClose={() => setMoving(null)}
          onSaved={() => {
            setMoving(null);
            reload();
          }}
        />
      )}
      {data && partner !== undefined && (
        <PartnerModal
          page={data}
          partner={partner}
          onClose={() => setPartner(undefined)}
          onSaved={() => {
            setPartner(undefined);
            reload();
          }}
        />
      )}
    </div>
  );
}

function ManagerModal({ page, person, onClose, onSaved }: { page: OrgPage; person: Person; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [manager, setManager] = useState(person.manager_id ? String(person.manager_id) : "");
  const [busy, setBusy] = useState(false);
  const blocked = new Set([person.id, ...person.below]);
  const save = async () => {
    setBusy(true);
    const res = await act(`org-chart/${encodeURIComponent(person.ref)}/manager`, { manager_id: manager });
    setBusy(false);
    if (res.ok) onSaved();
  };
  return (
    <Modal
      title={t("Reports to")}
      sub={t("Who is this person's manager?")}
      icon="org"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <b>{person.name}</b>
      <Field label={t("Manager")} hint={t("People already in their team can't be picked (that would make a loop).")}>
        <select className="input" value={manager} onChange={(e) => setManager(e.target.value)}>
          <option value="">{t("Nobody — top of the chart")}</option>
          {page.people.map((p) => (
            <option key={p.id} value={p.id} disabled={blocked.has(p.id)}>
              {p.name} · {p.job_title}
            </option>
          ))}
        </select>
      </Field>
    </Modal>
  );
}

function PartnerModal({ page, partner, onClose, onSaved }: { page: OrgPage; partner: Partner | null; onClose: () => void; onSaved: () => void }) {
  // the same window as the Partners page (name, type, phone, email, address, note), saved where the website saves
  const { t } = useLang();
  const [removing, setRemoving] = useState(false);
  return (
    <>
      <PartnerForm
        page={{ types: page.partner_types.map((k) => ({ key: k })) }}
        partner={partner}
        back="org"
        onClose={onClose}
        onSaved={onSaved}
        onRemove={() => setRemoving(true)}
      />
      {removing && partner && (
        <Confirm
          title={t("Remove this partner?")}
          text={t("They are taken off the org chart.")}
          action={t("Remove")}
          onClose={() => setRemoving(false)}
          onYes={async () => {
            const res = await act(`partners/${partner.id}/delete`, { back: "org" });
            setRemoving(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}
