// Reports: Work reports and Punch for everyone; Business reports and Trackers for managers and up.
import { useEffect, useState } from "react";
import type { Me } from "../api";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import BusinessReports from "./reports/Business";
import Punch from "./reports/Punch";
import Trackers from "./reports/Trackers";
import WorkReports from "./reports/WorkReports";

type Tab = "business" | "work" | "trackers" | "punch";
const KEY = "cw.reports.tab";

export default function Reports({ me, onCrumb, refreshMe }: { me: Me; onCrumb: (text: string) => void; refreshMe: () => void }) {
  const { t } = useLang();
  const manager = ["manager", "admin"].includes(me.user.role);
  const tabs: { key: Tab; label: string; icon: string }[] = [
    ...(manager ? [{ key: "business" as Tab, label: "Business reports", icon: "chart" }] : []),
    { key: "work", label: "Work reports", icon: "file" },
    ...(manager ? [{ key: "trackers" as Tab, label: "Trackers", icon: "history" }] : []),
    { key: "punch", label: "Punch", icon: "clock" },
  ];
  const [tab, setTab] = useState<Tab>(() => {
    try {
      const kept = localStorage.getItem(KEY) as Tab | null;
      if (kept && tabs.some((x) => x.key === kept)) return kept;
    } catch {
      /* first time */
    }
    return tabs[0].key;
  });
  const [attendance, setAttendance] = useState(0);
  const owner = `${me.user.id}@${me.business.username}`;
  const current = tabs.find((x) => x.key === tab) ?? tabs[0];

  useEffect(() => {
    onCrumb(t(current.label));
    try {
      localStorage.setItem(KEY, current.key);
    } catch {
      /* this time only */
    }
  }, [current, onCrumb, t]);

  return (
    <div className="page">
      <nav className="tabs" aria-label={t("Reports")}>
        {tabs.map((x) => (
          <button key={x.key} type="button" className={`tab${x.key === current.key ? " on" : ""}`} aria-current={x.key === current.key ? "page" : undefined} onClick={() => setTab(x.key)}>
            <Icon name={x.icon} size={16} />
            {t(x.label)}
          </button>
        ))}
      </nav>
      {current.key === "business" && <BusinessReports key={attendance} owner={owner} initialReport={attendance ? "attendance" : undefined} />}
      {current.key === "work" && <WorkReports owner={owner} />}
      {current.key === "trackers" && <Trackers owner={owner} />}
      {current.key === "punch" && (
        <Punch
          owner={owner}
          refreshMe={refreshMe}
          onAttendance={() => {
            setAttendance((n) => n + 1);
            setTab("business");
          }}
        />
      )}
    </div>
  );
}
