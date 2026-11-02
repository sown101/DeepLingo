import { useContext, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useInRouterContext, useLocation } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { SaveWordRequest } from "./wordsApi";
import { aboveLevelNotice, type AboveLevelNotice } from "./wordsModels";
import { AgentPanelContext } from "../../app/AgentPanelContext";
import { T, tr } from "../../i18n/i18n";

// "Add to my words" and, for a prepared occurrence, "I know this". Saving sends
// selectors only; "I know this" opens a short check that the server grades. A word above the
// learner's declared level asks for one confirmation before it is added (L1a).
export function WordActions({
  save,
  knownCheckPath,
}: {
  save: SaveWordRequest;
  knownCheckPath?: string;
}) {
  const agent = useContext(AgentPanelContext);
  const inRouter = useInRouterContext();
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<AboveLevelNotice | null>(null);
  const mutation = useMutation({
    mutationFn: (acknowledged: boolean) => words.save(acknowledged ? { ...save, acknowledge_above_level: true } : save),
    onSuccess: () => {
      setNotice(null);
      return queryClient.invalidateQueries({ queryKey: ["my-words"] });
    },
    onError: (error) => setNotice(aboveLevelNotice(error)),
  });
  const saved = mutation.data;
  const videoPath = save.source !== "dictionary" ? `/library/videos/${save.library_item_id}/watch` : null;

  return (
    <div className="word-actions stack">
      <div className="row">
        <button
          type="button"
          className="btn secondary"
          onClick={() => mutation.mutate(false)}
          disabled={mutation.isPending || saved !== undefined}
        >
          {saved ? (saved.list === "known" ? <T>Already known</T> : <T>Saved to my words</T>) : mutation.isPending ? <T>Saving…</T> : <T>Add to my words</T>}
        </button>
        {knownCheckPath ? (
          <Link className="btn ghost" to={knownCheckPath}>
            <T>I know this</T>
          </Link>
        ) : null}
      </div>
      {saved && videoPath && inRouter ? <SavedVideoLink to={videoPath} /> : null}
      {saved && agent?.openTopics ? <button type="button" className="btn secondary small" onClick={() => agent.openTopics?.(saved.conceptId)}><T>Organise with Tata</T></button> : null}
      {notice ? (
        <div role="alert" className="above-level-confirm stack">
          <p className="small">
            {notice.level ? <T level={notice.level}>{"This word is {level} level"}</T> : <T>This word is above level</T>}
            {notice.declaredLevel ? <T declared={notice.declaredLevel}>{", higher than the {declared} you set"}</T> : ""}<T>. It may be hard for now.</T>
          </p>
          <p className="row">
            <button type="button" className="btn secondary small" disabled={mutation.isPending}
                    onClick={() => mutation.mutate(true)}>
              <T>Add anyway</T>
            </button>
            <button type="button" className="btn ghost small" onClick={() => setNotice(null)}><T>Cancel</T></button>
          </p>
        </div>
      ) : null}
      {mutation.isError && !notice ? <p className="error" role="alert">{saveError(mutation.error)}</p> : null}
    </div>
  );
}

function SavedVideoLink({ to }: { to: string }) {
  const location = useLocation();
  return location.pathname === to ? null : <Link className="btn secondary" to={to}><T>Watch this video</T></Link>;
}

function saveError(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) return tr("This word has no dictionary meaning to save yet.");
  return tr("This word could not be saved. Please try again.");
}
