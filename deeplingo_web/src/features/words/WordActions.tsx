import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { SaveWordRequest } from "./wordsApi";
import { aboveLevelNotice, type AboveLevelNotice } from "./wordsModels";

// "Add to my words" and, for a prepared occurrence, "I know this" (ADR-020). Saving sends
// selectors only; "I know this" opens a short check that the server grades. A word above the
// learner's declared level asks for one confirmation before it is added (L1a).
export function WordActions({
  save,
  knownCheckPath,
}: {
  save: SaveWordRequest;
  knownCheckPath?: string;
}) {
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

  return (
    <div className="word-actions stack">
      <div className="row">
        <button
          type="button"
          className="btn secondary"
          onClick={() => mutation.mutate(false)}
          disabled={mutation.isPending || saved !== undefined}
        >
          {saved ? (saved.list === "known" ? "Already known" : "Saved to my words") : mutation.isPending ? "Saving…" : "Add to my words"}
        </button>
        {knownCheckPath ? (
          <Link className="btn ghost" to={knownCheckPath}>
            I know this
          </Link>
        ) : null}
      </div>
      {knownCheckPath ? (
        <p className="small muted">“I know this” starts a short check. Get every answer right and the word leaves new practice.</p>
      ) : null}
      {notice ? (
        <div role="alert" className="above-level-confirm stack">
          <p className="small">
            This word is {notice.level ?? "above"} level
            {notice.declaredLevel ? `, higher than the ${notice.declaredLevel} you set` : ""}. It may be hard for now.
          </p>
          <p className="row">
            <button type="button" className="btn secondary small" disabled={mutation.isPending}
                    onClick={() => mutation.mutate(true)}>
              Add anyway
            </button>
            <button type="button" className="btn ghost small" onClick={() => setNotice(null)}>Cancel</button>
          </p>
        </div>
      ) : null}
      {mutation.isError && !notice ? <p className="error" role="alert">{saveError(mutation.error)}</p> : null}
    </div>
  );
}

function saveError(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) return "This word has no dictionary meaning to save yet.";
  return "This word could not be saved. Please try again.";
}
