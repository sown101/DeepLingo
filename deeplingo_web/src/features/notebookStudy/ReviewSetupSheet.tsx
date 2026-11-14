import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { MAX_SESSION_WORDS, scopeHref, sessionHref } from "../review/reviewLinks";
import type { ReviewMode } from "../review/reviewModels";
import { StudyDialog } from "./StudyParts";
import type { NotebookScope, StudyWord } from "./studyTypes";

// Every way to practise runs in the one review session; each answer is graded on the server and counts toward the
// word's schedule (once per card per session).
const MODES: { mode: ReviewMode; label: string }[] = [
  { mode: "mixed", label: "Mixed" },
  { mode: "flashcard", label: "Flashcards" },
  { mode: "choice", label: "Multiple choice" },
  { mode: "listening", label: "Listening" },
  { mode: "cloze", label: "Fill in the blank" },
  { mode: "writing", label: "Writing" },
  { mode: "pronunciation", label: "Pronunciation" },
];
const DEFAULT_PICKED = 5;

export function ReviewSetupSheet({ scope, words, preselected, onClose }: { scope: NotebookScope; words: StudyWord[]; preselected?: string[]; onClose: () => void }) {
  const t = useT();
  const navigate = useNavigate();
  const [picked, setPicked] = useState(() => new Set(preselected ?? words.slice(0, DEFAULT_PICKED).map((word) => word.conceptId)));
  const [mode, setMode] = useState<ReviewMode>("mixed");
  const toggleWord = (id: string) => setPicked((current) => {
    const next = new Set(current);
    if (!next.delete(id)) next.add(id);
    return next;
  });
  const chosen = words.filter((word) => picked.has(word.conceptId));
  const language = chosen[0]?.languageCode ?? words[0]?.languageCode ?? "";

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
      <div className="nb-sep" />
      <h3 className="st-group"><T>How to practise</T></h3>
      <div className="nb-chips" role="radiogroup" aria-label={t("How to practise")}>
        {MODES.map((item) => <button key={item.mode} type="button" role="radio" aria-checked={mode === item.mode}
          className={`nb-chip${mode === item.mode ? " on" : ""}`} onClick={() => setMode(item.mode)}>{t(item.label)}</button>)}
      </div>
      {chosen.length > MAX_SESSION_WORDS ? <p className="st-note"><T n={MAX_SESSION_WORDS}>{"A review takes the first {n} chosen words."}</T></p> : null}
      <button type="button" className="nb-btn main wide" disabled={chosen.length === 0 || !language}
        onClick={() => navigate(sessionHref(language, mode, chosen.map((word) => word.conceptId), scopeHref(scope)))}><T>Start</T></button>
    </StudyDialog>
  );
}
