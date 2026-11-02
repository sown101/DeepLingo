import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { Icon } from "../../design/Icon";
import { T, useT } from "../../i18n/i18n";
import { NotebookTopicSuggestions } from "../words/NotebookTopicSuggestions";
import "../words/words.css";

export function AgentNotebookTopics({ initialConceptId, onBack }: { initialConceptId: string; onBack: () => void }) {
  const { onboarding } = useContainer();
  const t = useT();
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  return <div className="stack agent-notebook-topics">
    <div className="row"><button type="button" className="dl-icon-btn" onClick={onBack} aria-label={t("Back to conversation")} title={t("Back to conversation")}><Icon name="back" /></button><strong><T>Organise saved words</T></strong></div>
    {profile.isPending ? <p role="status"><T>Loading saved words…</T></p> : profile.isError ? <div role="alert"><p><T>The words could not be loaded.</T></p><button className="btn secondary" onClick={() => void profile.refetch()}><T>Retry</T></button></div> : profile.data.learning_language ? <NotebookTopicSuggestions language={profile.data.learning_language} initialConceptId={initialConceptId} /> : null}
  </div>;
}
