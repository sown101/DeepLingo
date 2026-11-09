import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { AgentSignal, AgentSignalKind } from "../companion/companionModels";
import { T, useT } from "../../i18n/i18n";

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
  const t = useT();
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

  return <>
  <div className="card stack">
    <h2><T>Voice</T></h2>
    <p className="small muted">
      <T>One setting for every conversation with the agent. It lets the agent process your speech briefly, including sending audio to a speech service to score pronunciation. Audio is not stored.</T>
    </p>
    {query.isPending ? <p role="status"><T>Loading agent settings…</T></p> : null}
    {query.isError ? <div role="alert"><p><T>Your agent settings could not be loaded.</T></p>
      <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => void query.refetch()}><T>Retry agent settings</T></button>
    </div> : null}
    {setConsent.isError || removeOne.isError || removeAll.isError
      ? <p className="error small" role="alert"><T>That change could not be saved. Please try again.</T></p> : null}
    {data ? <>
      <div className="row">
        <span>{data.consent.status === "ask" ? <T>You have not decided yet.</T>
          : data.consent.status === "granted" ? <T>Voice processing is on.</T> : <T>Voice processing is off.</T>}</span>
        {data.consent.status === "granted"
          ? <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={busy} onClick={() => setConsent.mutate(false)}><T>Turn off voice processing</T></button>
          : data.consent.status === "revoked"
            ? <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" disabled={busy} onClick={() => setConsent.mutate(true)}><T>Turn on voice processing</T></button>
            : <>
              <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" disabled={busy} onClick={() => setConsent.mutate(true)}><T>Allow voice processing</T></button>
              <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={busy} onClick={() => setConsent.mutate(false)}><T>Not now</T></button>
            </>}
      </div>
    </> : null}
  </div>
  {data ? <div className="card stack">
    <div className="row between"><h2><T>Personalization signals</T></h2>
      {data.signals.length > 0 ? <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={busy} onClick={() => removeAll.mutate()}><T>Delete everything the agent knows</T></button> : null}
    </div>
    {data.signals.length === 0 ? <p className="muted"><T>The agent has not noted anything about you yet.</T></p> : <ul className="signal-chips">
      {data.signals.map((signal: AgentSignal) => <li key={signal.id} className="dl-chip dl-chip--neutral">
        <span title={`${t(KIND_LABEL[signal.kind])} · ${signal.language_code}`}>{t(label(signal.code))}</span>
        <button type="button" className="dl-icon-btn" disabled={busy}
          aria-label={t("Delete signal: {name}", { name: t(label(signal.code)) })} onClick={() => removeOne.mutate(signal.id)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4l5.6 5.6L5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z" /></svg>
        </button>
      </li>)}
    </ul>}
  </div> : null}
  </>;
}
