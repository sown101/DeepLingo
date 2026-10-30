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
  type WordStatus,
} from "./wordsModels";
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
  const summary = wordsQuery.data?.summary ?? null;
  const declaredLevel = profileQuery.data?.declared_level !== undefined ? profileQuery.data.declared_level : summary?.declaredLevel;
  const shown = filter === "all" ? all : all.filter((word) => word.status === filter);
  const count = (value: Filter) => (value === "all" ? all.length : all.filter((word) => word.status === value).length);
  const busy = remove.isPending || restore.isPending || changeStatus.isPending;

  return (
    <section className="stack my-words">
      <div className="row between">
        <h1><T>My words</T></h1>
        <div className="row">
          <Link className="btn secondary small" to="/agent?mode=voice&entry=home"><T>Speak with your agent</T></Link>
          <Link className="btn secondary small" to="/words/lists"><T>Notebooks</T></Link>
          <Link className="btn secondary small" to="/learning-progress"><T>Learning progress</T></Link>
        </div>
      </div>
      <p className="muted">
        <T>Saved words are ready for review right away. Pause a word when you want a break. A quick check is the only way to mark a word known.</T>
      </p>

      {language && declaredLevel === null ? <p className="muted small">
        <Link to="/account"><T>Set your level in Profile</T></Link> <T>for word-level warnings and video coverage estimates.</T>
      </p> : null}

      {language ? <AddWord languageCode={language} /> : null}

      <div className="mode-tabs" role="tablist" aria-label={t("Filter words")}>
        {FILTERS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={filter === value}
            className={filter === value ? "choice active" : "choice"}
            onClick={() => setFilter(value)}
          >
            {t(label)} · {count(value)}
          </button>
        ))}
      </div>

      {wordsQuery.isLoading || profileQuery.isLoading ? <p role="status"><T>Loading your words…</T></p> : null}
      {wordsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error"><T>Your words could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={() => void wordsQuery.refetch()}><T>Retry</T></button>
        </div>
      ) : null}
      {wordsQuery.isSuccess && shown.length === 0 ? (
        <p className="muted">
          {filter === "known"
            ? <T>No known words yet. Tap a highlighted word while watching and choose “I know this”.</T>
            : filter === "all"
              ? <T>No words yet. Tap any word in a transcript and choose “Add to my words”, or add one above.</T>
              : <T>No words here.</T>}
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
      {remove.isError ? <p className="error" role="alert"><T>That word could not be removed. Please try again.</T></p> : null}
      {changeStatus.isError ? <p className="error" role="alert"><T>That word could not be updated. Please try again.</T></p> : null}
      {restore.isError ? <p className="error" role="alert"><T>That word could not be added back. Please try again.</T></p> : null}
      <OutOfQuickReview
        words={(skipsQuery.data?.words ?? []).filter((word) => !all.some((mine) => mine.conceptId === word.conceptId))}
        busy={restore.isPending}
        onRestore={(conceptId) => restore.mutate(conceptId)}
      />
    </section>
  );
}

function WordRow({ word, busy, onRemove, onStatus, skipped = false, onRestore }: {
  word: MyWord; busy: boolean; onRemove: () => void; onStatus: (status: Exclude<WordStatus, "known">) => void;
  skipped?: boolean; onRestore?: () => void;
}) {
  const t = useT();
  const known = word.status === "known";
  return (
    <li className="card word-row">
      <div className="row between">
        <div>
          <span className="expression">{word.text}</span>{" "}
          <span className={`badge status-${word.status}`}>{t(STATUS_LABEL[word.status])}</span>{" "}
          {word.levelLabel ? <span className="level-badge">{word.levelLabel}</span> : null}{" "}
          {word.aboveLevel ? <span className="badge above-level"><T>Above your level</T></span> : null}
        </div>
        <button type="button" className="btn ghost small" onClick={onRemove} disabled={busy}
                aria-label={t("Remove {word}", { word: word.text })}>
          <T>Remove</T>
        </button>
      </div>
      {word.gloss ? <p className="muted small">{word.gloss}</p> : null}
      <p className="small muted">
        {/* M1 Q1: mastery is not shown on web; the review date comes from FSRS. */}
        {word.nextReviewAt ? `Next review ${new Date(word.nextReviewAt).toLocaleDateString()}` : <T>Not reviewed yet</T>}
        {" · "}
        <span className="rung" title={t("How far you have got with this word")}>
          {t(RUNG_LABELS[word.rung] ?? RUNG_LABELS[0])}
        </span>
      </p>
      {!known ? (
        <p className="row small">
          {word.status === "suspended" ? (
            <button type="button" className="btn secondary small" disabled={busy} onClick={() => onStatus("active")}
                    aria-label={t("Resume {word}", { word: word.text })}>
              <T>Resume</T>
            </button>
          ) : null}
          {word.status !== "suspended" ? (
            <button type="button" className="btn ghost small" disabled={busy} onClick={() => onStatus("suspended")}
                    aria-label={t("Pause {word}", { word: word.text })}>
              <T>Pause</T>
            </button>
          ) : null}
        </p>
      ) : null}
      {skipped ? (
        <p className="row small">
          <span className="muted"><T>Not in Quick review</T></span>
          <button type="button" className="btn ghost small" onClick={onRestore} disabled={busy}
                  aria-label={t("Add {word} back to Quick review", { word: word.text })}>
            <T>Add back</T>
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
  const t = useT();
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
              aria-label={t("Examples for {word}", { word: word.text })}>
        {open ? <T>Hide examples</T> : <T>Examples</T>}
      </button>
      {open && examples.isLoading ? <p role="status" className="small muted"><T>Loading examples…</T></p> : null}
      {open && examples.isError ? <p role="alert" className="error small"><T>Examples could not be loaded.</T></p> : null}
      {open && examples.isSuccess ? (
        <>
          <ul className="example-list">
            {items.map((item) => <ExampleItem key={item.id} example={item} />)}
          </ul>
          {items.length > 0 ? (
            <Link className="btn secondary small" to={`/words/${encodeURIComponent(word.conceptId)}/practice`}>
              <T>Practise this word</T>
            </Link>
          ) : null}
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
          {example.sourceKind === "corpus" ? `, sentence by ${example.author ?? "Tatoeba contributors"}` : ""}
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

function AddWord({ languageCode }: { languageCode: string }) {
  const t = useT();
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
        <label htmlFor="add-word-query" className="sr-only"><T>Add a word</T></label>
        <input
          id="add-word-query"
          type="search"
          placeholder={t("Add a word, e.g. “take off”")}
          value={query}
          maxLength={80}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit" className="btn secondary" disabled={!query.trim() || search.isPending}>
          {search.isPending ? <T>Searching…</T> : <T>Search</T>}
        </button>
      </form>
      {search.isError ? <p className="error" role="alert">{searchError(search.error)}</p> : null}
      {added ? <p role="status" className="feedback correct"><T added={added}>{"“{added}” was added to your words."}</T></p> : null}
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
          <p className="small muted"><T>Choose the meaning you want to learn:</T></p>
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
      {save.isError && !pending ? <p className="error" role="alert"><T>That word could not be added. Please try again.</T></p> : null}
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
      <p className="muted small"><T>Words you looked up and removed with “Remove this word from Quick review”.</T></p>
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
