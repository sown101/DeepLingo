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
import { AddWord, WordExamples } from "./MyWordsScreen";
import { WordMeter, WordRow } from "./WordRow";
import { applyWordView, DEFAULT_WORD_VIEW, WordTools, type WordView } from "./WordTools";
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
  const [view, setView] = useState<WordView>(DEFAULT_WORD_VIEW);
  const [selected, setSelected] = useState<Set<string> | null>(null); // null while not selecting
  const [moving, setMoving] = useState(false);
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
  // One word at a time; a word already handled leaves the selection, so trying again finishes the rest.
  const bulk = useMutation({
    mutationFn: async (target: string | null) => {
      for (const conceptId of selected ?? []) {
        if (target) await lists.addWord(target, conceptId);
        await lists.removeWord(listId, conceptId);
        setSelected(current => {
          const next = new Set(current);
          next.delete(conceptId);
          return next;
        });
      }
    },
    onSuccess: () => setSelected(null),
    onSettled: () => {
      refresh();
      void queryClient.invalidateQueries({ queryKey: ["word-list"] });
    },
  });
  const shelf = useQuery({ queryKey: ["word-lists", "all"], queryFn: () => lists.list(), enabled: selected !== null });

  if (detail.isLoading) return <p role="status"><T>Loading the notebook…</T></p>;
  if (detail.isError || !detail.data) {
    const missing = detail.error instanceof ApiError && detail.error.status === 404;
    return (
      <section className="stack" role="alert">
        <p className="error">{missing ? <T>This notebook was not found.</T> : <T>The notebook could not be loaded.</T>}</p>
        <Link className="btn secondary" to="/words/lists"><T>Back to notebooks</T></Link>
      </section>
    );
  }
  const list = detail.data;
  const inFilter = (rung: number, value: Filter) => value === "all" || (value === "using") === (rung >= 3);
  const using = list.words.filter(word => inFilter(word.rung, "using")).length;
  const shown = applyWordView(list.words.filter(word => inFilter(word.rung, filter)), view, list.languageCode);
  const targets = (shelf.data ?? []).filter(item => item.id !== listId && item.languageCode === list.languageCode);
  const allShownSelected =shown.length > 0 && selected !== null && shown.every(word => selected.has(word.conceptId));
  const toggleWord = (conceptId: string) => setSelected(current => {
    const next = new Set(current);
    if (!next.delete(conceptId)) next.add(conceptId);
    return next;
  });
  const toggleAllShown = () => setSelected(allShownSelected ? new Set() : new Set(shown.map(word => word.conceptId)));
  const leaveSelection = () => { setSelected(null); bulk.reset(); };
  const removeSelected = () => {
    if (selected && window.confirm(t("Remove {n} words from this notebook? They stay in My words.", { n: selected.size }))) bulk.mutate(null);
  };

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

      <Collapse open={adding}><AddWords listId={listId} languageCode={list.languageCode} onDone={refresh} /></Collapse>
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
        {list.words.length === 0 ? <div className="empty-state words-empty"><Icon name="book" /><p><T>No words in this notebook yet.</T></p></div> : <>
          {selected ? <div className="word-select-head">
            <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={toggleAllShown}>{allShownSelected ? <T>Clear selection</T> : <T>Select all</T>}</button>
            <span><T n={selected.size}>{"{n} selected"}</T></span>
            <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={bulk.isPending} onClick={leaveSelection}><T>Cancel</T></button>
          </div> : <WordTools view={view} onChange={setView} onSelect={() => { setSelected(new Set()); setMoving(false); }} />}
          <FilterTabs label={t("Filter words")} value={filter} onChange={setFilter}
            items={FILTERS.map(({ value, label }) => ({ value, label: t(label), count: list.words.filter(word => inFilter(word.rung, value)).length }))} />
        </>}
        {list.words.length > 0 && shown.length === 0 ? <div className="empty-state words-empty"><Icon name="book" /><p><T>No words here.</T></p></div> : null}
        <ul className="word-list dl-stagger">
          {shown.map((word) => (
            <WordRow key={word.conceptId} text={word.text} gloss={word.gloss} levelLabel={word.levelLabel} rung={word.rung} mask={view.mask}
                     selection={selected ? { selected: selected.has(word.conceptId), label: t("Select {word}", { word: word.text }), onToggle: () => toggleWord(word.conceptId) } : undefined}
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
        <button type="button" className="btn ghost small" disabled={removeList.isPending}
                onClick={() => {
                  if (window.confirm(tr("Delete this notebook? Its words stay in My words."))) removeList.mutate();
                }}>
          <T>Delete notebook</T>
        </button>
        {removeList.isError ? <p className="error" role="alert"><T>The notebook could not be deleted. Please try again.</T></p> : null}
      </div>
      </div>

      {selected && selected.size > 0 ? <div className="word-selection-bar" role="region" aria-label={t("Select words")}>
        {bulk.isPending ? <p role="status" className="sr-only"><T>Updating…</T></p> : null}
        {bulk.isError ? <p className="error" role="alert">{bulkError(bulk.error)}</p> : null}
        {moving ? <ul className="word-move-list" aria-label={t("Choose a notebook")}>
          {targets.length === 0 ? <li><p><T>No other notebook in this language yet.</T></p></li> : targets.map(target => <li key={target.id}>
            <button type="button" disabled={bulk.isPending} onClick={() => bulk.mutate(target.id)}>{target.name}</button>
          </li>)}
        </ul> : null}
        <div className="word-selection-bar__actions">
          <button type="button" className="dl-btn dl-btn--danger" disabled={bulk.isPending} onClick={removeSelected}><Icon name="trash" /><T>Remove from notebook</T></button>
          <button type="button" className="dl-btn dl-btn--secondary" disabled={bulk.isPending} aria-expanded={moving} onClick={() => setMoving(value => !value)}><T>Move to notebook</T></button>
        </div>
      </div> : null}
    </section>
  );
}

function bulkError(error: unknown): string {
  return listErrorCode(error) === "list_full" ? tr("That notebook is full. Remove a word from it first.") : tr("Some words could not be changed. Please try again.");
}

// One word from the dictionary, or many pasted at once.
function AddWords({ listId, languageCode, onDone }: { listId: string; languageCode: string; onDone: () => void }) {
  const t = useT();
  const { lists } = useContainer();
  const [tab, setTab] = useState<"paste" | "lookup">("paste");
  return <div className="add-words">
    <FilterTabs label={t("Add words to this notebook")} value={tab} onChange={setTab}
      items={[{ value: "paste", label: t("Paste many") }, { value: "lookup", label: t("Look up a word") }]} />
    <div hidden={tab !== "paste"}><ImportBox listId={listId} onDone={onDone} /></div>
    <div hidden={tab !== "lookup"}>
      <AddWord languageCode={languageCode} addedMessage="“{added}” was added to this notebook."
        onSaved={async (word) => { await lists.addWord(listId, word.conceptId); onDone(); }}
        describeError={(error) => listErrorCode(error) === "list_full" ? tr("The notebook is full. Remove a word first.") : null} />
    </div>
  </div>;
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
      <button type="button" className="btn secondary" disabled={!text.trim() || running} onClick={() => void run()}>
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
        <button type="button" className="btn ghost small" disabled={busy} onClick={() => dismiss.mutate()}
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
                <button type="button" className="btn secondary small" disabled={busy}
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
