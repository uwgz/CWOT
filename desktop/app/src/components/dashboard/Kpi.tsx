// One figure at the top of the Dashboard: icon and name, the number, and a coloured note (▲ 12.5% vs previous 7 days).
import Icon from "../Icon";

export type Tone = "good" | "bad" | "flat";

interface Props {
  icon: string;
  label: string;
  value: string;
  unit?: string;
  note?: string | null;
  tone?: Tone;
  tip?: string;
}

export default function Kpi({ icon, label, value, unit, note, tone = "flat", tip }: Props) {
  return (
    <div className="kpi" data-tip={tip}>
      <div className="kpi-label">
        <Icon name={icon} size={16} />
        {label}
      </div>
      <div className="kpi-value">
        {value}
        {unit && <small>{unit}</small>}
      </div>
      {note && <span className={`kpi-note ${tone}`}>{note}</span>}
    </div>
  );
}
