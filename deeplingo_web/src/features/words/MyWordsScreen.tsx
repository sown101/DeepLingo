import { useState, type FormEvent } from "react";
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
  type TargetSummary,
  type WordStatus,
} from "./wordsModels";

type Filter = "all" | WordStatus;

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "active", label: "Learning" },
  { value: "backlog", label: "Waiting" },
  { value: "suspended", label: "Paused" },
  { value: "known", label: "Known" },
];

const STATUS_LABEL: Record<WordStatus, string> = {
  active: "Learning", backlog: "Waiting", suspended: "Paused", known: "Known",
};

// Levels a learner can say they are at. Chinese is compared only with HSK, never converted to CEFR.
const LEVELS: Record<string, string[]> = {
  en: ["A1", "A2", "A2+", "B1", "B1+", "B2", "B2+"],
  zh: ["HSK1", "HSK2", "HSK3", "HSK4", "HSK5", "HSK6"],
};

// L1a My words: every word the learner saved, looked up or added by hand is a target. New words
// wait in the backlog; the server starts at most the daily limit of them each day (highest
// priority first), and only started words get review cards. Known words come only from the
// server's known check; removing one offers it in practice again.
export function MyWordsScreen() {
  const { words, onboarding, learningSession } = useContainer();
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<Filter>("all");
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

  const all = wordsQuery.data?.words ?? [];
  const summary = wordsQuery.data?.summary ?? null;
  const shown = filter === "all" ? all : all.filter((word) => word.status === filter);
  const count = (value: Filter) => (value === "all" ? all.length : all.filter((word) => word.status === value).length);
  const busy = remove.isPending || restore.isPending || changeStatus.isPending;

  return (
    <section className="stack my-words">
      <div className="row between">
        <h1>My words</h1>
        <div className="row">
          <Link className="btn secondary small" to="/companion/speak?entry=home">Speak with these words</Link>
          <Link className="btn secondary small" to="/words/lists">My lists</Link>
          <Link className="btn secondary small" to="/learning-progress">Learning progress</Link>
        </div>
      </div>
      <p className="muted">
        New words wait here and start a few at a time, so review stays manageable. Words you proved you know in a
        quick check are left out of new practice and only come back in spaced reviews.
      </p>

      {language && summary ? (
        <TodayPanel
          summary={summary}
          language={language}
          support={profileQuery.data?.support_language ?? "vi"}
          dailyLimit={profileQuery.data?.daily_new_limit ?? summary.dailyNewLimit}
          declaredLevel={profileQuery.data?.declared_level ?? summary.declaredLevel}
        />
      ) : null}

      {language ? <AddWord languageCode={language} /> : null}

      <div className="mode-tabs" role="tablist" aria-label="Filter words">
        {FILTERS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={filter === value}
            className={filter === value ? "choice active" : "choice"}
            onClick={() => setFilter(value)}
          >
            {label} · {count(value)}
          </button>
        ))}
      </div>

      {wordsQuery.isLoading || profileQuery.isLoading ? <p role="status">Loading your words…</p> : null}
      {wordsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error">Your words could not be loaded.</p>
          <button type="button" className="btn secondary" onClick={() => void wordsQuery.refetch()}>Retry</button>
        </div>
      ) : null}
      {wordsQuery.isSuccess && shown.length === 0 ? (
        <p className="muted">
          {filter === "known"
            ? "No known words yet. Tap a highlighted word while watching and choose “I know this”."
            : filter === "all"
              ? "No words yet. Tap any word in a transcript and choose “Add to my words”, or add one above."
              : "No words here."}
        </p>
      ) : null}

      <ul className="word-list">
        {shown.map((word) => (
          <WordRow key={word.conceptId} word={word} busy={busy}
                   onRemove={() => remove.mutate(word.conceptId)}
                   onStatus={(status) => changeStatus.mutate({ conceptId: word.conceptId, status })}
                   skipped={skipped.has(word.conceptId)} onRestore={() => restore.mutate(word.conceptId)} />
        ))}
      </ul>
      {remove.isError ? <p className="error" role="alert">That word could not be removed. Please try again.</p> : null}
      {changeStatus.isError ? <p className="error" role="alert">That word could not be updated. Please try again.</p> : null}
      {restore.isError ? <p className="error" role="alert">That word could not be added back. Please try again.</p> : null}
      <OutOfQuickReview
        words={(skipsQuery.data?.words ?? []).filter((word) => !all.some((mine) => mine.conceptId === word.conceptId))}
        busy={restore.isPending}
        onRestore={(conceptId) => restore.mutate(conceptId)}
      />
    </section>
  );
}

// Today's gate and the learner's own settings: the level they say they are at (only used to warn
// about words above it) and how many new words start each day.
function TodayPanel({ summary, language, support, dailyLimit, declaredLevel }: {
  summary: TargetSummary; language: string; support: string; dailyLimit: number; declaredLevel: string | null;
}) {
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const [limit, setLimit] = useState(String(dailyLimit));
  const [level, setLevel] = useState(declaredLevel ?? "");
  const levels = LEVELS[language] ?? [];
  const parsed = Number(limit);
  const valid = Number.isInteger(parsed) && parsed >= 1 && parsed <= 50;
  const save = useMutation({
    mutationFn: () => words.saveSettings({
      learningLanguage: language, supportLanguage: support,
      declaredLevel: levels.length > 0 ? level : null, dailyNewLimit: parsed,
    }),
    onSuccess: (profile) => {
      queryClient.setQueryData(["language-profile"], profile);
      void queryClient.invalidateQueries({ queryKey: ["my-words"] });
    },
  });
  return (
    <div className="card stack today-panel">
      <p>
        <strong>Today:</strong> {summary.activatedToday} of {summary.dailyNewLimit} new words started ·{" "}
        {summary.backlog} waiting · {summary.active} learning
      </p>
      <form className="row" onSubmit={(event) => { event.preventDefault(); if (valid) save.mutate(); }}>
        <label htmlFor="daily-new-limit">New words per day</label>
        <input id="daily-new-limit" type="number" min={1} max={50} value={limit}
               onChange={(event) => setLimit(event.target.value)} aria-invalid={!valid} />
        {levels.length > 0 ? (
          <>
            <label htmlFor="declared-level">My level</label>
            <select id="declared-level" value={level} onChange={(event) => setLevel(event.target.value)}>
              <option value="">Not set</option>
              {levels.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </>
        ) : null}
        <button type="submit" className="btn secondary small" disabled={!valid || save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </button>
      </form>
      {!valid ? <p className="error small" role="alert">Choose a whole number from 1 to 50.</p> : null}
      {save.isError ? <p className="error small" role="alert">Your settings could not be saved. Please try again.</p> : null}
      {save.isSuccess ? <p role="status" className="small muted">Saved.</p> : null}
    </div>
  );
}

function WordRow({ word, busy, onRemove, onStatus, skipped = false, onRestore }: {
  word: MyWord; busy: boolean; onRemove: () => void; onStatus: (status: Exclude<WordStatus, "known">) => void;
  skipped?: boolean; onRestore?: () => void;
}) {
  const known = word.status === "known";
  return (
    <li className="card word-row">
      <div className="row between">
        <div>
          <span className="expression">{word.text}</span>{" "}
          <span className={`badge status-${word.status}`}>{STATUS_LABEL[word.status]}</span>{" "}
          {word.levelLabel ? <span className="level-badge">{word.levelLabel}</span> : null}{" "}
          {word.aboveLevel ? <span className="badge above-level">Above your level</span> : null}
        </div>
        <button type="button" className="btn ghost small" onClick={onRemove} disabled={busy}
                aria-label={`Remove ${word.text}`}>
          Remove
        </button>
      </div>
      {word.gloss ? <p className="muted small">{word.gloss}</p> : null}
      <p className="small muted">
        {/* M1 Q1: mastery is not shown on web; the review date comes from FSRS. */}
        {word.nextReviewAt ? `Next review ${new Date(word.nextReviewAt).toLocaleDateString()}` : "Not reviewed yet"}
        {" · "}
        <span className="rung" title="How far you have got with this word">
          {RUNG_LABELS[word.rung] ?? RUNG_LABELS[0]}
        </span>
      </p>
      {!known ? (
        <p className="row small">
          {word.status !== "active" ? (
            <button type="button" className="btn secondary small" disabled={busy} onClick={() => onStatus("active")}
                    aria-label={`Learn ${word.text} now`}>
              Learn now
            </button>
          ) : null}
          {word.status !== "suspended" ? (
            <button type="button" className="btn ghost small" disabled={busy} onClick={() => onStatus("suspended")}
                    aria-label={`Pause ${word.text}`}>
              Pause
            </button>
          ) : null}
        </p>
      ) : null}
      {skipped ? (
        <p className="row small">
          <span className="muted">Not in Quick review</span>
          <button type="button" className="btn ghost small" onClick={onRestore} disabled={busy}
                  aria-label={`Add ${word.text} back to Quick review`}>
            Add back
          </button>
        </p>
      ) : null}
      {word.saved ? <WordExamples word={word} /> : null}
    </li>
  );
}

// The dictionary's example when it has one, otherwise a sentence the server
// has AI write and check. The learner sends no content; AI sentences are always labelled.
function WordExamples({ word }: { word: MyWord }) {
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const key = ["word-examples", word.conceptId];
  const examples = useQuery({ queryKey: key, queryFn: () => words.examples(word.conceptId), enabled: open });
  const write = useMutation({
    mutationFn: () => words.writeExample(word.conceptId),
    onSuccess: (found) => queryClient.setQueryData(key, found),
  });
  const items = examples.data ?? [];
  return (
    <div className="word-examples">
      <button type="button" className="btn ghost small" aria-expanded={open} onClick={() => setOpen(!open)}
              aria-label={`Examples for ${word.text}`}>
        {open ? "Hide examples" : "Examples"}
      </button>
      {open && examples.isLoading ? <p role="status" className="small muted">Loading examples…</p> : null}
      {open && examples.isError ? <p role="alert" className="error small">Examples could not be loaded.</p> : null}
      {open && examples.isSuccess ? (
        <>
          <ul className="example-list">
            {items.map((item) => <ExampleItem key={item.id} example={item} />)}
          </ul>
          {items.length > 0 ? (
            <Link className="btn secondary small" to={`/words/${encodeURIComponent(word.conceptId)}/practice`}>
              Practise this word
            </Link>
          ) : null}
          {items.length === 0 ? (
            <div>
              <p className="small muted">This word has no example yet.</p>
              <button type="button" className="btn secondary small" disabled={write.isPending}
                      onClick={() => write.mutate()}>
                {write.isPending ? "Looking…" : "Find an example"}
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
        <small className="muted">Example written by AI</small>
      ) : example.sourceName ? (
        <small className="dictionary-credit muted">
          Source: {example.sourceUrl ? <a href={example.sourceUrl} target="_blank" rel="noopener noreferrer">{example.sourceName}</a> : example.sourceName}
          {example.licenseName ? (
            <>, {example.licenseUrl ? <a href={example.licenseUrl} target="_blank" rel="noopener noreferrer">{example.licenseName}</a> : example.licenseName}</>
          ) : null}
          {example.sourceKind === "corpus" ? `, sentence by ${example.author ?? "Tatoeba contributors"}` : ""}
        </small>
      ) : null}
    </li>
  );
}

function writeError(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return "Too many requests. Please wait a moment.";
  if (error instanceof ApiError && error.status === 422) return "This word has no dictionary meaning to write an example for.";
  return "An example could not be found right now. Please try again later.";
}

interface Pick {
  entryId: string;
  senseId: string;
  headword: string;
  acknowledged?: boolean;
}

function AddWord({ languageCode }: { languageCode: string }) {
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<DictionaryEntryResult[] | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  // A word above the learner's declared level is added only after one confirmation.
  const [pending, setPending] = useState<{ pick: Pick; notice: AboveLevelNotice } | null>(null);
  const search = useMutation({
    mutationFn: (text: string) => words.search(languageCode, text),
    onSuccess: (found) => setResults(found),
  });
  const save = useMutation({
    mutationFn: (pick: Pick) =>
      words.save({
        source: "dictionary", language_code: languageCode, entry_id: pick.entryId, sense_id: pick.senseId,
        ...(pick.acknowledged ? { acknowledge_above_level: true } : {}),
      }),
    onSuccess: (word) => {
      setAdded(word.text);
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
        <label htmlFor="add-word-query" className="sr-only">Add a word</label>
        <input
          id="add-word-query"
          type="search"
          placeholder="Add a word, e.g. “take off”"
          value={query}
          maxLength={80}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit" className="btn secondary" disabled={!query.trim() || search.isPending}>
          {search.isPending ? "Searching…" : "Search"}
        </button>
      </form>
      {search.isError ? <p className="error" role="alert">{searchError(search.error)}</p> : null}
      {added ? <p role="status" className="feedback correct">“{added}” was added to your words.</p> : null}
      {pending ? (
        <div role="alert" className="above-level-confirm stack">
          <p>
            “{pending.pick.headword}” is {pending.notice.level ?? "above"} level
            {pending.notice.declaredLevel ? `, higher than the ${pending.notice.declaredLevel} you set` : ""}.
            It may be hard for now. Add it anyway?
          </p>
          <p className="row">
            <button type="button" className="btn secondary small" disabled={save.isPending}
                    onClick={() => save.mutate({ ...pending.pick, acknowledged: true })}>
              Add anyway
            </button>
            <button type="button" className="btn ghost small" onClick={() => setPending(null)}>Cancel</button>
          </p>
        </div>
      ) : null}
      {results !== null && results.length === 0 ? (
        <p className="muted">This word is not in the dictionary yet.</p>
      ) : null}
      {results?.map((entry) => (
        <div key={entry.entryId} className="dictionary-result">
          <p>
            <span className="expression">{entry.headword}</span>
            {entry.level ? <span className="level-badge"> {entry.level}</span> : null}
          </p>
          <p className="small muted">Choose the meaning you want to learn:</p>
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
                  Add
                </button>
              </li>
            ))}
          </ul>
          {entry.sourceName ? (
            <small className="dictionary-credit muted">
              Source: {entry.sourceUrl ? <a href={entry.sourceUrl} target="_blank" rel="noopener noreferrer">{entry.sourceName}</a> : entry.sourceName}
              {entry.sourceLicense ? `, ${entry.sourceLicense}` : ""}
            </small>
          ) : null}
        </div>
      ))}
      {save.isError && !pending ? <p className="error" role="alert">That word could not be added. Please try again.</p> : null}
    </div>
  );
}

function searchError(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return "Too many lookups. Please wait a moment.";
  return "The dictionary could not be searched. Please try again.";
}

// M1 S7d: words removed from Quick review that are not in this list (looked up, never saved).
function OutOfQuickReview({ words, busy, onRestore }: {
  words: { conceptId: string; text: string }[]; busy: boolean; onRestore: (conceptId: string) => void;
}) {
  if (words.length === 0) return null;
  return (
    <section className="stack" aria-labelledby="out-of-quick-review">
      <h2 id="out-of-quick-review">Out of Quick review</h2>
      <p className="muted small">Words you looked up and removed with “Bỏ mục này”.</p>
      <ul className="word-list">
        {words.map((word) => (
          <li key={word.conceptId} className="card word-row row between">
            <span className="expression">{word.text}</span>
            <button type="button" className="btn ghost small" onClick={() => onRestore(word.conceptId)} disabled={busy}
                    aria-label={`Add ${word.text} back to Quick review`}>
              Add back
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
