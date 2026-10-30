import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { RUNG_LABELS } from "../words/wordsModels";
import { pendingAnalysis, UUID, wordProgress, type SpeakingHistoryItem } from "./learningProgressModels";
import { T, useT } from "../../i18n/i18n";

export function LearningProgressScreen() {
  const { onboarding } = useContainer();
  const [params] = useSearchParams();
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile(), retry: false });
  const selected = params.get("language");
  const language = selected === "en" || selected === "zh" ? selected : profile.data?.learning_language;
  if (profile.isPending) return <p role="status"><T>Loading learning progress…</T></p>;
  if (profile.isError) return <div role="alert"><p><T>Your learning language could not be loaded.</T></p>
    <button className="btn secondary" onClick={() => void profile.refetch()}><T>Retry learning language</T></button></div>;
  if (language !== "en" && language !== "zh") return <section className="stack"><h1><T>Learning progress</T></h1>
    <Link to="/onboarding"><T>Choose your learning language first</T></Link></section>;
  return <Progress key={`${language}:${params.get("video") ?? ""}`} language={language} videoId={params.get("video")} />;
}

function Progress({ language, videoId }: { language: "en" | "zh"; videoId: string | null }) {
  const t = useT();
  const { words, progress, library } = useContainer();
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [shown, setShown] = useState(8);
  const started = useRef(Date.now());
  const previouslyPending = useRef(new Set<string>());
  const validVideo = videoId === null || UUID.test(videoId);
  const targets = useQuery({ queryKey: ["my-words", language], queryFn: () => words.list(language), retry: false });
  const videos = useQuery({ queryKey: ["library"], queryFn: () => library.listVideos(), retry: false });
  const history = useInfiniteQuery({
    queryKey: ["speaking-history", language, videoId], initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => progress.loadSpeakingHistory(language, videoId ?? undefined, pageParam ?? undefined),
    getNextPageParam: page => page.nextCursor ?? undefined, enabled: validVideo, retry: false,
    refetchInterval: query => query.state.data?.pages.length === 1
      && query.state.data.pages[0].sessions.some(x => pendingAnalysis(x.status))
      && Date.now() - started.current < 15 * 60_000 ? 3000 : false,
  });
  const sessions = useMemo(() => {
    const seen = new Set<string>();
    return (history.data?.pages.flatMap(page => page.sessions) ?? []).filter(item => {
      if (seen.has(item.sessionId)) return false;
      seen.add(item.sessionId); return true;
    });
  }, [history.data]);
  useEffect(() => {
    if (sessions.some(item => item.status === "completed" && previouslyPending.current.has(item.sessionId))) {
      void cache.invalidateQueries({ queryKey: ["my-words", language] });
    }
    previouslyPending.current = new Set(sessions.filter(item => pendingAnalysis(item.status)).map(item => item.sessionId));
  }, [cache, language, sessions]);
  const current = targets.data?.words ?? [];
  const summary = wordProgress(current);
  const byId = new Map((videos.data ?? []).map(item => [item.library_item_id, item]));
  function chooseLanguage(value: string) { const next = new URLSearchParams(params); next.set("language", value); next.delete("video"); setParams(next); }
  function chooseVideo(value: string) { const next = new URLSearchParams(params); if (value) next.set("video", value); else next.delete("video"); setParams(next); }

  return <section className="stack learning-progress">
    <div className="row between"><div><h1><T>Learning progress</T></h1><p className="muted"><T>Your word-use stages and speaking updates.</T></p></div>
      <button className="btn secondary" disabled={targets.isFetching || history.isFetching} onClick={() => { void targets.refetch(); if (validVideo) void history.refetch(); }}><T>Refresh progress</T></button>
    </div>
    <label className="stack tight"><T>Learning language</T>
      <select value={language} onChange={event => chooseLanguage(event.target.value)}><option value="en">English</option><option value="zh">中文</option></select>
    </label>
    <section className="card stack" aria-labelledby="word-stages-title">
      <h2 id="word-stages-title"><T>Your word stages</T></h2>
      <p><T>Current stages across your practice in this language. A stage records evidence for a word, not an overall language score.</T></p>
      {targets.isPending ? <p role="status"><T>Loading word stages…</T></p> : targets.isError ? <div role="alert"><p><T>Your word stages could not be loaded.</T></p>
        <button className="btn secondary" onClick={() => void targets.refetch()}><T>Retry word stages</T></button></div> : <>
        <dl className="card-grid" aria-label={t("Word stages")}>{summary.stages.map((count, rung) => <div className="card" key={rung}>
          <dt>{t(RUNG_LABELS[rung])}</dt><dd className="expression">{count}</dd>
        </div>)}</dl>
        {current.length === 0 ? <p><T>No tracked words yet.</T> <Link to="/library"><T>Choose a video to get started</T></Link>.</p> : null}
        <p className="small muted"><T>“Used with a hint” records supported use. “Used on your own” records independent use. These stages do not mark a word known.</T></p>
      </>}
    </section>
    <section className="card stack" aria-labelledby="keep-practising-title">
      <h2 id="keep-practising-title"><T>What to practise next</T></h2>
      {targets.isSuccess ? <>
        {summary.due.length ? <p><T n={summary.due.length}>{summary.due.length === 1 ? "{n} word is due on your existing review schedule." : "{n} words are due on your existing review schedule."}</T> <Link to="/review/quick"><T>Start Quick review</T></Link></p> : <p><T>No words are currently due on your review schedule.</T></p>}
        <p><T>Saved words below the independent-use stage. Choose what to practise; viewing this list keeps your word plan as it is.</T></p>
        {summary.toPractise.length ? <>
          <ul className="word-list">{summary.toPractise.slice(0, shown).map(word => <li className="row between" key={word.conceptId}>
            <span><strong>{word.text}</strong>{word.gloss ? <span className="muted"> · {word.gloss}</span> : null}</span>
            <span>{t(RUNG_LABELS[word.rung])} · {word.status === "backlog" ? <T>Waiting</T> : <T>Learning</T>}</span>
          </li>)}</ul>
          {summary.toPractise.length > shown ? <button className="btn ghost" onClick={() => setShown(n => n + 8)}><T>Show more practice words</T></button> : null}
          <Link className="btn secondary" to="/agent?mode=voice&entry=home"><T>Practise with your agent</T></Link>
        </> : <p><T>No saved active or waiting words below that stage.</T></p>}
      </> : <p className="muted"><T>Practice suggestions appear when your word stages are available.</T></p>}
      <Link to="/words"><T>Manage my words</T></Link>
    </section>
    <section className="card stack" aria-labelledby="speaking-history-title">
      <h2 id="speaking-history-title"><T>Speaking history</T></h2>
      <p><T>Selected words and confirmed use from your speaking updates. An empty result does not mean your whole conversation was incorrect.</T></p>
      <label className="stack tight"><T>History for video</T>
        <select value={videoId ?? ""} onChange={event => chooseVideo(event.target.value)}>
          <option value="">{t("All conversations")}</option>
          {(videos.data ?? []).filter(video => video.language_code === language).map(video => <option key={video.library_item_id} value={video.library_item_id}>{video.title}</option>)}
        </select>
      </label>
      {videoId ? <button className="btn ghost" onClick={() => chooseVideo("")}><T>Clear video filter</T></button> : null}
      <p className="small muted"><T>The video filter applies to history. Word stages above include all your practice in this language.</T></p>
      {videos.isError ? <div role="alert"><p><T>Video names could not be loaded. Your history is still available.</T></p>
        <button className="btn secondary" onClick={() => void videos.refetch()}><T>Retry video names</T></button></div> : null}
      {!validVideo ? <p role="alert"><T>This video filter is not valid. Clear it to see your history.</T></p>
        : history.isPending ? <p role="status"><T>Loading speaking history…</T></p>
        : history.isError && !history.data ? <div role="alert"><p><T>Your speaking history could not be loaded.</T></p>
          <button className="btn secondary" onClick={() => void history.refetch()}><T>Retry speaking history</T></button></div>
        : <>
          {history.isRefetchError ? <p role="alert"><T>Speaking updates could not be refreshed. Loaded history may be out of date.</T></p> : null}
          {sessions.length === 0 ? <p><T>No speaking updates yet for this selection. Updates appear after speaking with analysis enabled.</T></p> : null}
          <ul className="word-list">{sessions.map(item => <HistoryCard key={item.sessionId} item={item}
            title={item.libraryItemId ? byId.get(item.libraryItemId)?.title : undefined}
            videoAvailable={Boolean(item.libraryItemId && byId.has(item.libraryItemId))} />)}</ul>
          {history.isFetchNextPageError ? <p role="alert"><T>Older updates could not be loaded. Please try again.</T></p> : null}
          {history.hasNextPage ? <button className="btn secondary" disabled={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()}><T>Load older sessions</T></button> : null}
        </>}
    </section>
  </section>;
}

function HistoryCard({ item, title, videoAvailable }: { item: SpeakingHistoryItem; title?: string; videoAvailable: boolean }) {
  return <li className="card stack">
    <h3>{title ?? (item.libraryItemId ? <T>Video unavailable</T> : <T>Speaking practice</T>)}</h3>
    <time dateTime={item.occurredAt}>{new Date(item.occurredAt).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</time>
    {pendingAnalysis(item.status) ? <p role="status"><T>Reviewing selected word use…</T></p>
      : item.status === "completed" ? item.events.length === 0 ? <p><T>No reliable word use was confirmed in this session.</T></p>
        : <ul>{item.events.map(event => <li key={event.conceptId}><strong>{event.text}</strong> · {event.kind === "framed_use" ? <T>Used with support</T> : <T>Used independently</T>}</li>)}</ul>
      : <p>{item.status === "expired" ? <T>This speaking update expired. You can continue practising.</T> : <T>This speaking update could not be completed. You can continue practising.</T>}</p>}
    <details><summary><T length={item.targets.length}>{"Selected words ({length})"}</T></summary><ul>{item.targets.map(word => <li key={word.conceptId}>{word.text}</li>)}</ul></details>
    {videoAvailable ? <Link to={`/library/videos/${item.libraryItemId}/watch`}><T>Watch this video</T></Link> : null}
  </li>;
}
