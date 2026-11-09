import { useState } from "react";
import { Collapse } from "../../design/Controls";
import { Icon } from "../../design/Icon";
import { useT } from "../../i18n/i18n";

export type WordSort = "newest" | "oldest" | "az";
export type WordMask = "term" | "gloss" | null;
export interface WordView { query: string; sort: WordSort; mask: WordMask }
export const DEFAULT_WORD_VIEW: WordView = { query: "", sort: "newest", mask: null };

const SORTS: { value: WordSort; label: string }[] = [
  { value: "newest", label: "Newest" }, { value: "oldest", label: "Oldest" }, { value: "az", label: "A–Z" },
];
const MASKS: { value: Exclude<WordMask, null>; label: string }[] = [
  { value: "gloss", label: "Hide meanings" }, { value: "term", label: "Hide words" },
];

// Vietnamese meanings can be searched without typing their tone marks.
function plain(text: string): string {
  return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").split(String.fromCodePoint(0x111)).join("d");
}

// The server lists the most recently saved word first, so that order is "newest".
export function applyWordView<Word extends { text: string; gloss: string | null }>(words: readonly Word[], view: WordView, locale?: string): Word[] {
  const query = plain(view.query.trim());
  const found = query ? words.filter(word => plain(word.text).includes(query) || plain(word.gloss ?? "").includes(query)) : [...words];
  if (view.sort === "oldest") found.reverse();
  if (view.sort === "az") found.sort((a, b) => a.text.localeCompare(b.text, locale));
  return found;
}

export function WordTools({ view, onChange, onSelect }: { view: WordView; onChange: (view: WordView) => void; onSelect?: () => void }) {
  const t = useT();
  const [options, setOptions] = useState(false);
  return <div className="word-tools">
    <div className="word-tools__bar">
      <label className="word-tools__search">
        <Icon name="search" />
        <input type="search" aria-label={t("Search words")} placeholder={t("Search words")} value={view.query}
          onChange={(event) => onChange({ ...view, query: event.target.value })} />
      </label>
      <button type="button" className="dl-icon-btn" aria-label={t("Display options")} title={t("Display options")} aria-expanded={options} onClick={() => setOptions(value => !value)}><Icon name="settings" /></button>
      {onSelect ? <button type="button" className="dl-icon-btn" aria-label={t("Select words")} title={t("Select words")} onClick={onSelect}><Icon name="check" /></button> : null}
    </div>
    <Collapse open={options}>
      <div className="word-tools__options">
        <div className="word-tools__group">
          {SORTS.map(sort => <button key={sort.value} type="button" className="dl-chip dl-chip--neutral" aria-pressed={view.sort === sort.value}
            onClick={() => onChange({ ...view, sort: sort.value })}>{t(sort.label)}</button>)}
        </div>
        <div className="word-tools__group">
          {MASKS.map(mask => <button key={mask.value} type="button" className="dl-chip dl-chip--neutral" aria-pressed={view.mask === mask.value}
            onClick={() => onChange({ ...view, mask: view.mask === mask.value ? null : mask.value })}>{t(mask.label)}</button>)}
        </div>
      </div>
    </Collapse>
  </div>;
}
