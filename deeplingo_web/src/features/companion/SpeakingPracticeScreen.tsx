import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { MyWord } from "../words/wordsModels";
import { entryFrom, RealtimeScreen } from "./RealtimeScreen";

const MAX_WORDS = 12;

// Selection is session-only. A backlog word can be spoken without activating its L1 review cards.
export function SpeakingPracticeScreen() {
  const [params] = useSearchParams();
  return <SpeakingPractice key={params.toString()} />;
}

function SpeakingPractice() {
  const [params] = useSearchParams();
  const selectedEntry = entryFrom(params);
  const fromVideo = params.get("scope") === "video" && selectedEntry?.entry === "video";
  const { words, onboarding } = useContainer();
  const [selected, setSelected] = useState<string[]>([]);
  const [consent, setConsent] = useState(false);
  const [confirmed, setConfirmed] = useState<MyWord[] | null>(null);
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile(), retry: false });
  const language = profile.data?.learning_language;
  const targets = useQuery({
    queryKey: fromVideo ? ["my-words", language, "video", selectedEntry?.item] : ["my-words", language],
    queryFn: () => fromVideo ? words.list(language ?? undefined, selectedEntry?.item ?? undefined) : words.list(language ?? undefined),
    enabled: Boolean(language), retry: false });
  const eligible = (targets.data?.words ?? []).filter((word) => word.saved && word.languageCode === language
    && (word.status === "active" || word.status === "backlog"));

  function confirm(event: FormEvent) {
    event.preventDefault();
    const chosen = eligible.filter((word) => selected.includes(word.conceptId));
    if (consent && chosen.length > 0 && chosen.length <= MAX_WORDS) setConfirmed(chosen);
  }

  if (!selectedEntry) return <p className="error" role="alert">This conversation link is not valid.</p>;
  if (confirmed) return (
    <section className="stack">
      <div className="row between">
        <p className="muted">Your words: {confirmed.map((word) => word.text).join(", ")}</p>
        <button type="button" className="btn ghost small" onClick={() => { setConfirmed(null); setConsent(false); }}>
          Choose other words
        </button>
      </div>
      <RealtimeScreen targetConceptIds={confirmed.map((word) => word.conceptId)} />
    </section>
  );
  return (
    <section className="stack">
      {fromVideo ? <Link to={`/library/videos/${selectedEntry.item}/learn`}>Back to video learning</Link> : null}
      <h1>Choose words to speak with</h1>
      <p>Discuss {selectedEntry.entry === "video" ? "this video" : "a topic"} with your companion using words you choose.</p>
      <p className="muted small">Choose up to {MAX_WORDS} words. Waiting words stay waiting in My words; this conversation does not mark them known.</p>
      {profile.isError || targets.isError ? (
        <div role="alert">
          <p className="error">Your words could not be loaded.</p>
          <button type="button" className="btn secondary" onClick={() => { void profile.refetch(); void targets.refetch(); }}>Retry</button>
        </div>
      ) : profile.isPending || (language && targets.isPending) ? <p role="status">Loading your words…</p> : !language ? (
        <Link to="/onboarding">Choose your learning language first</Link>
      ) : eligible.length === 0 ? (
        fromVideo ? <p>No saved words to practise yet. <Link to={`/library/videos/${selectedEntry.item}/learn`}>Save words from this video</Link></p>
          : <p>No words to choose yet. <Link to="/words">Add words to My words</Link> or save them from a video.</p>
      ) : (
        <form className="stack" onSubmit={confirm}>
          <fieldset className="stack">
            <legend>Words for this conversation</legend>
            {eligible.map((word) => (
              <label key={word.conceptId} className="card row">
                <input type="checkbox" style={{ width: "auto" }} checked={selected.includes(word.conceptId)}
                       disabled={!selected.includes(word.conceptId) && selected.length >= MAX_WORDS}
                       onChange={(event) => setSelected((current) => event.target.checked
                         ? [...current, word.conceptId] : current.filter((id) => id !== word.conceptId))} />
                <span style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}><strong>{word.text}</strong> · {word.status === "backlog" ? "Waiting" : "Learning"}
                  {word.gloss ? <span className="muted small"> · {word.gloss}</span> : null}</span>
              </label>
            ))}
          </fieldset>
          <p role="status" className="small muted">{selected.length} of {MAX_WORDS} selected</p>
          <p className="small">Your microphone audio is sent to DeepLingo and Gemini Live during the session. DeepLingo does not save an audio recording. After speaking, a temporary text transcript can be analyzed to update word-use progress; the text is deleted within 15 minutes.</p>
          <label className="row">
            <input type="checkbox" style={{ width: "auto" }} checked={consent} onChange={(event) => setConsent(event.target.checked)} />
            <span style={{ flex: 1, minWidth: 0 }}>I agree to stream my microphone audio and have a temporary text transcript analyzed for this session.</span>
          </label>
          <button type="submit" className="btn primary" disabled={!consent || selected.length === 0}>Continue to speaking</button>
        </form>
      )}
    </section>
  );
}
