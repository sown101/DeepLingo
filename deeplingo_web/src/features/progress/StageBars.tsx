import { useT } from "../../i18n/i18n";
import { RUNG_LABELS } from "../words/wordsModels";

// Where the learner's tracked words stand, one bar per stage. The bar is the share of all tracked words;
// the count stays beside it so nothing depends on colour or length alone. One hue, light to dark with the stage.
export function StageBars({ stages }: { stages: number[] }) {
  const t = useT();
  const total = stages.reduce((sum, count) => sum + count, 0);
  return <dl className="stage-bars" aria-label={t("Word stages")}>
    {stages.map((count, rung) => <div className="stage-row" key={rung}>
      <dt>{t(RUNG_LABELS[rung])}</dt>
      <span className="stage-track" aria-hidden="true">
        <i style={{ width: total && count ? `${Math.max(count / total * 100, 3)}%` : 0, opacity: 0.5 + rung * 0.1 }} />
      </span>
      <dd>{count}</dd>
    </div>)}
  </dl>;
}
