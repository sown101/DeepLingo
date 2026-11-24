import { useEffect, useRef, useState } from "react";
import { ChatMessage, ChatMessageBubble } from "@astryxdesign/core/Chat";
import Languages from "lucide-react/icons/languages";
import Volume2 from "lucide-react/icons/volume-2";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { CompanionEntry, CompanionFeedback, CompanionRequest, CompanionTurn, PracticeSuggestion } from "./companionModels";
import { T, useT, tr } from "../../i18n/i18n";
import { StudyRequestCard } from "./StudyRequestCard";
import { ActionCard, GrammarCard, openingChoiceLabel, OpeningChoices, OptionsCard } from "./AgentLiveParts";
import { MAX_TYPED_CHARS } from "./realtimeClient";

// The text channel (/learner/me/companion/*): the typed turns of the one Tata screen when live voice is unavailable.
// The Tata screen chooses it by itself; the learner never picks a kind of chat (PRD FR-3.2, 2026-11-24).

export function companionErrorMessage(error: unknown): string {
  const code = error instanceof ApiError ? error.detail.code : undefined;
  switch (code) {
    case "voice_consent_required":
      return tr("Allow voice processing in Profile to talk with the agent.");
    case "companion_no_items":
      return tr("Watch and prepare a video first, then come back to talk about it.");
    case "companion_video_not_ready":
      return tr("This video is not ready for conversation yet.");
    case "companion_session_invalid":
      return tr("This conversation has ended. Start a new one.");
    case "language_profile_required":
      return tr("Choose your learning language first.");
    case "speaking_rate_limited":
      return tr("You're talking fast! Wait a few seconds and try again.");
    case "companion_text_invalid":
      return tr("Type a short answer (up to 300 characters).");
    case "companion_turn_unavailable":
      return tr("The companion could not answer. Please say it again.");
    case "companion_help_limit":
      return tr("That is enough help for this conversation.");
    default:
      if (error instanceof ApiError && (error.kind === "network" || error.kind === "timeout")) {
        return tr("Connection problem. Check your network and retry.");
      }
      return tr("The companion is temporarily unavailable. Please try again.");
  }
}

// Reply audio is a convenience: any playback failure leaves the text conversation working.
type Clip = { mime_type: string; base64: string };
type Player = { audio: HTMLAudioElement | null; url: string | null; queue: Clip[]; playing: boolean };

function playClip(clip: Clip, current: Player) {
  try {
    current.audio?.pause();
    if (current.url) URL.revokeObjectURL(current.url);
    current.audio = null;
    current.url = null;
    const bytes = Uint8Array.from(atob(clip.base64), (char) => char.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: clip.mime_type }));
    const audio = new Audio(url);
    current.audio = audio;
    current.url = url;
    current.playing = true;
    const next = () => {
      if (current.audio !== audio) return;
      current.playing = false;
      const following = current.queue.shift();
      if (following) playClip(following, current);
    };
    audio.onended = next;
    audio.onerror = next;
    void audio.play().catch(next);
  } catch {
    // Unsupported audio APIs or blocked playback: the reply text is still shown.
    current.playing = false;
  }
}

/** Plays clips one after another (a streamed reply arrives sentence by sentence). */
function playClips(clips: Clip[], current: Player) {
  stopAudio(current);
  const [first, ...rest] = clips;
  if (!first) return;
  current.queue = rest;
  playClip(first, current);
}

/** The next sentence of a streamed reply: played now, or after the one playing. */
function enqueueClip(clip: Clip, current: Player) {
  if (current.playing) current.queue.push(clip);
  else playClip(clip, current);
}

function stopAudio(current: Player) {
  current.queue = [];
  current.playing = false;
  current.audio?.pause();
}

/** The phase of the text channel; "off" until the Tata screen starts it. */
export type TextPhase = "off" | "starting" | "idle" | "thinking" | "finished" | "failed";

/** The selectors the server checks; the same ones the live channel sends. */
export interface TextContext { segment_id?: string; topic_id?: string; scenario_id?: string; swap_roles?: boolean }

/** One text-channel conversation. A consented session reads replies aloud and keeps notes; a text-only one does neither. */
export function useTextChannel(entry: CompanionEntry, item: string | null) {
  const { companion } = useContainer();
  const [phase, setPhase] = useState<TextPhase>("off");
  const [turns, setTurns] = useState<CompanionTurn[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [hintLevel, setHintLevel] = useState(0);
  const [feedback, setFeedback] = useState<CompanionFeedback | null>(null);
  const textOnly = useRef(false);
  const generationRef = useRef(0);
  const playerRef = useRef<Player>({ audio: null, url: null, queue: [], playing: false });
  // The speech of streamed replies, by turn, for "Play again"; `clipsTick` re-renders when a part arrives.
  const clipsRef = useRef(new WeakMap<CompanionTurn, Clip[]>());
  const [, setClipsTick] = useState(0);
  const latest = turns[turns.length - 1];
  // The newest open ticket, read when leaving to let the server close the conversation.
  const openTicketRef = useRef<{ ticket: string; spoke: boolean } | null>(null);
  useEffect(() => {
    openTicketRef.current = latest?.session_ticket
      ? { ticket: latest.session_ticket, spoke: turns.some((turn) => turn.learner_transcript !== null) }
      : null;
  }, [latest, turns]);

  /** A streamed turn's speech parts: each plays as it arrives, in order, and is kept for "Play again". */
  const streamAudio = (generation: number) => {
    const clips: Clip[] = [];
    const onAudio = (clip: Clip) => {
      if (generation !== generationRef.current) return;
      clips.push(clip);
      enqueueClip(clip, playerRef.current);
      setClipsTick((tick) => tick + 1);
    };
    return { clips, onAudio };
  };

  const accept = (turn: CompanionTurn) => {
    openTicketRef.current = turn.session_ticket ? { ticket: turn.session_ticket, spoke: turn.turn > 0 } : null;
    setTurns((previous) => [...previous, turn]);
    // The learner hesitated: the server's hint step opens without a tap (1 question and words, 2 frame, 3 example).
    setHintLevel(turn.auto_hint_level ? turn.auto_hint_level + 1 : 0);
    setPhase(turn.finished ? "finished" : "idle");
    if (turn.audio) playClips([turn.audio], playerRef.current);
  };

  // Best effort: ends the server conversation so a consenting learner's notes are kept.
  function finishOpenSession() {
    const open = openTicketRef.current;
    openTicketRef.current = null;
    if (open?.spoke) void companion.finish(open.ticket).catch(() => {});
  }

  useEffect(() => {
    const player = playerRef.current;
    return () => {
      finishOpenSession();
      generationRef.current += 1;
      stopAudio(player);
      if (player.url) URL.revokeObjectURL(player.url);
    };
    // Cleanup only; the Tata screen is keyed by its entry selection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function start(context: TextContext, onlyText: boolean) {
    finishOpenSession();
    textOnly.current = onlyText;
    const generation = ++generationRef.current;
    stopAudio(playerRef.current);
    setPhase("starting");
    setError(null);
    setFeedback(null);
    setTurns([]);
    setHintLevel(0);
    try {
      const body = { ...context, ...(onlyText ? { text_only: true } : {}) };
      const turn = await (Object.keys(body).length ? companion.start(entry, item, body) : companion.start(entry, item));
      if (generation === generationRef.current) accept(turn);
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(companionErrorMessage(cause));
      setPhase("failed");
    }
  }

  /** Stops this conversation without a result, as when the live channel takes over again. */
  function reset() {
    finishOpenSession();
    generationRef.current += 1;
    stopAudio(playerRef.current);
    setTurns([]);
    setError(null);
    setFeedback(null);
    setPhase("off");
  }

  async function finish() {
    const open = openTicketRef.current;
    if (!open || phase === "thinking") return;
    openTicketRef.current = null;
    const generation = ++generationRef.current;
    stopAudio(playerRef.current);
    setPhase("thinking");
    try {
      const result = await companion.finish(open.ticket);
      if (generation === generationRef.current) { setFeedback(result ?? null); setPhase("finished"); }
    } catch (cause) {
      if (generation === generationRef.current) { setError(companionErrorMessage(cause)); setPhase("failed"); }
    }
  }

  async function turnWith(call: (ticket: string, onAudio: ((clip: Clip) => void) | undefined) => Promise<CompanionTurn>) {
    const ticket = latest?.session_ticket;
    if (!ticket || phase !== "idle") return false;
    const generation = generationRef.current;
    setError(null);
    setPhase("thinking");
    try {
      const speech = streamAudio(generation);
      const turn = await call(ticket, textOnly.current ? undefined : speech.onAudio);
      if (generation !== generationRef.current) return false;
      clipsRef.current.set(turn, speech.clips);
      accept(turn);
      return true;
    } catch (cause) {
      if (generation !== generationRef.current) return false;
      setError(companionErrorMessage(cause));
      setPhase(cause instanceof ApiError && cause.detail.code === "companion_session_invalid" ? "finished" : "idle");
      return false;
    }
  }

  /** A typed turn; true once Tata answered it. */
  function send(text: string): Promise<boolean> {
    const answer = text.trim().slice(0, MAX_TYPED_CHARS);
    if (!answer) return Promise.resolve(false);
    return turnWith((ticket, onAudio) => companion.turnText(ticket, answer, onAudio));
  }

  /** A help button is an explicit request: the agent answers it with the matching help, with the typed words or without. */
  function request(kind: CompanionRequest, words: string): Promise<boolean> {
    const typed = words.trim().slice(0, MAX_TYPED_CHARS) || undefined;
    return turnWith((ticket, onAudio) => companion.turnRequest(ticket, kind, typed, onAudio)).then(sent => sent && !!typed);
  }

  function replay(turn: CompanionTurn) {
    if (turn.audio) playClips([turn.audio], playerRef.current);
    else playClips(clipsRef.current.get(turn) ?? [], playerRef.current);
  }

  const hasAudio = (turn: CompanionTurn) => !!turn.audio || (clipsRef.current.get(turn)?.length ?? 0) > 0;

  return { phase, turns, latest, error, hintLevel, setHintLevel, feedback, start, reset, finish, send, request, replay, hasAudio };
}

export type TextChannel = ReturnType<typeof useTextChannel>;

const TOOL_LABEL: Record<PracticeSuggestion["tool"], string> = {
  dictation: "Dictation",
  shadowing: "Shadowing",
};

/** The typed turns as the Tata screen shows them: the learner's line, Tata's reply and the help that came with it. */
export function TextTurns({ channel, onPractice }: { channel: TextChannel; onPractice?: (suggestion: PracticeSuggestion) => void }) {
  const t = useT();
  const [showSupport, setShowSupport] = useState<Record<number, boolean>>({});
  const { turns, phase } = channel;
  if (turns.length === 0) return null;
  return (
    <ol className="companion-log" aria-label={t("Transcript")} aria-live="polite">
      {turns.map((turn, index) => (
        <li key={index} className="companion-turn">
          {turn.learner_transcript ? (
            <ChatMessage sender="user">
              <ChatMessageBubble className="bubble learner">
                <span className="sr-only"><T>You said:</T> </span>{turn.learner_transcript}
              </ChatMessageBubble>
            </ChatMessage>
          ) : null}
          {turn.correction ? (
            <div className="bubble correction">
              <span className="strike">{turn.correction.quote}</span> → <strong>{turn.correction.suggestion}</strong>
              <span className="small">{turn.correction.note}</span>
            </div>
          ) : null}
          {turn.looked_up.map((word) => (
            <div key={word.headword} className="bubble lookup" aria-label={`Dictionary: ${word.headword}`}>
              <strong>{word.headword}</strong>
              <ul className="small">
                {word.senses.slice(0, 3).map((sense, i) => (
                  <li key={i}>{sense.part_of_speech ? <em>{sense.part_of_speech} </em> : null}{sense.text}</li>
                ))}
              </ul>
              {word.source_name ? (
                <span className="small muted">
                  <T>Source:</T>{" "}
                  {word.source_url ? (
                    <a href={word.source_url} target="_blank" rel="noopener noreferrer">{word.source_name}</a>
                  ) : (
                    word.source_name
                  )}
                  {word.source_license ? `, ${word.source_license}` : ""}
                </span>
              ) : null}
            </div>
          ))}
          {turn.used_items.length > 0 ? (
            <p className="small used-items"><T v1={turn.used_items.map((used) => used.text).join(", ")}>{"Nice! You used: {v1}"}</T></p>
          ) : null}
          <ChatMessage sender="assistant">
            <ChatMessageBubble className="bubble companion">
              <span lang={turn.language_code}>{turn.reply}</span>
              {showSupport[index] ? <span className="support small" lang={turn.support_language_code}>{turn.reply_support}</span> : null}
              <span className="row bubble-actions">
                {channel.hasAudio(turn) ? (
                  <button type="button" aria-label={t("Play again")} title={t("Play again")}
                    className="dl-btn dl-btn--ghost dl-btn--sm bubble-action-btn" onClick={() => channel.replay(turn)}>
                    <Volume2 size={14} aria-hidden="true" />
                  </button>
                ) : null}
                <button type="button" aria-label={t("Vietnamese")} title={t("Vietnamese")}
                  className="dl-btn dl-btn--ghost dl-btn--sm bubble-action-btn" aria-pressed={!!showSupport[index]}
                  onClick={() => setShowSupport((previous) => ({ ...previous, [index]: !previous[index] }))}>
                  <Languages size={14} aria-hidden="true" />
                </button>
              </span>
            </ChatMessageBubble>
          </ChatMessage>
          {turn.grammar ? <GrammarCard grammar={turn.grammar} /> : null}
          {turn.natural.length > 0 ? <OptionsCard kind="natural" items={turn.natural} /> : null}
          {turn.suggestions.length > 0 ? <OptionsCard kind="suggestions" items={turn.suggestions} /> : null}
          {turn.study_request ? <StudyRequestCard request={turn.study_request} /> : null}
          {turn.actions.map((card, position) => <ActionCard key={position} card={card} />)}
          {index === turns.length - 1 && turns.length === 1 && turn.choices.length > 0 && turn.session_ticket && phase === "idle"
            ? <OpeningChoices choices={turn.choices} onChoose={choice => void channel.send(openingChoiceLabel(t, choice))} /> : null}
          {turn.practice_suggestion && onPractice ? (
            <div className="bubble suggestion" aria-label={t("Practice suggestion")}>
              <span className="small" lang={turn.support_language_code}>{turn.practice_suggestion.reason}</span>
              <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm"
                onClick={() => onPractice(turn.practice_suggestion!)}>
                <T v1={t(TOOL_LABEL[turn.practice_suggestion.tool])}>{"Open {v1}"}</T>
              </button>
            </div>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

// The hint ladder steps (1 question, 2 words, 3 frame, 4 example) the agent filled in for a turn.
function givenHintLevels(hints: CompanionTurn["hints"]): number[] {
  return [hints.question, hints.items.length > 0, hints.frame, hints.model_sentence]
    .flatMap((given, index) => (given ? [index + 1] : []));
}

/** The latest turn's hints, opened one step at a time; only the steps the agent filled in are offered. */
export function TextHints({ channel }: { channel: TextChannel }) {
  const t = useT();
  const { latest, hintLevel, setHintLevel, phase } = channel;
  if (!latest || latest.finished || phase !== "idle") return null;
  const givenHints = givenHintLevels(latest.hints);
  if (givenHints.length === 0) return null;
  const nextHintLevel = givenHints.find((level) => level > hintLevel);
  return (
    <section className="companion-hints" aria-label={t("Hints")}>
      {hintLevel >= 1 && latest.hints.question ? <p>{latest.hints.question}</p> : null}
      {hintLevel >= 2 && latest.hints.items.length > 0 ? (
        <ul className="hint-items">
          {latest.hints.items.map((hint) => (
            <li key={hint.id}><strong>{hint.text}</strong>{hint.meaning ? ` — ${hint.meaning}` : ""}</li>
          ))}
        </ul>
      ) : null}
      {hintLevel >= 3 && latest.hints.frame ? (
        <p><strong lang={latest.language_code}>{latest.hints.frame.frame}</strong><br />
          <span className="small muted">{latest.hints.frame.reason}</span></p>
      ) : null}
      {hintLevel >= 4 && latest.hints.model_sentence ? (
        <p><span lang={latest.language_code}>{latest.hints.model_sentence}</span><br />
          <span className="small muted"><T>Now say it in your own words.</T></span></p>
      ) : null}
      {nextHintLevel !== undefined ? (
        <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => setHintLevel(nextHintLevel)}>
          {hintLevel === 0 ? <T>Need a hint?</T> : <T>Another hint</T>}
        </button>
      ) : null}
    </section>
  );
}
