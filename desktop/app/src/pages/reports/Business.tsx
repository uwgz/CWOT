// Business reports: Report (which, period, PDF or Excel) and "Download your data", saved to Downloads.
import { useState } from "react";
import { webFile } from "../../api";
import { useCached } from "../../cache";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { Card, download, Field, Modal, PageHead, toast, todayIso } from "../../components/ui";

export interface ReportsPage {
  reports: { key: string; title: string; text: string }[];
  guide: { key: string; title: string; text: string; details: string[]; who: string }[];
  exports: { key: string; title: string; text: string }[];
  periods: { key: string; label: string }[];
  admin: boolean;
  today: string;
  has_logo: boolean;
  has_contacts: boolean;
  business: string;
  username: string;
  me: string;
}

/** Period, custom dates and file type — shared by Report and Download your data. */
function usePick() {
  const first = todayIso().slice(0, 8) + "01";
  const [period, setPeriod] = useState("this_month");
  const [start, setStart] = useState(first);
  const [end, setEnd] = useState(todayIso());
  const [format, setFormat] = useState("pdf");
  const query = () => {
    const q = new URLSearchParams({ period, format });
    if (period === "custom") {
      q.set("start", start);
      q.set("end", end);
    }
    return q;
  };
  return { period, setPeriod, start, setStart, end, setEnd, format, setFormat, query };
}

function PeriodFields({ p, periods, long }: { p: ReturnType<typeof usePick>; periods: ReportsPage["periods"]; long?: boolean }) {
  const { t } = useLang();
  return (
    <>
      <Field label={t("Period")}>
        <select className="input" value={p.period} onChange={(e) => p.setPeriod(e.target.value)}>
          {[...periods, { key: "custom", label: "Choose dates" }].map((x) => (
            <option key={x.key} value={x.key}>
              {t(x.label)}
            </option>
          ))}
        </select>
      </Field>
      {p.period === "custom" && (
        <div className="form-grid">
          <Field label={t("From")}>
            <input className="input" type="date" value={p.start} max={todayIso()} onChange={(e) => p.setStart(e.target.value)} />
          </Field>
          <Field label={t("To")}>
            <input className="input" type="date" value={p.end} max={todayIso()} onChange={(e) => p.setEnd(e.target.value)} />
          </Field>
        </div>
      )}
      <Field label={t("File")}>
        <select className="input" value={p.format} onChange={(e) => p.setFormat(e.target.value)}>
          <option value="pdf">{long ? t("PDF, to read and print") : "PDF"}</option>
          <option value="xlsx">{long ? t("Excel, to work with the numbers") : "Excel"}</option>
        </select>
      </Field>
    </>
  );
}

async function save(path: string, name: string, t: (s: string, v?: Record<string, string | number>) => string) {
  const { url, error } = await webFile(path);
  if (!url) {
    toast(t(error ?? "That file couldn't be made."), "bad");
    return false;
  }
  download(url, name);
  toast(t("Saved in your Downloads folder."), "good");
  return true;
}

export default function BusinessReports({ owner, initialReport }: { owner: string; initialReport?: string }) {
  const { t } = useLang();
  const { data, error } = useCached<ReportsPage>(owner, "/reports");
  const [generating, setGenerating] = useState(Boolean(initialReport));
  const [dataKey, setDataKey] = useState("");
  const [busy, setBusy] = useState(false);
  const pick = usePick();
  const chosen = data?.exports.find((x) => x.key === dataKey);

  const getData = async () => {
    if (!data || !dataKey) return;
    setBusy(true);
    const q = pick.query();
    q.set("data", dataKey);
    const ext = pick.format === "xlsx" ? "xlsx" : "pdf";
    await save(`reports/data?${q}`, `${data.username}-${dataKey}-data.${ext}`, t);
    setBusy(false);
  };

  return (
    <>
      <PageHead title={t("Business reports")} sub={t("How the business is doing, as PDF to read and print or Excel to work with the numbers")}>
        <button type="button" className="btn btn-pri btn-big" onClick={() => setGenerating(true)} disabled={!data}>
          <Icon name="download" size={16} />
          {t("Report")}
        </button>
      </PageHead>
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data && (
        <>
          <Card title={t("The reports you can make")}>
            <p className="muted small">{t("To make one, click Report, then choose the report, the period and PDF or Excel.")}</p>
            <div className="report-guide">
              {data.guide.map((r) => (
                <div key={r.key} className="report-card">
                  <span className="report-icon">
                    <Icon name={r.key === "full" ? "file" : r.key === "attendance" ? "clock" : "chart"} size={18} />
                  </span>
                  <div>
                    <b>{t(r.title)}</b>
                    <span className="muted small block">{t(r.text)}</span>
                    {r.details.length > 0 && (
                      <ul>
                        {r.details.map((d) => (
                          <li key={d}>{t(d)}</li>
                        ))}
                      </ul>
                    )}
                    <span className="pill">{t(r.who)}</span>
                  </div>
                </div>
              ))}
            </div>
            {!data.admin && <p className="hint">{t("Profit and loss, cash flow and salaries are for administrators.")}</p>}
          </Card>

          <Card title={t("Download your data")}>
            <p className="muted small">{t("Every record behind a page, one line each, to check, keep or work on in Excel.")}</p>
            <div className="data-form">
              <Field label={t("Data")}>
                <select className="input" value={dataKey} onChange={(e) => setDataKey(e.target.value)}>
                  <option value="" disabled>
                    {t("Choose what to download…")}
                  </option>
                  {data.exports.map((x) => (
                    <option key={x.key} value={x.key}>
                      {t(x.title)}
                    </option>
                  ))}
                </select>
              </Field>
              <PeriodFields p={pick} periods={data.periods} />
              <button type="button" className="btn btn-pri" onClick={getData} disabled={!dataKey || busy}>
                <Icon name="download" size={16} />
                {busy ? t("Making the file…") : t("Download")}
              </button>
            </div>
            <p className="hint">
              {chosen ? t(chosen.text) : t("Products, rental items and the team are listed as they are today; sales, movements and payments for the period you choose.")}
            </p>
            {!data.admin && <p className="hint">{t("Transactions are for administrators.")}</p>}
          </Card>

          <Card title={t("What is on every report")}>
            <ul className="report-list">
              <li>{data.has_logo ? t("Your logo") : t("CountWell One's logo — add yours in Settings")}</li>
              <li>
                {data.business} (@{data.username})
              </li>
              <li>{data.has_contacts ? t("Your contact details") : t("Contact details — add them in Settings")}</li>
              <li>{t("The period, when it was made and by whom ({name})", { name: data.me })}</li>
            </ul>
            <p className="hint">{t("The numbers are the same as on the Dashboard, Finance and Stock pages for the same dates, worked out with the formulas in Notes → Formula trees.")}</p>
          </Card>
        </>
      )}
      {generating && data && <Generate page={data} initial={initialReport} onClose={() => setGenerating(false)} />}
    </>
  );
}

function Generate({ page, initial, onClose }: { page: ReportsPage; initial?: string; onClose: () => void }) {
  const { t } = useLang();
  const pick = usePick();
  const [report, setReport] = useState(() => (page.reports.some((r) => r.key === initial) ? (initial as string) : ""));
  const [busy, setBusy] = useState(false);
  const chosen = page.reports.find((r) => r.key === report);
  const go = async () => {
    setBusy(true);
    const q = pick.query();
    q.set("report", report);
    const ok = await save(`reports/download?${q}`, `${page.username}-${report}.${pick.format === "xlsx" ? "xlsx" : "pdf"}`, t);
    setBusy(false);
    if (ok) onClose();
  };
  return (
    <Modal
      title={t("Generate report")}
      sub={t("Choose the report, the period and the file")}
      icon="chart"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={go} disabled={!report || busy}>
            <Icon name="download" size={16} />
            {busy ? t("Making the file…") : t("Generate")}
          </button>
        </>
      }
    >
      <Field label={t("Report")} hint={chosen ? t(chosen.text) : undefined}>
        <select className="input" value={report} onChange={(e) => setReport(e.target.value)} autoFocus>
          <option value="" disabled>
            {t("Choose a report…")}
          </option>
          {page.reports.map((r) => (
            <option key={r.key} value={r.key}>
              {t(r.title)}
            </option>
          ))}
        </select>
      </Field>
      <PeriodFields p={pick} periods={page.periods} long />
      <p className="hint">{t("Stock valuation and rentals are as of today, whatever the period.")}</p>
    </Modal>
  );
}
