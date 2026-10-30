import { Link } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { pcmDurationMs } from "../../lib/audio/wav";
import { prefersReducedMotion } from "../../lib/motion";
import type { JamHint, JamReport, JamSession } from "./speakingModels";
import { BAND_COPY, ScoreBars, ScoreRing, speakingErrorMessage } from "./SpeakingFeedback";
import { T, useT, tr } from "../../i18n/i18n";

type Phase = "pick" | "starting" | "ready" | "countdown" | "live" | "finishing" | "report";

interface LiveState {
  texts: Record<number, string>;
  used: string[];
  popups: string[];
  shown: string[];
  liveErrors: number;
}

const EMPTY_LIVE: LiveState = { texts: {}, used: [], popups: [], shown: [], liveErrors: 0 };
const POPUP_MS = 7000;

export function JamScreen() {
  const t = useT();
  const { speaking } = useContainer();
  const topicsQuery = useQuery({ queryKey: ["jam-topics"], queryFn: () => speaking.listJamTopics(), retry: false });

  const [phase, setPhase] = useState<Phase>("pick");
  const [session, setSession] = useState<JamSession | null>(null);
  const [report, setReport] = useState<JamReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [countdown, setCountdown] = useState(3);
  const [secondsLeft, setSecondsLeft] = useState(60);
  const [pendingTopic, setPendingTopic] = useState<string | null>(null);
  const [level, setLevel] = useState(0);
  const [live, setLive] = useState<LiveState>(EMPTY_LIVE);

  const recorderRef = useRef<PcmRecorder | null>(null);
  const timersRef = useRef<number[]>([]);
  const generationRef = useRef(0);
  const sequenceRef = useRef(0);
  const startingRef = useRef(false);

  const clearTimers = () => {
    timersRef.current.forEach((id) => window.clearInterval(id));
    timersRef.current = [];
  };

  useEffect(() => () => {
    generationRef.current += 1;
    clearTimers();
    recorderRef.current?.dispose();
  }, []);

  async function start(topicId: string | null) {
    setError(null);
    setPendingTopic(topicId ?? "surprise");
    setPhase("starting");
    const generation = ++generationRef.current;
    try {
      const next = await speaking.startJam(topicId);
      if (generation !== generationRef.current) return;
      setSession(next);
      setSecondsLeft(next.duration_seconds);
      setPhase("ready");
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(speakingErrorMessage(cause instanceof ApiError ? cause : null));
      setPhase("pick");
    }
  }

  // Starts the microphone unless the screen was reset/unmounted meanwhile, so
  // a late permission grant never leaves an orphaned capture running.
  async function acquireRecorder(): Promise<PcmRecorder | null> {
    if (startingRef.current) return null;
    startingRef.current = true;
    const generation = generationRef.current;
    try {
      const recorder = await startPcmRecorder(setLevel);
      if (generation !== generationRef.current) {
        recorder.dispose();
        return null;
      }
      return recorder;
    } finally {
      startingRef.current = false;
    }
  }

  async function begin() {
    if (!session || recorderRef.current) return;
    setError(null);
    try {
      const recorder = await acquireRecorder();
      if (!recorder) return;
      recorderRef.current = recorder;
    } catch (cause) {
      setError(cause instanceof MicrophoneError && cause.kind === "denied"
        ? tr("Microphone access was blocked. Allow the microphone and try again.")
        : tr("No microphone is available in this browser."));
      return;
    }
    // The microphone warms up during the countdown; that audio is discarded.
    setLive(EMPTY_LIVE);
    sequenceRef.current = 0;
    setCountdown(3);
    setPhase("countdown");
    let remaining = 3;
    const countdownTimer = window.setInterval(() => {
      remaining -= 1;
      setCountdown(remaining);
      if (remaining <= 0) {
        window.clearInterval(countdownTimer);
        recorderRef.current?.stop();
        recorderRef.current = null;
        void goLive();
      }
    }, 1000);
    timersRef.current.push(countdownTimer);
  }

  async function goLive() {
    if (!session) return;
    try {
      const recorder = await acquireRecorder();
      if (!recorder) return;
      recorderRef.current = recorder;
    } catch {
      setError(tr("The microphone stopped unexpectedly. Try again."));
      setPhase("ready");
      return;
    }
    const generation = ++generationRef.current;
    const startedAt = performance.now();
    setPhase("live");
    const clock = window.setInterval(() => {
      const left = Math.max(0, session.duration_seconds - Math.floor((performance.now() - startedAt) / 1000));
      setSecondsLeft(left);
      if (left <= 0) void finish();
    }, 250);
    const chunker = window.setInterval(() => void sendChunk(generation), session.chunk_seconds * 1000);
    timersRef.current.push(clock, chunker);
  }

  async function sendChunk(generation: number) {
    const recorder = recorderRef.current;
    if (!recorder || !session) return;
    const samples = recorder.takeChunk();
    if (pcmDurationMs(samples) < 300) return;
    const sequence = sequenceRef.current++;
    try {
      const result = await speaking.sendJamChunk(session, sequence, samples);
      if (generation !== generationRef.current) return;
      setLive((previous) => {
        const used = [...new Set([...previous.used, ...result.used_hint_ids])];
        const fresh = result.suggested_hint_ids.filter((id) => !used.includes(id) && !previous.shown.includes(id));
        return {
          texts: { ...previous.texts, [sequence]: result.text },
          used,
          popups: [...previous.popups.filter((id) => !used.includes(id)), ...fresh].slice(-2),
          shown: [...previous.shown, ...fresh],
          liveErrors: previous.liveErrors,
        };
      });
      result.suggested_hint_ids.forEach((id) => {
        const timer = window.setTimeout(() => {
          setLive((previous) => ({ ...previous, popups: previous.popups.filter((popup) => popup !== id) }));
        }, POPUP_MS);
        timersRef.current.push(timer);
      });
    } catch {
      if (generation === generationRef.current) {
        setLive((previous) => ({ ...previous, liveErrors: previous.liveErrors + 1 }));
      }
    }
  }

  async function finish() {
    const recorder = recorderRef.current;
    if (!recorder || !session) return;
    recorderRef.current = null;
    clearTimers();
    const generation = ++generationRef.current;
    const samples = recorder.stop();
    setPhase("finishing");
    try {
      const next = await speaking.finishJam(session, samples);
      if (generation !== generationRef.current) return;
      setReport(next);
      setPhase("report");
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(speakingErrorMessage(cause instanceof ApiError ? cause : null));
      setPhase("ready");
    }
  }

  function reset(toPick: boolean) {
    generationRef.current += 1;
    clearTimers();
    recorderRef.current?.dispose();
    recorderRef.current = null;
    setReport(null);
    setError(null);
    setLive(EMPTY_LIVE);
    if (toPick) {
      setSession(null);
      setPhase("pick");
    } else if (session) {
      void start(session.topic.id);
    }
  }

  const hintsById = new Map((session?.hints ?? []).map((hint) => [hint.id, hint]));
  const transcript = Object.keys(live.texts).map(Number).sort((a, b) => a - b).map((key) => live.texts[key]).join(" ").trim();

  return (
    <section className="stack jam-screen">
      <div className="page-head">
        <div>
          <p className="eyebrow"><T>Speaking · Just a minute</T></p>
          <h1>{session && phase !== "pick" ? session.topic.title : <T>Speak for one minute</T>}</h1>
        </div>
        {phase === "pick" || phase === "starting" ? (
          <Link className="companion-pill" to="/companion?entry=home">
            <span className="companion-pill-icon" aria-hidden="true" />
            <T>Talk with your companion</T>
          </Link>
        ) : null}
        {phase !== "pick" && phase !== "starting" && phase !== "live" && phase !== "countdown" && phase !== "finishing" ? (
          <button type="button" className="btn ghost" onClick={() => reset(true)}><T>Choose another topic</T></button>
        ) : null}
      </div>
      {error ? <p className="banner error" role="alert">{error}</p> : null}

      {phase === "pick" || phase === "starting" ? (
        <div className="jam-pick">
          <div className="card stack jam-howto">
            <h2><T>How it works</T></h2>
            <ol className="jam-steps">
              <li><T>Pick a topic — or let us surprise you.</T></li>
              <li><T>Read the prompt and the words you've already learned.</T></li>
              <li><T>Talk for 60 seconds. Hints pop up when a learned word fits what you're saying.</T></li>
              <li><T>Get feedback on fluency, grammar, vocabulary and pronunciation.</T></li>
            </ol>
            <button type="button" className="btn primary" onClick={() => void start(null)} disabled={phase === "starting"}>
              {phase === "starting" ? <T>Preparing your topic…</T> : <T>Surprise me</T>}
            </button>
          </div>
          {topicsQuery.isError ? (
            <div className="card error-card" role="alert">
              <p><T>Topics could not be loaded.</T></p>
              <button type="button" className="btn secondary" onClick={() => void topicsQuery.refetch()}><T>Retry</T></button>
            </div>
          ) : null}
          <div className="jam-topics">
            {phase === "starting" ? (
              <div className="jam-preparing" role="status">
                <span className="jam-preparing-spinner" aria-hidden="true" />
                <span>
                  <strong><T>Preparing your topic…</T></strong>
                  <span className="muted small"><T>Picking a prompt and the words you already know. This takes a few seconds.</T></span>
                </span>
              </div>
            ) : null}
            <div className="topic-grid">
              {(topicsQuery.data ?? []).map((topic) => (
                <button
                  key={topic.id}
                  type="button"
                  className={phase === "starting" && pendingTopic === topic.id ? "topic-card preparing" : "topic-card"}
                  disabled={phase === "starting"}
                  aria-busy={phase === "starting" && pendingTopic === topic.id}
                  onClick={() => void start(topic.id)}
                >
                  <span className="small muted capitalize">{topic.category.replace("_", " ")}</span>
                  <strong>{topic.title}</strong>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      {session && (phase === "ready" || phase === "countdown") ? (
        <div className="jam-prep stack">
          <div className="card stack">
            <p className="jam-prompt" lang={session.language_code}>{session.topic.prompt}</p>
            {session.topic.idea_starters.length > 0 ? (
              <ul className="idea-list" lang={session.language_code}>
                {session.topic.idea_starters.map((idea) => <li key={idea}>{idea}</li>)}
              </ul>
            ) : null}
          </div>
          <HintTray hints={session.hints} used={[]} languageCode={session.language_code} />
          {session.extra_phrases.length > 0 ? (
            <div className="card stack tight">
              <h3><T>Useful new phrases</T></h3>
              <ul className="phrase-list">
                {session.extra_phrases.map((phrase) => (
                  <li key={phrase.text}><span lang={session.language_code}>{phrase.text}</span> <span className="muted">— {phrase.meaning}</span></li>
                ))}
              </ul>
            </div>
          ) : null}
          {phase === "countdown" ? (
            <div className="countdown" aria-live="assertive">{countdown > 0 ? countdown : <T>Go!</T>}</div>
          ) : (
            <button type="button" className="btn primary jam-start" onClick={() => void begin()}>
              <T duration_seconds={session.duration_seconds}>{"Start speaking ({duration_seconds}s)"}</T>
            </button>
          )}
        </div>
      ) : null}

      {session && phase === "live" ? (
        <div className="jam-live">
          <div className="card stack jam-stage">
            <div className="row between">
              <div
                className={`jam-timer ${secondsLeft <= 10 ? "ending" : ""}`}
                role="timer"
                aria-live="off"
                style={{ ["--left" as string]: `${Math.max(0, Math.min(60, secondsLeft)) / 60}` }}
              >
                <T secondsLeft={secondsLeft}>{"{secondsLeft}s"}</T>
              </div>
              <div className="mic-meter wide" role="meter" aria-label={t("Microphone level")} aria-valuemin={0} aria-valuemax={100}
                aria-valuenow={Math.round(level * 100)}>
                <span style={{ width: `${Math.round(level * 100)}%` }} />
              </div>
              <button type="button" className="btn secondary" onClick={() => void finish()}><T>Finish</T></button>
            </div>
            <p className="jam-prompt small-prompt" lang={session.language_code}>{session.topic.prompt}</p>
            <div className="jam-transcript" aria-live="polite" lang={session.language_code}>
              {transcript || <span className="muted"><T>Start talking — your words appear here every few seconds.</T></span>}
            </div>
            {live.liveErrors >= 2 ? <p className="small muted"><T>Live hints are lagging. Keep talking — your report will still be complete.</T></p> : null}
          </div>
          <div className="jam-popups" aria-live="polite">
            {live.popups.map((id) => {
              const hint = hintsById.get(id);
              return hint ? (
                <div key={id} className={`hint-popup ${prefersReducedMotion() ? "" : "animate"}`}>
                  <span className="small muted"><T>Try using</T></span>
                  <strong lang={session.language_code}>{hint.text}</strong>
                  {hint.tip ? <span className="small">{hint.tip}</span> : null}
                </div>
              ) : null;
            })}
          </div>
          <HintTray hints={session.hints} used={live.used} languageCode={session.language_code} />
        </div>
      ) : null}

      {phase === "finishing" ? (
        <div className="card stack" role="status"><h2><T>Analysing your talk…</T></h2><p className="muted"><T>Transcribing, checking grammar and pronunciation.</T></p></div>
      ) : null}

      {phase === "report" && report && session ? (
        <JamReportView report={report} session={session} onRetry={() => reset(false)} onNewTopic={() => reset(true)} />
      ) : null}
    </section>
  );
}

function HintTray({ hints, used, languageCode }: { hints: JamHint[]; used: string[]; languageCode: string }) {
  if (hints.length === 0) {
    return <p className="small muted"><T>Learn words from your videos and they'll show up here as hints.</T></p>;
  }
  return (
    <div className="card stack tight">
      <h3><T length={used.length} length_={hints.length}>{"Words you've learned · {length}/{length_} used"}</T></h3>
      <ul className="hint-tray">
        {hints.map((hint) => (
          <li key={hint.id} className={used.includes(hint.id) ? "hint-chip used" : "hint-chip"}
            title={[hint.meaning, hint.tip].filter(Boolean).join(" — ")}>
            <span lang={languageCode}>{used.includes(hint.id) ? "✓ " : ""}{hint.text}</span>
            {hint.meaning ? <span className="small muted">{hint.meaning}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function JamReportView({ report, session, onRetry, onNewTopic }: {
  report: JamReport; session: JamSession; onRetry: () => void; onNewTopic: () => void;
}) {
  const t = useT();
  const used = new Set(report.used_hint_ids);
  const metrics = report.metrics;
  return (
    <div className="stack jam-report">
      <div className="metric-grid">
        <Metric label="Speaking time" value={`${Math.round(metrics.speech_ms / 1000)}s`} />
        <Metric label="Words per minute" value={metrics.words_per_minute === null ? "—" : String(metrics.words_per_minute)} />
        <Metric label="Learned words used" value={`${used.size}/${report.hint_count}`} />
        <Metric label="Fillers (um, uh)" value={String(metrics.filler_count)} />
        <Metric label="Long pauses" value={String(metrics.long_pause_count)} />
      </div>

      {report.feedback_status === "ready" ? (
        <div className="card stack">
          <h2><T>Coach feedback</T></h2>
          {report.summary ? <p>{report.summary}</p> : null}
          {report.on_topic === false ? <p className="banner error"><T>Try to stay closer to the topic next time.</T></p> : null}
          {report.strengths.length > 0 ? (
            <ul className="strength-list">{report.strengths.map((item) => <li key={item}>{item}</li>)}</ul>
          ) : null}
        </div>
      ) : (
        <p className="banner error"><T>Detailed feedback is unavailable right now, but your talk and metrics are below.</T></p>
      )}

      {report.corrections.length > 0 ? (
        <div className="card stack">
          <h2><T>Polish these</T></h2>
          <ul className="correction-list">
            {report.corrections.map((item, index) => (
              <li key={index}>
                <p><span className="quote" lang={session.language_code}>“{item.quote}”</span> → <strong lang={session.language_code}>{item.better}</strong></p>
                <p className="small muted">{item.explanation}</p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {report.missed_opportunities.length > 0 ? (
        <div className="card stack">
          <h2><T>Next time, try using</T></h2>
          <ul className="correction-list">
            {report.missed_opportunities.map((item) => (
              <li key={item.hint_id}>
                <strong lang={session.language_code}>{item.text}</strong>
                <p className="small" lang={session.language_code}>{item.example}</p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {report.pronunciation ? (
        <div className="card stack">
          <h2><T>Pronunciation</T></h2>
          <div className="row">
            <ScoreRing value={report.pronunciation.scores.pronunciation} label="Pronunciation" />
            <div className="stack tight">
              <strong>{t(BAND_COPY[report.pronunciation.band].title)}</strong>
              {report.pronunciation.weak_words.length > 0 ? (
                <span className="small"><T>Practise:</T> <span lang={session.language_code}>{report.pronunciation.weak_words.join(", ")}</span></span>
              ) : <span className="small muted"><T>No problem words detected.</T></span>}
            </div>
          </div>
          <ScoreBars scores={report.pronunciation.scores} />
        </div>
      ) : null}

      <details className="card">
        <summary><T>What you said</T></summary>
        <p lang={session.language_code}>{report.transcript}</p>
      </details>
      <p className="small muted"><T>Speaking practice is feedback only — it doesn't change your mastery or review schedule.</T></p>
      <div className="row">
        <button type="button" className="btn primary" onClick={onRetry}><T>Try this topic again</T></button>
        <button type="button" className="btn secondary" onClick={onNewTopic}><T>New topic</T></button>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  const t = useT();
  return (
    <div className="metric">
      <span className="metric-value">{value}</span>
      <span className="small muted">{t(label)}</span>
    </div>
  );
}
