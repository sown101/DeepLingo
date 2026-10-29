import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { LABEL_TEXT, levelName, percent, type CoverageLabel, type VideoCoverage } from "./coverageModels";

// A short mark for the Library list: "Comfortable · about 96% known". Shown only when the server
// has a number; never blocks the card.
export function CoverageBadge({ label, coverage, languageCode }: { label: CoverageLabel; coverage: number; languageCode?: string | null }) {
  return (
    <>
      <span className={`badge coverage-${label}`}
            title="An estimate from the video's transcript, the dictionary and the words you know">
        {LABEL_TEXT[label]} · about {percent(coverage)} known
      </span>
      {languageCode === "zh" ? <span className="small"> ước tính tiếng Trung chưa được hiệu chuẩn</span> : null}
    </>
  );
}

// Detail card on the video page: the same estimate with what to do about it.
export function VideoCoverageCard({ libraryItemId }: { libraryItemId: string }) {
  const { coverage } = useContainer();
  const query = useQuery({
    queryKey: ["video-coverage", libraryItemId],
    queryFn: () => coverage.forVideo(libraryItemId),
    retry: false,
  });
  if (query.isLoading) return <p role="status" className="muted small">Estimating how much you will understand…</p>;
  // No profile (unsupported language, no transcript words) or a failed read: show nothing rather than a guess.
  if (query.isError || !query.data) return null;
  return <CoverageDetails view={query.data} />;
}

export function CoverageDetails({ view }: { view: VideoCoverage }) {
  const toTarget = view.wordsToTarget;
  return (
    <div className="card stack video-coverage" aria-label="How much of this video you may understand">
      <p>
        <CoverageBadge label={view.label} coverage={view.coverage} languageCode={view.languageCode} />{" "}
        <span className="muted small">Estimate</span>
      </p>
      <p className="small">
        You probably know {view.knownTokens} of {view.tokenCount} words in this video. Around{" "}
        {percent(view.targetCoverage)} makes spoken video comfortable to follow.
      </p>
      {toTarget === 0 ? <p className="small">You are already at that level for this video.</p> : null}
      {toTarget !== null && toTarget > 0 ? (
        <p className="small">Learning the {toTarget} most frequent unknown {toTarget === 1 ? "word" : "words"} would get you there.</p>
      ) : null}
      {toTarget === null ? <p className="small muted">Some words here are not in the dictionary, so we cannot say how many words would be enough.</p> : null}
      {view.speechRateWpm !== null ? <p className="small muted">Speaking speed: about {Math.round(view.speechRateWpm)} words per minute.</p> : null}
      {view.derivedShare > 0 ? (
        <p className="small muted">For {percent(view.derivedShare)} of the words the level is inferred from their characters (marked ≈).</p>
      ) : null}
      {view.declaredLevel === null ? (
        <p className="small muted">
          Tell us your level in <Link to="/words">My words</Link> for a better estimate.
        </p>
      ) : null}
      {view.distribution.length > 0 ? (
        <ul className="level-mix small" aria-label="Words by level">
          {view.distribution.map((item) => (
            <li key={item.level}>
              <span>{levelName(item.level)}</span> <span className="muted">{percent(item.share)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {view.topUnknown.length > 0 ? (
        <>
          <p className="small"><strong>Most frequent words you may not know</strong></p>
          <ul className="top-unknown small">
            {view.topUnknown.map((word) => (
              <li key={word.text}>
                <span className="expression">{word.text}</span>{" "}
                {word.level ? (
                  <span className="level-badge" title={word.levelDerived ? "Level inferred from the characters of the word" : undefined}>
                    {word.levelDerived ? `≈${word.level}` : word.level}
                  </span>
                ) : null}{" "}
                <span className="muted">×{word.occurrences}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}
