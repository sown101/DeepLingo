import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { CRITERIA, parseSessionEvaluation, type Criterion, type CriterionResult, type EvaluationReference } from "./sessionEvaluationModels";
import { T, useT } from "../../i18n/i18n";

const LABEL: Record<Criterion, string> = {
  pronunciation: "Pronunciation", fluency: "Fluency", grammar: "Grammar", vocabulary: "Vocabulary",
  interaction: "Interaction", independence: "Independence",
};

/** The session's scores by criteria, polled until the server has judged it (a few seconds). */
export function SessionEvaluation({ evaluation }: { evaluation: EvaluationReference }) {
  const t = useT();
  const { client } = useContainer();
  const started = useRef(Date.now());
  const query = useQuery({
    queryKey: ["speaking-evaluation", evaluation.session_id],
    queryFn: async () => parseSessionEvaluation(await client.get<unknown>(`/learner/me/speaking-evaluations/${evaluation.session_id}`)),
    enabled: evaluation.status === "pending",
    retry: 1,
    refetchInterval: (q) => (q.state.data?.status ?? evaluation.status) === "pending"
      && Date.now() - started.current < 5 * 60_000 ? 1500 : false,
  });
  if (evaluation.status === "unavailable") return null;
  const view = query.data, status = view?.status ?? evaluation.status;
  return <section className="card stack" aria-label={t("Session evaluation")}>
    <strong><T>Session evaluation</T></strong>
    {status === "too_short" ? <p className="small muted"><T>This session was too short to evaluate (at least 4 turns or 1 minute of speaking).</T></p>
      : query.isError ? <div role="alert"><p><T>The evaluation could not be loaded.</T></p>
        <button className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => void query.refetch()}><T>Retry</T></button></div>
      : status === "pending" ? <p role="status" className="small muted"><T>Evaluating your session…</T></p>
      : status === "completed" && view?.criteria ? <>
        {view.summary ? <p>{view.summary}</p> : null}
        <ul className="evaluation-criteria">
          {CRITERIA.map((name) => <CriterionRow key={name} name={name} result={view.criteria![name]} />)}
        </ul>
        {view.next_step ? <p><T v1={view.next_step}>{"Practise next: {v1}"}</T></p> : null}
      </>
      : <p className="small muted"><T>This session could not be evaluated. You can continue practising.</T></p>}
  </section>;
}

function CriterionRow({ name, result }: { name: Criterion; result: CriterionResult | null }) {
  const t = useT();
  const label = t(LABEL[name]);
  return <li className="evaluation-criterion">
    <span className="evaluation-criterion__name">{label}</span>
    {result ? <>
      <meter min={1} max={5} value={result.score} aria-label={t("{v1}: {n} out of 5", { v1: label, n: result.score })} />
      <span className="evaluation-criterion__score">{result.score}/5</span>
      <span className="evaluation-criterion__note small muted">{result.comment ?? measuredNote(name, result.value, t)}</span>
    </> : <span className="evaluation-criterion__note small muted"><T>Not enough data in this session</T></span>}
  </li>;
}

function measuredNote(name: Criterion, value: number | undefined, t: ReturnType<typeof useT>): string | null {
  if (value === undefined) return null;
  return name === "independence" ? t("{n} help cards per turn", { n: value }) : t("Average score {n}/100", { n: value });
}
