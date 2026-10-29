import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { MyWord } from "../words/wordsModels";

// Browsing reads existing words and examples only. No session, answer or learner-state write.
export function FamiliarizationCards({ language, groupId }: { language?: string; groupId?: string }) {
  const { words, lists, learningSession } = useContainer();
  const [index, setIndex] = useState(0);
  const [meaningFirst, setMeaningFirst] = useState(false);
  const wordQuery = useQuery({ queryKey: ["familiarization-words", language],
    queryFn: () => words.list(language, undefined, true), enabled: !!language });
  const notebook = useQuery({ queryKey: ["word-list", groupId], queryFn: () => lists.detail(groupId!),
    enabled: !!language && !!groupId });
  const skips = useQuery({ queryKey: ["quick-review-skips"], queryFn: () => learningSession.listQuickReviewSkips(),
    enabled: !!language });

  if (notebook.isError || (groupId && notebook.data && notebook.data.languageCode !== language)) {
    return <div role="alert" className="card stack"><p>Notebook could not be loaded for this language.</p>
      <button className="btn secondary" onClick={() => void notebook.refetch()}>Retry notebook</button></div>;
  }
  if (wordQuery.isError || skips.isError) {
    return <div role="alert" className="card stack"><p>Your review words could not be loaded.</p>
      <button className="btn secondary" onClick={() => { void wordQuery.refetch(); void skips.refetch(); }}>Retry</button></div>;
  }
  if (!language || wordQuery.isPending || skips.isPending || (groupId && notebook.isPending)) {
    return <p role="status">Loading your cards…</p>;
  }
  const members = groupId ? new Set(notebook.data?.words.map(word => word.conceptId)) : null;
  const skipped = new Set(skips.data.conceptIds);
  const cards = orderedCards(wordQuery.data.words, language, members, skipped, Date.now());
  if (cards.length === 0) return <div className="card"><p>No due or new words to browse. Save words to see them here.</p></div>;
  const position = index % cards.length;
  const word = cards[position];

  return <div className="stack familiarization-cards">
    <p className="muted">Flip to explore. This does not change your review schedule or word stages.</p>
    <div className="row between">
      <span className="small">Card {position + 1} of {cards.length}</span>
      <button type="button" className="btn ghost small" onClick={() => setMeaningFirst(!meaningFirst)}>
        {meaningFirst ? "Word first" : "Meaning first"}
      </button>
    </div>
    <progress className="review-progress" aria-label="Cards viewed" max={cards.length} value={position + 1} />
    <Flashcard key={`${word.conceptId}:${meaningFirst}:${index}`} word={word} meaningFirst={meaningFirst} />
    <div className="row between familiarization-navigation">
      <button type="button" className="btn secondary" disabled={index === 0} onClick={() => setIndex(index - 1)}>
        Previous card
      </button>
      <button type="button" className="btn primary" onClick={() => setIndex(index + 1)}>Next card</button>
    </div>
  </div>;
}

function orderedCards(words: MyWord[], language: string, members: Set<string> | null, skipped: Set<string>, now: number) {
  return words.filter(word => word.languageCode === language && word.saved && word.explicit
    && word.list === "saved" && word.status !== "suspended" && word.status !== "known"
    && !skipped.has(word.conceptId) && (members === null || members.has(word.conceptId))
    && (word.nextReviewAt === null || Date.parse(word.nextReviewAt) <= now))
    .sort((a, b) => {
      if (a.nextReviewAt !== null && b.nextReviewAt !== null) return Date.parse(a.nextReviewAt) - Date.parse(b.nextReviewAt);
      if (a.nextReviewAt !== null) return -1;
      if (b.nextReviewAt !== null) return 1;
      return Date.parse(b.addedAt ?? "1970-01-01") - Date.parse(a.addedAt ?? "1970-01-01");
    });
}

function Flashcard({ word, meaningFirst }: { word: MyWord; meaningFirst: boolean }) {
  const { words } = useContainer();
  const [flipped, setFlipped] = useState(false);
  const examples = useQuery({ queryKey: ["familiarization-examples", word.conceptId],
    queryFn: () => words.examples(word.conceptId, true) });
  const showWord = flipped === meaningFirst;
  const example = examples.data?.[0];
  return <div className="stack">
    <button type="button" className="review-flashcard" aria-label="Flip card" aria-pressed={flipped}
      onClick={() => setFlipped(!flipped)}>
      <span className="review-card-label">{showWord ? "Word" : "Meaning"}</span>
      {showWord ? <span className="review-card-word">{word.text}</span> : <>
        <span className="review-card-meaning">{word.gloss || "Meaning not available."}</span>
        <span className="review-card-example">{example?.text ?? (examples.isPending ? "Loading example…" :
          examples.isError ? "Example could not be loaded." : "No saved example available.")}</span>
        {example?.translation ? <span className="small muted">{example.translation}</span> : null}
      </>}
      <span className="review-card-hint">Click or press Space to flip</span>
    </button>
    {!showWord && examples.isError ? <div role="alert" className="row">
      <span>Example could not be loaded.</span>
      <button className="btn ghost small" onClick={() => void examples.refetch()}>Retry example</button>
    </div> : null}
    {!showWord && example ? <p className="small muted dictionary-credit">
      {example.aiGenerated ? "Example written by AI" : <>Source: {example.sourceUrl ?
        <a href={example.sourceUrl} target="_blank" rel="noopener noreferrer">{example.sourceName ?? example.sourceKind}</a>
        : example.sourceName ?? example.sourceKind}
        {example.licenseName ? <>, {example.licenseUrl ?
          <a href={example.licenseUrl} target="_blank" rel="noopener noreferrer">{example.licenseName}</a> : example.licenseName}</> : null}
        {example.author ? `, sentence by ${example.author}` : ""}</>}
    </p> : null}
  </div>;
}
