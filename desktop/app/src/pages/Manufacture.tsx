// Manufacture (when Settings → Manufacturing is on): output, recipes, real costs, inputs and runs.
import { useEffect, useState } from "react";
import type { Making, Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import { amount, shortAmount } from "../format";
import Icon from "../components/Icon";
import Kpi from "../components/dashboard/Kpi";
import { Card, PageHead, Stale } from "../components/ui";
import { MakingModals, RecipesCard, RunsTable, type MakingDoing } from "./manufacture/Making";
import Threads from "./manufacture/Threads";

export default function Manufacture({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void }) {
  const { t } = useLang();
  const [days, setDays] = useState("30");
  const { data, stale, error, loading, reload } = useCached<Making>(`${me.user.id}@${me.business.username}`, `/manufacture?days=${days}`);
  const [doing, setDoing] = useState<MakingDoing | null>(null);
  useEffect(() => onCrumb(data ? data.label : ""), [data, onCrumb]);
  const cur = data?.currency ?? me.business.currency;
  const tt = data?.totals;
  const recipeOf = new Set<number>((data?.recipes ?? []).map((r) => r.product_id));

  return (
    <div className="page">
      <PageHead
        title={t("Manufacture")}
        sub={
          data && (
            <>
              {data.label}
              <Stale stale={stale} loading={loading} />
            </>
          )
        }
      >
        <select className="input input-auto" value={days} onChange={(e) => setDays(e.target.value)} aria-label={t("Period")}>
          {(data?.periods ?? [{ key: "30", label: "30 days" }]).map((p) => (
            <option key={p.key} value={p.key}>
              {t(p.label)}
            </option>
          ))}
        </select>
        <button type="button" className={`btn btn-icon${loading ? " spinning" : ""}`} onClick={() => reload()} data-tip={t("Refresh")} aria-label={t("Refresh")}>
          <Icon name="refresh" size={17} />
        </button>
        {data?.can_recipe && (
          <button type="button" className="btn btn-big" onClick={() => setDoing({ kind: "recipe", recipe: null })}>
            <Icon name="plus" size={16} />
            {t("New recipe")}
          </button>
        )}
        {data?.can_make && data.recipes.length > 0 && (
          <button type="button" className="btn btn-pri btn-big" onClick={() => setDoing({ kind: "make" })}>
            <Icon name="factory" size={17} />
            {t("Make")}
          </button>
        )}
      </PageHead>

      {error && !data && <div className="alert alert-bad">{error}</div>}

      {data && tt && (
        <>
          <div className="kpis kpis-4">
            <Kpi icon="factory" label={t("Runs")} value={String(tt.runs)} note={t("Cancelled runs left out")} />
            <Kpi icon="box" label={t("Made")} value={amount(tt.made - tt.spoiled)} unit="QoP" note={t("{n} spoiled", { n: amount(tt.spoiled) })} tone={tt.spoiled ? "bad" : undefined} />
            <Kpi icon="warn" label={t("Spoiled")} value={tt.made ? ((tt.spoiled * 100) / tt.made).toFixed(1) : "0"} unit="%" note={t("Of everything made")} tone={tt.spoiled ? "bad" : "good"} />
            <Kpi icon="cash" label={t("Cost of production")} value={shortAmount(tt.cost)} unit={cur} note={t("of which other costs {n}", { n: amount(tt.other, cur) })} tip={amount(tt.cost, cur)} />
          </div>

          <div className="grid">
            <RecipesCard making={data} onDo={setDoing} />

            <Threads making={data} currency={cur} />

            <Card className="span-12" title={t("Runs")}>
              {data.runs.length ? (
                <RunsTable runs={data.runs} currency={cur} canMake={data.can_make} admin={data.admin} recipeOf={recipeOf} detail onDo={setDoing} />
              ) : (
                <p className="hint">{t("Nothing made in this period. When you produce something, press Make on its recipe.")}</p>
              )}
            </Card>
          </div>
        </>
      )}

      {data && doing && (
        <MakingModals
          making={data}
          currency={cur}
          doing={doing}
          onClose={() => setDoing(null)}
          onSaved={() => {
            setDoing(null);
            reload();
          }}
        />
      )}
    </div>
  );
}
