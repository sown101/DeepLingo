import { useState, type ReactNode } from "react";
import { Collapse } from "../../design/Controls";
import { Icon } from "../../design/Icon";
import type { WordMask } from "./WordTools";

// One word in any list of words: the term and its meaning at a glance; tapping the row opens its
// examples and actions, so the list itself carries no buttons.
export function WordRow({ text, gloss, levelLabel, rung, badge, toggleLabel, mask = null, selection, children }: {
  text: string;
  gloss: string | null;
  levelLabel: string | null;
  rung: number;
  badge?: ReactNode;
  toggleLabel?: string;
  mask?: WordMask;
  selection?: { selected: boolean; label: string; onToggle: () => void };
  children: (open: boolean) => ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const open = expanded && !selection;
  const classes = ["word-row", open ? "is-open" : "", mask ? `mask-${mask}` : "", selection?.selected ? "is-selected" : ""].filter(Boolean).join(" ");
  const head = selection
    ? { "aria-pressed": selection.selected, "aria-label": selection.label, onClick: selection.onToggle }
    : { "aria-expanded": open, "aria-label": toggleLabel, onClick: () => setExpanded(value => !value) };
  return <li className={classes}>
    <button type="button" className="word-row__head" {...head}>
      {selection
        ? <span className="word-row__check" aria-hidden="true"><Icon name="check" /></span>
        : <span className={rung >= 3 ? "word-row__stage is-using" : "word-row__stage"} aria-hidden="true" />}
      <span className="word-row__term">
        <span className="expression">{text}</span>
        {levelLabel ? <span className="level-badge">{levelLabel}</span> : null}
        {badge}
      </span>
      {gloss ? <span className="word-row__gloss">{gloss}</span> : null}
      {selection ? null : <span className="word-row__chevron" aria-hidden="true"><Icon name="chevron" /></span>}
    </button>
    <Collapse open={open}><div className="word-row__panel">{children(open)}</div></Collapse>
  </li>;
}

// How many words of a set the learner can use; the number gives the bar its meaning.
export function WordMeter({ using, total, label }: { using: number; total: number; label: string }) {
  if (total === 0) return null;
  return <div className="word-meter" role="img" aria-label={label}>
    <span className="dl-progress"><i style={{ width: `${using / total * 100}%` }} /></span>
    <span className="word-meter__count" aria-hidden="true">{using}/{total}</span>
  </div>;
}
