import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { LABEL_TEXT, levelName, percent, type CoverageLabel, type VideoCoverage } from "./coverageModels";
import { T, useT } from "../../i18n/i18n";

// A short mark for the Library list: "Comfortable · about 96% known". Shown only when the server
// has a number; never blocks the card.
export function CoverageBadge({ label, coverage, languageCode }: { label: CoverageLabel; coverage: number; languageCode?: string | null }) {
  const t = useT();
  return (
    <>
      <span className={`badge coverage-${label}`}
            title={t("An estimate from the video's transcript, the dictionary and the words you know")}>
        <T v1={t(LABEL_TEXT[label])} v2={percent(coverage)}>{"{v1} · about {v2} known"}</T>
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
  if (query.isLoading) return <p role="status" className="muted small"><T>Estimating how much you will understand…</T></p>;
  // No profile (unsupported language, no transcript words) or a failed read: show nothing rather than a guess.
  if (query.isError || !query.data) return null;
  return <CoverageDetails view={query.data} />;
}

export function CoverageDetails({ view }: { view: VideoCoverage }) {
  const t = useT();
  const toTarget = view.wordsToTarget;
  return (
    <div className="card stack video-coverage" aria-label={t("How much of this video you may understand")}>
      <p>
        <CoverageBadge label={view.label} coverage={view.coverage} languageCode={view.languageCode} />{" "}
        <span className="muted small"><T>Estimate</T></span>
      </p>
      <p className="small">
        <T known={view.knownTokens} total={view.tokenCount} share={percent(view.targetCoverage)}>{"You probably know {known} of {total} words in this video. Around {share} makes spoken video comfortable to follow."}</T>
      </p>
      {toTarget === 0 ? <p className="small"><T>You are already at that level for this video.</T></p> : null}
      {toTarget !== null && toTarget > 0 ? (
        <p className="small"><T n={toTarget}>{toTarget === 1 ? "Learning the {n} most frequent unknown word would get you there." : "Learning the {n} most frequent unknown words would get you there."}</T></p>
      ) : null}
      {toTarget === null ? <p className="small muted"><T>Some words here are not in the dictionary, so we cannot say how many words would be enough.</T></p> : null}
      {view.speechRateWpm !== null ? <p className="small muted"><T v1={Math.round(view.speechRateWpm)}>{"Speaking speed: about {v1} words per minute."}</T></p> : null}
      {view.derivedShare > 0 ? (
        <p className="small muted"><T v1={percent(view.derivedShare)}>{"For {v1} of the words the level is inferred from their characters (marked ≈)."}</T></p>
      ) : null}
      {view.declaredLevel === null ? (
        <p className="small muted">
          <T>Tell us your level in</T> <Link to="/words"><T>My words</T></Link> <T>for a better estimate.</T>
        </p>
      ) : null}
      {view.distribution.length > 0 ? (
        <ul className="level-mix small" aria-label={t("Words by level")}>
          {view.distribution.map((item) => (
            <li key={item.level}>
              <span>{t(levelName(item.level))}</span> <span className="muted">{percent(item.share)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {view.topUnknown.length > 0 ? (
        <>
          <p className="small"><strong><T>Most frequent words you may not know</T></strong></p>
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
