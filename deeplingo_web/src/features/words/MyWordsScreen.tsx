import { useState, type FormEvent } from "react";
import { StudyModes } from "./StudyModes";
import { WordMeter, WordRow } from "./WordRow";
import { applyWordView, DEFAULT_WORD_VIEW, WordTools, type WordMask, type WordView } from "./WordTools";
import { FilterTabs } from "../../design/Controls";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import {
  aboveLevelNotice,
  RUNG_LABELS,
  type AboveLevelNotice,
  type DictionaryEntryResult,
  type ExampleSentence,
  type MyWord,
  type WordStatus,
} from "./wordsModels";
import "./words.css";
import { Icon } from "../../design/Icon";
import { T, useT, tr } from "../../i18n/i18n";

type Filter = "all" | Exclude<WordStatus, "backlog">;

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "active", label: "Learning" },
  { value: "suspended", label: "Paused" },
  { value: "known", label: "Known" },
];

const STATUS_LABEL: Record<WordStatus, string> = {
  active: "Learning", backlog: "Learning", suspended: "Paused", known: "Known",
};

// Intentional saves are immediately available for review. Known words come only from the
// server's known check; pausing a saved word keeps it out of review.
export function MyWordsScreen() {
  const t = useT();
  const { words, onboarding, learningSession } = useContainer();
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<Filter>("all");
  const [view, setView] = useState<WordView>(DEFAULT_WORD_VIEW);
  const profileQuery = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profileQuery.data?.learning_language ?? null;
  const wordsQuery = useQuery({
    queryKey: ["my-words", language],
    queryFn: () => words.list(language ?? undefined),
    enabled: profileQuery.isSuccess,
  });
  const remove = useMutation({
    mutationFn: (conceptId: string) => words.remove(conceptId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["my-words"] }),
  });
  const changeStatus = useMutation({
    mutationFn: (change: { conceptId: string; status: Exclude<WordStatus, "known"> }) =>
      words.setStatus(change.conceptId, change.status),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["my-words"] }),
  });
  // M1 S7d: words taken out of Quick review ("Bỏ mục này") can be brought back here.
  const skipsQuery = useQuery({ queryKey: ["quick-review-skips"], queryFn: () => learningSession.listQuickReviewSkips() });
  const skipped = new Set(skipsQuery.data?.conceptIds ?? []);
  const restore = useMutation({
    mutationFn: (conceptId: string) => learningSession.restoreQuickReviewWord(conceptId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["quick-review-skips"] }),
  });

  const all = (wordsQuery.data?.words ?? []).map(word => word.status === "backlog" ? { ...word, status: "active" as const } : word);
  const shown = applyWordView(filter === "all" ? all : all.filter((word) => word.status === filter), view, language ?? undefined);
  const count = (value: Filter) => (value === "all" ? all.length : all.filter((word) => word.status === value).length);
  const busy = remove.isPending || restore.isPending || changeStatus.isPending;
  const using = all.filter(word => word.rung >= 3).length;

  return (
    <section className="stack my-words">
      <div className="notebook-side">
      <header className="notebook-hero">
        <div className="page-head page-head--back">
          <Link className="dl-icon-btn" to="/words/lists" aria-label={t("Back to notebooks")} title={t("Back to notebooks")}><Icon name="back" /></Link>
          <h1><T>All words</T></h1>
        </div>
        <WordMeter using={using} total={all.length} label={t("{using} of {total} words you can use", { using, total: all.length })} />
      </header>

      <StudyModes />

      {language ? <AddWord languageCode={language} /> : null}
      </div>

      <div className="notebook-main">
      <WordTools view={view} onChange={setView} />
      <FilterTabs label={t("Filter words")} value={filter} onChange={setFilter}
        items={FILTERS.map(({ value, label }) => ({ value, label: t(label), count: count(value) }))} />

      {wordsQuery.isLoading || profileQuery.isLoading ? <p role="status"><T>Loading your words…</T></p> : null}
      {wordsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error"><T>Your words could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={() => void wordsQuery.refetch()}><T>Retry</T></button>
        </div>
      ) : null}
      {wordsQuery.isSuccess && shown.length === 0 ? (
        <div className="empty-state words-empty"><Icon name="book" /><p><T>No words here.</T></p></div>
      ) : null}

      <ul className="word-list dl-stagger">
        {shown.map((word) => (
          <MyWordRow key={word.conceptId} word={word} busy={busy} mask={view.mask}
                   onRemove={() => remove.mutate(word.conceptId)}
                   onStatus={(status) => changeStatus.mutate({ conceptId: word.conceptId, status })}
                   skipped={skipped.has(word.conceptId)} onRestore={() => restore.mutate(word.conceptId)} />
        ))}
      </ul>
      {remove.isError ? <p className="error" role="alert"><T>That word could not be removed. Please try again.</T></p> : null}
      {changeStatus.isError ? <p className="error" role="alert"><T>That word could not be updated. Please try again.</T></p> : null}
      {restore.isError ? <p className="error" role="alert"><T>That word could not be added back. Please try again.</T></p> : null}
      <OutOfQuickReview
        words={(skipsQuery.data?.words ?? []).filter((word) => !all.some((mine) => mine.conceptId === word.conceptId))}
        busy={restore.isPending}
        onRestore={(conceptId) => restore.mutate(conceptId)}
      />
      </div>
    </section>
  );
}

function MyWordRow({ word, busy, mask, onRemove, onStatus, skipped = false, onRestore }: {
  word: MyWord; busy: boolean; mask: WordMask; onRemove: () => void; onStatus: (status: Exclude<WordStatus, "known">) => void;
  skipped?: boolean; onRestore?: () => void;
}) {
  const t = useT();
  const known = word.status === "known";
  const status = <span className={`badge status-${word.status}`}>{t(STATUS_LABEL[word.status])}</span>;
  return (
    <WordRow text={word.text} gloss={word.gloss} levelLabel={word.levelLabel} rung={word.rung} mask={mask}
             badge={word.status === "active" ? undefined : status}
             toggleLabel={word.saved ? t("Examples for {word}", { word: word.text }) : undefined}>
      {(open) => <>
        {word.saved ? <WordExamples word={word} open={open} /> : null}
        <div className="word-row__foot">
          <div className="word-row__facts">
            {word.status === "active" ? status : null}
            <span className="rung" title={t("How far you have got with this word")}>
              {t(RUNG_LABELS[word.rung] ?? RUNG_LABELS[0])}
            </span>
            {/* M1 Q1: mastery is not shown on web; the review date comes from FSRS. */}
            {word.nextReviewAt ? <span><T date={new Date(word.nextReviewAt).toLocaleDateString()}>{"Next review {date}"}</T></span> : null}
            {word.aboveLevel ? <span className="badge above-level"><T>Above your level</T></span> : null}
            {skipped ? <span><T>Not in Quick review</T></span> : null}
          </div>
          <div className="word-row__actions">
            {skipped ? (
              <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={onRestore} disabled={busy}
                      aria-label={t("Add {word} back to Quick review", { word: word.text })}>
                <T>Add back</T>
              </button>
            ) : null}
            {!known ? (
              <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={busy}
                      onClick={() => onStatus(word.status === "suspended" ? "active" : "suspended")}
                      aria-label={t(word.status === "suspended" ? "Resume {word}" : "Pause {word}", { word: word.text })}>
                <Icon name={word.status === "suspended" ? "play" : "pause"} />
                <T>{word.status === "suspended" ? "Resume" : "Pause"}</T>
              </button>
            ) : null}
            <button type="button" className="dl-btn dl-btn--danger dl-btn--sm" onClick={onRemove} disabled={busy}
                    aria-label={t("Remove {word}", { word: word.text })}>
              <Icon name="trash" />
              <T>Remove</T>
            </button>
          </div>
        </div>
      </>}
    </WordRow>
  );
}

// The dictionary's example when it has one, otherwise a sentence the server
// has AI write and check. The learner sends no content; AI sentences are always labelled.
export function WordExamples({ word, open }: { word: { conceptId: string; text: string }; open: boolean }) {
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const key = ["word-examples", word.conceptId];
  const examples = useQuery({ queryKey: key, queryFn: () => words.examples(word.conceptId), enabled: open });
  const write = useMutation({
    mutationFn: () => words.writeExample(word.conceptId),
    onSuccess: (found) => queryClient.setQueryData(key, found),
  });
  const items = examples.data ?? [];
  return (
    <div className="word-examples">
      {open && examples.isLoading ? <p role="status" className="small muted"><T>Loading examples…</T></p> : null}
      {open && examples.isError ? <p role="alert" className="error small"><T>Examples could not be loaded.</T></p> : null}
      {open && examples.isSuccess ? (
        <>
          <ul className="example-list">
            {items.map((item) => <ExampleItem key={item.id} example={item} />)}
          </ul>
          {items.length === 0 ? (
            <div>
              <p className="small muted"><T>This word has no example yet.</T></p>
              <button type="button" className="btn secondary small" disabled={write.isPending}
                      onClick={() => write.mutate()}>
                {write.isPending ? <T>Looking…</T> : <T>Find an example</T>}
              </button>
              {write.isError ? <p role="alert" className="error small">{writeError(write.error)}</p> : null}
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function ExampleItem({ example }: { example: ExampleSentence }) {
  const t = useT();
  const { text, startCodepoint: start, endCodepoint: end } = example;
  const chars = Array.from(text);
  const marked = start !== null && end !== null && end <= chars.length;
  return (
    <li className="example-item">
      <p>
        {marked ? (
          <>
            {chars.slice(0, start).join("")}
            <mark>{chars.slice(start, end).join("")}</mark>
            {chars.slice(end).join("")}
          </>
        ) : text}
      </p>
      {example.translation ? <p className="small muted">{example.translation}</p> : null}
      {example.aiGenerated ? (
        <small className="muted"><T>Example written by AI</T></small>
      ) : example.sourceName ? (
        <small className="dictionary-credit muted">
          <T>Source:</T> {example.sourceUrl ? <a href={example.sourceUrl} target="_blank" rel="noopener noreferrer">{example.sourceName}</a> : example.sourceName}
          {example.licenseName ? (
            <>, {example.licenseUrl ? <a href={example.licenseUrl} target="_blank" rel="noopener noreferrer">{example.licenseName}</a> : example.licenseName}</>
          ) : null}
          {example.sourceKind === "corpus" ? <>, <T author={example.author ?? t("Tatoeba contributors")}>{"sentence by {author}"}</T></> : null}
        </small>
      ) : null}
    </li>
  );
}

function writeError(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return tr("Too many requests. Please wait a moment.");
  if (error instanceof ApiError && error.status === 422) return tr("This word has no dictionary meaning to write an example for.");
  return tr("An example could not be found right now. Please try again later.");
}

interface Pick {
  entryId: string;
  senseId: string;
  headword: string;
  acknowledged?: boolean;
}

export function AddWord({ languageCode, onSaved, addedMessage = "“{added}” was added to your words.", describeError }: {
  languageCode: string;
  onSaved?: (word: MyWord) => Promise<void>;
  addedMessage?: string;
  describeError?: (error: unknown) => string | null;
}) {
  const t = useT();
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<DictionaryEntryResult[] | null>(null);
  const [added, setAdded] = useState<MyWord | null>(null);
  // A word above the learner's declared level is added only after one confirmation.
  const [pending, setPending] = useState<{ pick: Pick; notice: AboveLevelNotice } | null>(null);
  const search = useMutation({
    mutationFn: (text: string) => words.search(languageCode, text),
    onSuccess: (found) => setResults(found),
  });
  const save = useMutation({
    mutationFn: async (pick: Pick) => {
      const word = await words.save({
        source: "dictionary", language_code: languageCode, entry_id: pick.entryId, sense_id: pick.senseId,
        ...(pick.acknowledged ? { acknowledge_above_level: true } : {}),
      });
      await onSaved?.(word);
      return word;
    },
    onSuccess: (word) => {
      setAdded(word);
      setPending(null);
      void queryClient.invalidateQueries({ queryKey: ["my-words"] });
    },
    onError: (error, pick) => {
      const notice = aboveLevelNotice(error);
      if (notice) setPending({ pick, notice });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    setAdded(null);
    setPending(null);
    search.mutate(text);
  }

  return (
    <div className="card stack add-word">
      <form className="row" onSubmit={submit} role="search">
        <label htmlFor="add-word-query" className="sr-only"><T>Add a word</T></label>
        <input
          id="add-word-query"
          type="search"
          placeholder={t("Add a word, e.g. “take off”")}
          value={query}
          maxLength={80}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit" className="dl-icon-btn dl-icon-btn--primary" aria-label={t("Search")} title={t("Search")} disabled={!query.trim() || search.isPending}>
          <Icon name="search" />
        </button>
      </form>
      {search.isError ? <p className="error" role="alert">{searchError(search.error)}</p> : null}
      {added ? <p role="status" className="feedback correct"><T added={added.text}>{addedMessage}</T></p> : null}
      {pending ? (
        <div role="alert" className="above-level-confirm stack">
          <p>
            {pending.notice.level
              ? <T word={pending.pick.headword} level={pending.notice.level}>{"“{word}” is {level} level"}</T>
              : <T word={pending.pick.headword}>{"“{word}” is above level"}</T>}
            {pending.notice.declaredLevel ? <T declared={pending.notice.declaredLevel}>{", higher than the {declared} you set"}</T> : ""}<T>. It may be hard for now. Add it anyway?</T>
          </p>
          <p className="row">
            <button type="button" className="btn secondary small" disabled={save.isPending}
                    onClick={() => save.mutate({ ...pending.pick, acknowledged: true })}>
              <T>Add anyway</T>
            </button>
            <button type="button" className="btn ghost small" onClick={() => setPending(null)}><T>Cancel</T></button>
          </p>
        </div>
      ) : null}
      {results !== null && results.length === 0 ? (
        <p className="muted"><T>This word is not in the dictionary yet.</T></p>
      ) : null}
      {results?.map((entry) => (
        <div key={entry.entryId} className="dictionary-result">
          <p>
            <span className="expression">{entry.headword}</span>
            {entry.level ? <span className="level-badge"> {entry.level}</span> : null}
          </p>
          <ul className="sense-list">
            {entry.senses.map((sense) => (
              <li key={sense.senseId} className="row between">
                <span>
                  {sense.partOfSpeech ? <span className="muted">({sense.partOfSpeech}) </span> : null}
                  {sense.reading ? <span className="muted">[{sense.reading}] </span> : null}
                  {sense.meaning ? <strong>{sense.meaning} </strong> : null}
                  {sense.meaning ? <span className="muted">({sense.text})</span> : sense.text}
                  {sense.example ? <em className="muted small"> — {sense.example}</em> : null}
                </span>
                <button
                  type="button"
                  className="btn ghost small"
                  disabled={save.isPending}
                  onClick={() => save.mutate({ entryId: entry.entryId, senseId: sense.senseId, headword: entry.headword })}
                >
                  <T>Add</T>
                </button>
              </li>
            ))}
          </ul>
          {entry.sourceName ? (
            <small className="dictionary-credit muted">
              <T>Source:</T> {entry.sourceUrl ? <a href={entry.sourceUrl} target="_blank" rel="noopener noreferrer">{entry.sourceName}</a> : entry.sourceName}
              {entry.sourceLicense ? `, ${entry.sourceLicense}` : ""}
            </small>
          ) : null}
        </div>
      ))}
      {save.isError && !pending ? <p className="error" role="alert">{describeError?.(save.error) ?? <T>That word could not be added. Please try again.</T>}</p> : null}
    </div>
  );
}

function searchError(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return tr("Too many lookups. Please wait a moment.");
  return tr("The dictionary could not be searched. Please try again.");
}

// M1 S7d: words removed from Quick review that are not in this list (looked up, never saved).
function OutOfQuickReview({ words, busy, onRestore }: {
  words: { conceptId: string; text: string }[]; busy: boolean; onRestore: (conceptId: string) => void;
}) {
  const t = useT();
  if (words.length === 0) return null;
  return (
    <section className="stack" aria-labelledby="out-of-quick-review">
      <h2 id="out-of-quick-review"><T>Out of Quick review</T></h2>
      <ul className="word-list">
        {words.map((word) => (
          <li key={word.conceptId} className="card word-row row between">
            <span className="expression">{word.text}</span>
            <button type="button" className="btn ghost small" onClick={() => onRestore(word.conceptId)} disabled={busy}
                    aria-label={t("Add {word} back to Quick review", { word: word.text })}>
              <T>Add back</T>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
