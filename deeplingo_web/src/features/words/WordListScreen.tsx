import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import {
  addReports,
  emptyReport,
  listErrorCode,
  splitIntoBatches,
  type ImportReport,
  type WaitingLine,
} from "./listsModels";
import { T, useT, tr } from "../../i18n/i18n";
import { Icon } from "../../design/Icon";
import { Collapse, FilterTabs } from "../../design/Controls";
import { StudyModes } from "./StudyModes";
import { WordExamples } from "./MyWordsScreen";
import { WordMeter, WordRow } from "./WordRow";
import { RUNG_LABELS } from "./wordsModels";

type Filter = "all" | "learning" | "using";
const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" }, { value: "learning", label: "Still learning" }, { value: "using", label: "Can use" },
];

interface Progress {
  done: number;
  total: number;
  report: ImportReport;
  failedAt: number | null; // 1-based batch that could not be sent; null when none failed
}

// L1b: one list. Paste words (one per line, an optional meaning after a comma or tab); the server
// matches each one to the dictionary. Lines with several meanings wait for the learner's pick and
// lines it cannot find wait to be dismissed. Nothing here makes a word known.
export function WordListScreen() {
  const t = useT();
  const { listId = "" } = useParams();
  const { lists } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const key = ["word-list", listId];
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [showWaiting, setShowWaiting] = useState(false);
  const detail = useQuery({ queryKey: key, queryFn: () => lists.detail(listId) });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: key });
    void queryClient.invalidateQueries({ queryKey: ["word-lists"] });
    void queryClient.invalidateQueries({ queryKey: ["my-words"] });
  };
  const removeList = useMutation({
    mutationFn: () => lists.remove(listId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["word-lists"] });
      navigate("/words/lists");
    },
  });
  const removeWord = useMutation({ mutationFn: (conceptId: string) => lists.removeWord(listId, conceptId), onSuccess: refresh });

  if (detail.isLoading) return <p role="status"><T>Loading the notebook…</T></p>;
  if (detail.isError || !detail.data) {
    const missing = detail.error instanceof ApiError && detail.error.status === 404;
    return (
      <section className="stack" role="alert">
        <p className="error">{missing ? <T>This notebook was not found.</T> : <T>The notebook could not be loaded.</T>}</p>
        <Link className="dl-btn dl-btn--secondary" to="/words/lists"><T>Back to notebooks</T></Link>
      </section>
    );
  }
  const list = detail.data;
  const inFilter = (rung: number, value: Filter) => value === "all" || (value === "using") === (rung >= 3);
  const using = list.words.filter(word => inFilter(word.rung, "using")).length;
  const shown = list.words.filter(word => inFilter(word.rung, filter));

  return (
    <section className="stack word-list-detail">
      <div className="notebook-side">
      <header className="notebook-hero">
        <div className="page-head page-head--back">
          <Link className="dl-icon-btn" to="/words/lists" aria-label={t("Back to notebooks")} title={t("Back to notebooks")}><Icon name="back" /></Link>
          <h1>{list.name}</h1>
          <span className="notebook-language">{list.languageCode.toUpperCase()}</span>
          <button type="button" className="dl-btn dl-btn--primary dl-btn--sm notebook-add" aria-expanded={adding} onClick={() => setAdding(value => !value)}><Icon name="plus" /><T>Add</T></button>
        </div>
        <WordMeter using={using} total={list.wordCount} label={t("{using} of {total} words you can use", { using, total: list.wordCount })} />
      </header>

      <StudyModes groupId={listId} />

      <Collapse open={adding}><ImportBox listId={listId} onDone={refresh} /></Collapse>
      </div>

      <div className="notebook-main">
      {list.waiting.length > 0 ? (
        <section className="notebook-waiting" aria-labelledby="waiting-heading">
          <h2 id="waiting-heading">
            <button type="button" className="notebook-waiting__toggle" aria-expanded={showWaiting} onClick={() => setShowWaiting(value => !value)}>
              <span><T length={list.waiting.length}>{"Waiting for you · {length}"}</T></span>
              <span className="word-row__chevron" aria-hidden="true"><Icon name="chevron" /></span>
            </button>
          </h2>
          <Collapse open={showWaiting}>
            <ul className="notebook-waiting__list">
              {list.waiting.map((line) => (
                <WaitingRow key={line.id} listId={listId} line={line} onChanged={refresh} />
              ))}
            </ul>
          </Collapse>
        </section>
      ) : null}

      <section className="stack" aria-labelledby="words-heading">
        <h2 id="words-heading" className="sr-only"><T>Words</T></h2>
        {list.words.length === 0 ? <div className="empty-state words-empty"><Icon name="book" /><p><T>No words in this notebook yet.</T></p></div>
          : <FilterTabs label={t("Filter words")} value={filter} onChange={setFilter}
              items={FILTERS.map(({ value, label }) => ({ value, label: t(label), count: list.words.filter(word => inFilter(word.rung, value)).length }))} />}
        {list.words.length > 0 && shown.length === 0 ? <div className="empty-state words-empty"><Icon name="book" /><p><T>No words here.</T></p></div> : null}
        <ul className="word-list dl-stagger">
          {shown.map((word) => (
            <WordRow key={word.conceptId} text={word.text} gloss={word.gloss} levelLabel={word.levelLabel} rung={word.rung}
                     toggleLabel={t("Examples for {word}", { word: word.text })}>
              {(open) => <>
                <WordExamples word={word} open={open} />
                <div className="word-row__foot">
                  <div className="word-row__facts">
                    <span className="rung">{t(RUNG_LABELS[word.rung] ?? RUNG_LABELS[0])}</span>
                    {word.aboveLevel ? <span className="badge above-level"><T>Above your level</T></span> : null}
                  </div>
                  <div className="word-row__actions">
                    <button type="button" className="dl-btn dl-btn--danger dl-btn--sm" disabled={removeWord.isPending}
                            aria-label={t("Remove {word} from this notebook", { word: word.text })}
                            onClick={() => removeWord.mutate(word.conceptId)}>
                      <Icon name="trash" />
                      <T>Remove from notebook</T>
                    </button>
                  </div>
                </div>
              </>}
            </WordRow>
          ))}
        </ul>
        {removeWord.isError ? <p className="error" role="alert"><T>That word could not be removed. Please try again.</T></p> : null}
      </section>

      <div className="stack notebook-delete">
        <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={removeList.isPending}
                onClick={() => {
                  if (window.confirm(tr("Delete this notebook? Its words stay in My words."))) removeList.mutate();
                }}>
          <T>Delete notebook</T>
        </button>
        {removeList.isError ? <p className="error" role="alert"><T>The notebook could not be deleted. Please try again.</T></p> : null}
      </div>
      </div>
    </section>
  );
}

function ImportBox({ listId, onDone }: { listId: string; onDone: () => void }) {
  const t = useT();
  const { lists } = useContainer();
  const [text, setText] = useState("");
  const [progress, setProgress] = useState<Progress | null>(null);
  const [running, setRunning] = useState(false);

  // Sends the paste in batches of at most 50 lines, one after another, and stops at the first
  // failure. A batch is safe to send again: words already in the notebook are only counted.
  async function run() {
    const batches = splitIntoBatches(text);
    if (batches.length === 0) return;
    setRunning(true);
    let report = emptyReport();
    let failedAt: number | null = null;
    for (let index = 0; index < batches.length; index += 1) {
      setProgress({ done: index, total: batches.length, report, failedAt: null });
      try {
        report = addReports(report, await lists.importBatch(listId, batches[index]));
      } catch {
        failedAt = index + 1;
        break;
      }
      if (report.listFull) break;
    }
    const done = failedAt === null ? batches.length : failedAt - 1;
    setProgress({ done, total: batches.length, report, failedAt });
    if (failedAt === null) setText("");
    setRunning(false);
    onDone();
  }

  return (
    <div className="card stack import-box">
      <label htmlFor="import-text"><T>Paste words, one per line</T></label>
      <textarea id="import-text" rows={6} value={text} disabled={running}
                placeholder={t("airport\nrely on\ngive up, to stop trying")}
                onChange={(event) => setText(event.target.value)} />
      <button type="button" className="dl-btn dl-btn--secondary" disabled={!text.trim() || running} onClick={() => void run()}>
        {running ? <T>Adding…</T> : <T>Add words</T>}
      </button>
      {progress ? <ImportSummary progress={progress} running={running} /> : null}
    </div>
  );
}

function ImportSummary({ progress, running }: { progress: Progress; running: boolean }) {
  const { report } = progress;
  const parts: string[] = [];
  if (report.matched) parts.push(`${report.matched} added`);
  if (report.ambiguous) parts.push(`${report.ambiguous} need you to choose a meaning`);
  if (report.unresolved) parts.push(`${report.unresolved} not found in the dictionary`);
  if (report.alreadyInList) parts.push(`${report.alreadyInList} already in the notebook`);
  if (report.duplicates) parts.push(`${report.duplicates} repeated`);
  if (report.tooLong) parts.push(`${report.tooLong} too long`);
  if (report.aboveLevel) parts.push(`${report.aboveLevel} above your level`);
  return (
    <div role="status" className="stack">
      {running ? <p className="small"><T v1={Math.min(progress.done + 1, progress.total)} total={progress.total}>{"Batch {v1} of {total}…"}</T></p> : null}
      {!running && progress.failedAt === null ? (
        <p className="small">{parts.length > 0 ? parts.join(" · ") : <T>Nothing new to add.</T>}</p>
      ) : null}
      {report.listFull ? <p className="error small" role="alert"><T>The notebook is full. Remove a word to add more.</T></p> : null}
      {!running && progress.failedAt !== null ? (
        <p className="error small" role="alert">
          <T failed={progress.failedAt} total={progress.total}>{"Batch {failed} of {total} could not be sent."}</T>{" "}{parts.length > 0 ? <><T parts={parts.join(" · ")}>{"{parts} so far."}</T>{" "}</> : null}
          <T>Press “Add words” again to continue; words already added are skipped.</T>
        </p>
      ) : null}
    </div>
  );
}

function WaitingRow({ listId, line, onChanged }: { listId: string; line: WaitingLine; onChanged: () => void }) {
  const t = useT();
  const { lists } = useContainer();
  const choose = useMutation({
    mutationFn: (pick: { entryId: string; senseId: string }) => lists.chooseMeaning(listId, line.id, pick.entryId, pick.senseId),
    onSuccess: onChanged,
  });
  const dismiss = useMutation({ mutationFn: () => lists.dismissLine(listId, line.id), onSuccess: onChanged });
  const busy = choose.isPending || dismiss.isPending;
  return (
    <li className="notebook-waiting__row stack">
      <div className="row between">
        <span className="expression">{line.text}</span>
        <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={busy} onClick={() => dismiss.mutate()}
                aria-label={t("Dismiss {word}", { word: line.text })}>
          <T>Dismiss</T>
        </button>
      </div>
      {line.gloss ? <p className="small muted"><T gloss={line.gloss}>{"Your note: {gloss}"}</T></p> : null}
      {line.resolution === "unresolved" ? (
        <p className="small muted"><T>Not found in the dictionary. It was not added as a word.</T></p>
      ) : (
        <>
          <p className="small muted"><T>Choose the meaning you want to learn:</T></p>
          <ul className="sense-list">
            {line.candidates.map((candidate) => (
              <li key={`${candidate.entryId}:${candidate.senseId}`} className="row between">
                <span>
                  {candidate.partOfSpeech ? <span className="muted">({candidate.partOfSpeech}) </span> : null}
                  {candidate.text}
                </span>
                <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={busy}
                        aria-label={t("Use this meaning for {word}: {meaning}", { word: line.text, meaning: candidate.text })}
                        onClick={() => choose.mutate({ entryId: candidate.entryId, senseId: candidate.senseId })}>
                  <T>Choose</T>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {choose.isError ? <p className="error small" role="alert">{chooseError(choose.error)}</p> : null}
      {dismiss.isError ? <p className="error small" role="alert"><T>That line could not be dismissed. Please try again.</T></p> : null}
    </li>
  );
}

function chooseError(error: unknown): string {
  if (listErrorCode(error) === "list_full") return tr("The notebook is full. Remove a word first.");
  return tr("That meaning could not be saved. Please try again.");
}
