import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { StudyDialog, StudySwitch } from "./StudyParts";
import { MAX_REVIEW_WORDS, reviewHref, reviewIsCapped, scopePath, type ExtraType, type PracticeRouteState, type StudyDisplay } from "./studySession";
import type { NotebookScope, StudyWord } from "./studyTypes";

type TypeKey = "mcq" | "cloze" | ExtraType;

const SCHEDULE_TYPES: { key: TypeKey; title: string }[] = [
  { key: "mcq", title: "Multiple choice" },
  { key: "cloze", title: "Fill in the blank" },
];
const EXTRA_TYPES: { key: ExtraType; title: string }[] = [
  { key: "match", title: "Match pairs" },
  { key: "order", title: "Order the sentence" },
  { key: "write", title: "Write the word" },
  { key: "speak", title: "Pronunciation" },
];
const DEFAULT_PICKED = 5;

export function ReviewSetupSheet({ scope, words, preselected, onClose }: { scope: NotebookScope; words: StudyWord[]; preselected?: string[]; onClose: () => void }) {
  const t = useT();
  const navigate = useNavigate();
  const [picked, setPicked] = useState(() => new Set(preselected ?? words.slice(0, DEFAULT_PICKED).map((word) => word.conceptId)));
  const [display, setDisplay] = useState<StudyDisplay>({ showAnswer: true, images: true, reading: true });
  const [types, setTypes] = useState<Set<TypeKey>>(new Set<TypeKey>(["mcq"]));

  const toggleWord = (id: string) => setPicked((current) => {
    const next = new Set(current);
    if (!next.delete(id)) next.add(id);
    return next;
  });
  const toggleType = (key: TypeKey) => setTypes((current) => {
    const next = new Set(current);
    if (!next.delete(key)) next.add(key);
    return next;
  });
  const typeSwitch = ({ key, title }: { key: TypeKey; title: string }) => (
    <StudySwitch key={key} label={t(title)} on={types.has(key)} onToggle={() => toggleType(key)} />
  );

  const chosen = words.filter((word) => picked.has(word.conceptId)).map((word) => word.conceptId);
  const wholeScope = chosen.length === words.length;
  const extras = EXTRA_TYPES.map((type) => type.key).filter((key) => types.has(key));
  const hasSchedule = types.has("mcq") || types.has("cloze");
  const capped = hasSchedule && reviewIsCapped(scope, chosen.length, wholeScope);

  function start() {
    const server = hasSchedule ? reviewHref(scope, chosen, !types.has("mcq") ? "cloze" : types.has("cloze") ? "both" : "mcq", wholeScope) : null;
    if (extras.length === 0) {
      if (server) navigate(server);
      return;
    }
    const state: PracticeRouteState = { conceptIds: chosen, types: extras, display, reviewHref: server };
    navigate(scopePath(scope, "practice"), { state });
  }

  return (
    <StudyDialog label={t("Review settings")} className="sheet" onClose={onClose}>
      <div className="nb-grip" />
      <div className="nb-m-head">
        <span><T>Review settings</T></span>
        <button type="button" aria-label={t("Close")} onClick={onClose}><Icon name="close" /></button>
      </div>
      <div className="nb-row-between">
        <span><T n={chosen.length}>{"Words: {n}"}</T></span>
        <button type="button" className="nb-link" onClick={() => setPicked(new Set(words.map((word) => word.conceptId)))}><T>Select all</T></button>
      </div>
      <div className="nb-chips">
        {words.map((word) => (
          <button key={word.conceptId} type="button" className={`nb-chip${picked.has(word.conceptId) ? " on" : ""}`} aria-pressed={picked.has(word.conceptId)}
            lang={word.languageCode} onClick={() => toggleWord(word.conceptId)}>
            {word.text}{word.traditional ? `【${word.traditional}】` : ""}
          </button>
        ))}
      </div>
      <StudySwitch label={t("Show the answer right away")} on={display.showAnswer} onToggle={() => setDisplay({ ...display, showAnswer: !display.showAnswer })} />
      <StudySwitch label={t("Images")} on={display.images} onToggle={() => setDisplay({ ...display, images: !display.images })} />
      <StudySwitch label={t("Show reading")} on={display.reading} onToggle={() => setDisplay({ ...display, reading: !display.reading })} />
      <div className="nb-sep" />
      <h3 className="st-group"><T>Counts toward your schedule</T></h3>
      {SCHEDULE_TYPES.map(typeSwitch)}
      <h3 className="st-group"><T>Extra practice</T></h3>
      {EXTRA_TYPES.map(typeSwitch)}
      {capped ? <p className="st-note"><T n={MAX_REVIEW_WORDS}>{"A scheduled review takes the first {n} chosen words."}</T></p> : null}
      <button type="button" className="nb-btn main wide" disabled={chosen.length === 0 || types.size === 0} onClick={start}><T>Start</T></button>
    </StudyDialog>
  );
}
