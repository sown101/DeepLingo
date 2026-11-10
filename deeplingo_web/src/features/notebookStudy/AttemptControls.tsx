import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { BAND_COPY } from "../speaking/SpeakingFeedback";
import type { FeedbackBand } from "../speaking/speakingModels";
import type { PronunciationAttempt } from "./usePronunciationAttempt";

/** The microphone, the replay of the learner's own attempt, and the score: the same in the dialog and in practice. */
export function AttemptControls({ attempt, word }: { attempt: PronunciationAttempt; word: { languageCode: string; text: string } }) {
  const t = useT();
  const recording = attempt.phase === "recording";
  const band = attempt.result ? BAND_COPY[attempt.result.band as FeedbackBand] : undefined;
  return <>
    {attempt.result ? (
      <div className="st-score" aria-live="polite">
        <T n={Math.round(attempt.result.pronunciation)}>{"Pronunciation score: {n}"}</T>
        {band ? <> · {t(band.title)}</> : null}
      </div>
    ) : null}
    {attempt.phase === "assessing" ? <p className="st-note" role="status"><T>Checking your pronunciation…</T></p> : null}
    {attempt.error ? <p className="st-error" role="alert">{attempt.error}</p> : null}
    <div className="st-mic-row">
      <button type="button" className={`st-mic${recording ? " rec" : ""}`} disabled={attempt.phase === "assessing"}
        aria-label={t(recording ? "Stop recording" : "Start recording")}
        onClick={() => void (recording ? attempt.stop(word) : attempt.start(word))}>
        <Icon name={recording ? "stop" : "mic"} />
      </button>
      <button type="button" className="nb-round" disabled={!attempt.attemptUrl || recording} aria-label={t("Replay your attempt")} onClick={attempt.replay}>
        <Icon name="play" />
      </button>
    </div>
  </>;
}
