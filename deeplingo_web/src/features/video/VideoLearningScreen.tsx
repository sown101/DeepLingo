import { useMemo, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { ConceptSheet } from "../concept/ConceptSheet";
import { SessionAnalysis } from "../companion/SessionAnalysis";
import { parseAnalysisReference } from "../companion/sessionAnalysisModels";
import { RUNG_LABELS } from "../words/wordsModels";
import { videoWordCandidates } from "./videoLearningModels";

const STATUS = { backlog: "Waiting", active: "Learning", suspended: "Paused", known: "Known" };

export function VideoLearningScreen() {
  const { libraryItemId = "" } = useParams();
  return <VideoLearning key={libraryItemId} libraryItemId={libraryItemId} />;
}

function VideoLearning({ libraryItemId }: { libraryItemId: string }) {
  const { library, playback, words, onboarding } = useContainer();
  const location = useLocation();
  const state = location.state as { videoId?: unknown; speakingAnalysis?: unknown } | null;
  const analysis = state?.videoId === libraryItemId ? parseAnalysisReference(state.speakingAnalysis) : undefined;
  const [meaningFor, setMeaningFor] = useState<string | null>(null);
  const [shown, setShown] = useState(12);
  const detail = useQuery({ queryKey: ["video-detail", libraryItemId], queryFn: () => library.getVideo(libraryItemId), retry: false });
  const video = detail.data;
  const language = video?.language_code;
  const ready = video?.processing_status === "ready";
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile(), enabled: Boolean(video), retry: false });
  const targets = useQuery({ queryKey: ["my-words", language, "video", libraryItemId],
    queryFn: () => words.list(language, libraryItemId), enabled: Boolean(ready && language), retry: false });
  const transcript = useQuery({ queryKey: ["transcript", libraryItemId], enabled: Boolean(ready), retry: false,
    queryFn: async () => {
      const found = await playback.getTranscript(libraryItemId);
      if (found.library_item_id !== libraryItemId) throw new ApiError("parse", null, { message: "Transcript unavailable" });
      return found;
    } });
  const candidates = useMemo(() => videoWordCandidates(transcript.data), [transcript.data]);
  const saved = targets.data?.words ?? [];
  const eligible = saved.filter((word) => word.saved && word.languageCode === language && ["backlog", "active"].includes(word.status));
  const languageMatches = profile.data?.learning_language === language;

  if (detail.isPending) return <p role="status">Loading your video…</p>;
  if (detail.isError || !video) return <section className="stack"><h1>Video unavailable</h1>
    <p role="alert">This video could not be opened from your Library.</p>
    <button className="btn secondary" onClick={() => void detail.refetch()}>Retry</button>
    <Link to="/library">Back to Library</Link></section>;

  return <section className="stack">
    <Link to="/library">Back to Library</Link>
    <h1>Learn from this video</h1><p className="expression">{video.title}</p>
    <nav className="row" aria-label="Video learning steps">
      <a href="#watch-video">Watch</a><a href="#choose-words">Choose words</a>
      <a href="#speak-words">Speak</a><a href="#word-progress">Word progress</a>
    </nav>
    <section className="card stack" id="watch-video" aria-labelledby="watch-video-title">
      <h2 id="watch-video-title">1. Watch and notice words</h2>
      <p>Watch with the transcript. Tap a word or phrase to explore its meaning in the sentence.</p>
      <Link className="btn secondary" to={`/library/videos/${libraryItemId}/watch`}>Watch or continue this video</Link>
    </section>
    <section className="card stack" id="choose-words" aria-labelledby="choose-words-title">
      <h2 id="choose-words-title">2. Choose words from the video</h2>
      <p>Open a meaning, then save the words you want to use. They stay in your word plan.</p>
      {!ready ? <p role="status">The transcript is still being prepared.</p>
        : transcript.isPending ? <p role="status">Loading words in context…</p>
        : transcript.isError ? <div role="alert"><p>Words in context could not be loaded.</p>
          <button className="btn secondary" onClick={() => void transcript.refetch()}>Retry words in context</button></div>
        : candidates.length ? <>
          <ul className="word-list">{candidates.slice(0, shown).map((word) => <li key={word.learningObjectId}>
            <button className="btn secondary" onClick={() => setMeaningFor(word.learningObjectId)}>Explore {word.expression}</button>
            <p className="small muted">{word.sentence}</p>
          </li>)}</ul>
          {candidates.length > shown ? <button className="btn ghost" onClick={() => setShown((n) => n + 12)}>Show more words</button> : null}
        </> : <p>Tap words in the transcript while watching to choose what to save.</p>}
    </section>
    <section className="card stack" id="speak-words" aria-labelledby="speak-words-title">
      <h2 id="speak-words-title">3. Speak with your words</h2>
      <p>Choose saved words from this video and discuss it with your companion.</p>
      {targets.isError ? <div role="alert"><p>Your video words could not be loaded.</p>
        <button className="btn secondary" onClick={() => void targets.refetch()}>Retry saved words</button></div>
        : targets.isPending && ready ? <p role="status">Loading saved words…</p>
        : eligible.length === 0 ? <p>Save a word from this video to get started.</p> : null}
      {profile.isError ? <div role="alert"><p>Your learning language could not be loaded.</p>
        <button className="btn secondary" onClick={() => void profile.refetch()}>Retry learning language</button></div>
        : profile.data && !languageMatches ? <p>Your learning language is different from this video. <Link to="/onboarding">Choose the video's language</Link> before speaking.</p> : null}
      {video.learning_status !== "ready" ? <p>Speaking becomes available when learning material is ready.</p> : null}
      {eligible.length > 0 && languageMatches && video.learning_status === "ready" && !targets.isError ?
        <Link className="btn primary" to={`/companion/speak?entry=video&item=${libraryItemId}&scope=video`}>Choose words and speak</Link> : null}
    </section>
    <section className="card stack" id="word-progress" aria-labelledby="word-progress-title">
      <h2 id="word-progress-title">4. Your word progress</h2>
      <p>These are the current stages of your saved words across your practice.</p>
      {analysis ? <SessionAnalysis analysis={analysis} /> : null}
      {targets.isError ? <p role="alert">Your current word progress is unavailable.</p>
        : targets.isPending && ready ? <p role="status">Loading word progress…</p>
        : saved.length === 0 ? <p>No words saved from this video yet.</p> :
        <ul className="word-list">{saved.map((word) => <li className="card stack" key={word.conceptId}>
          <p><strong>{word.text}</strong> · {STATUS[word.status]}</p>
          {word.gloss ? <p className="small muted">{word.gloss}</p> : null}
          <p className="small" aria-label={`Progress for ${word.text}`}>{RUNG_LABELS[word.rung]}</p>
        </li>)}</ul>}
      <Link to="/words">Manage all my words</Link>
    </section>
    {meaningFor ? <ConceptSheet key={meaningFor} libraryItemId={libraryItemId} learningObjectId={meaningFor} onClose={() => setMeaningFor(null)} /> : null}
  </section>;
}
