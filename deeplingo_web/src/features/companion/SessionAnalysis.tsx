import { useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { parseSessionAnalysis, type AnalysisReference } from "./sessionAnalysisModels";

export function SessionAnalysis({ analysis }: { analysis: AnalysisReference }) {
  const { client } = useContainer();
  const cache = useQueryClient();
  const started = useRef(Date.now());
  const query = useQuery({
    queryKey: ["speaking-analysis", analysis.session_id],
    queryFn: async () => parseSessionAnalysis(await client.get<unknown>(`/learner/me/speaking-sessions/${analysis.session_id}`)),
    enabled: analysis.status !== "unavailable",
    retry: 1,
    refetchInterval: (q) => ["queued", "processing", "projecting"].includes(q.state.data?.status ?? analysis.status)
      && Date.now() - started.current < 15 * 60_000 ? 1000 : false,
  });
  const view = query.data, status = view?.status ?? analysis.status;
  useEffect(() => {
    if (view?.status === "completed") {
      void cache.invalidateQueries({ queryKey: ["my-words"] });
      void cache.invalidateQueries({ queryKey: ["video-coverage"] });
    }
  }, [cache, view]);
  return <section className="stack" aria-label="Speaking practice update">
    <h2>Speaking practice update</h2>
    {query.isError ? <div role="alert"><p>Your speaking update could not be loaded.</p>
      <button className="btn secondary" onClick={() => void query.refetch()}>Retry</button></div>
      : status === "queued" || status === "processing" || status === "projecting" ? <p role="status">Reviewing how you used your selected words…</p>
      : status === "completed" ? view && view.events.length > 0 ? <ul>{view.events.map((event) =>
        <li key={event.concept_id}><strong>{event.text}</strong> · {event.kind === "framed_use" ? "Used with support" : "Used independently"}</li>)}
        </ul> : <p>No reliable word use was confirmed in this session.</p>
      : <p>Your speaking update could not be completed. You can continue practising.</p>}
  </section>;
}
