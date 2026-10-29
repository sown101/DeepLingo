import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { AgentSignal, AgentSignalKind } from "../companion/companionModels";

// The agent's one voice consent and what it has noted about the learner: closed labels only,
// never quotes or transcripts. The learner can look and delete at any time, even after revoking.
const KIND_LABEL: Record<AgentSignalKind, string> = {
  topic: "Interest",
  goal: "Goal",
  error_type: "Often mixed up",
  pace: "Speaking pace",
  turn_length: "Turn length",
};

function label(code: string) {
  const words = code.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function AgentPrivacyCard() {
  const { companion } = useContainer();
  const queryClient = useQueryClient();
  const key = ["agent-privacy"];
  const query = useQuery({
    queryKey: key,
    queryFn: async () => {
      const [consent, signals] = await Promise.all([companion.getAgentConsent(), companion.getAgentSignals()]);
      return { consent, signals };
    },
    retry: false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: key });
  const setConsent = useMutation({ mutationFn: (granted: boolean) => companion.setAgentConsent(granted), onSettled: refresh });
  const removeOne = useMutation({ mutationFn: (id: string) => companion.deleteAgentSignal(id), onSettled: refresh });
  const removeAll = useMutation({ mutationFn: () => companion.deleteAllAgentSignals(), onSettled: refresh });
  const busy = setConsent.isPending || removeOne.isPending || removeAll.isPending;
  const data = query.data;

  return <div className="card stack">
    <h2>Voice and personalization</h2>
    <p className="small muted">
      One setting for every conversation with the agent. It lets the agent process your speech briefly, including
      sending audio to a speech service to score pronunciation. Audio is not stored.
    </p>
    {query.isPending ? <p role="status">Loading agent settings…</p> : null}
    {query.isError ? <div role="alert"><p>Your agent settings could not be loaded.</p>
      <button type="button" className="btn secondary small" onClick={() => void query.refetch()}>Retry agent settings</button>
    </div> : null}
    {setConsent.isError || removeOne.isError || removeAll.isError
      ? <p className="error small" role="alert">That change could not be saved. Please try again.</p> : null}
    {data ? <>
      <div className="row">
        <span>{data.consent.status === "ask" ? "You have not decided yet."
          : data.consent.status === "granted" ? "Voice processing is on." : "Voice processing is off."}</span>
        {data.consent.status === "granted"
          ? <button type="button" className="btn secondary small" disabled={busy} onClick={() => setConsent.mutate(false)}>Turn off voice processing</button>
          : data.consent.status === "revoked"
            ? <button type="button" className="btn primary small" disabled={busy} onClick={() => setConsent.mutate(true)}>Turn on voice processing</button>
            : <>
              <button type="button" className="btn primary small" disabled={busy} onClick={() => setConsent.mutate(true)}>Allow voice processing</button>
              <button type="button" className="btn ghost small" disabled={busy} onClick={() => setConsent.mutate(false)}>Not now</button>
            </>}
      </div>
      <h3>What the agent knows about you</h3>
      {data.signals.length === 0 ? <p className="muted">The agent has not noted anything about you yet.</p> : <>
        <ul className="memory-notes">
          {data.signals.map((signal: AgentSignal) => <li key={signal.id} className="card">
            <span className="small muted">{KIND_LABEL[signal.kind]} · {signal.language_code}</span>
            <span>{label(signal.code)}</span>
            <div className="row">
              <button type="button" className="btn ghost small" disabled={busy}
                aria-label={`Delete signal: ${label(signal.code)}`} onClick={() => removeOne.mutate(signal.id)}>Delete</button>
            </div>
          </li>)}
        </ul>
        <button type="button" className="btn secondary small" disabled={busy} onClick={() => removeAll.mutate()}>Delete everything the agent knows</button>
      </>}
    </> : null}
  </div>;
}
