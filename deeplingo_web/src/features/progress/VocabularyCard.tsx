import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { roughly } from "../coverage/coverageModels";

// How much of the vocabulary in the learner's own videos they probably know. An estimate from the transcripts, the
// dictionary and the learner's words; shown only when the server has one, never as a guess.
export function VocabularyCard({ language }: { language: string }) {
  const { coverage } = useContainer();
  const t = useT();
  const estimates = useQuery({ queryKey: ["vocabulary-estimate"], queryFn: () => coverage.vocabulary(), retry: false, staleTime: 60_000 });
  const estimate = estimates.data?.find(item => item.languageCode === language);
  if (!estimate || estimate.libraryWords === 0) return null;
  return <section className="card stack progress-vocabulary" aria-labelledby="vocabulary-title">
    <div className="row between"><h2 id="vocabulary-title"><T>Vocabulary in your videos</T></h2><span className="badge muted small"><T>Estimate</T></span></div>
    <strong><T n={roughly(estimate.knownWords).toLocaleString(t("en-US"))}>{"About {n} words"}</T></strong>
    <span className="ratio-bar" aria-hidden="true"><i style={{ width: `${estimate.knownWords / estimate.libraryWords * 100}%` }} /></span>
    <p className="small muted"><T known={estimate.knownWords} total={estimate.libraryWords} videos={estimate.videos}>{"You may know {known} of the {total} different words in your {videos} videos. Only an estimate."}</T></p>
  </section>;
}
