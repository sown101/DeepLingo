import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { SaveWordRequest } from "./wordsApi";

// "Add to my words" and, for a prepared occurrence, "I know this" (ADR-020). Saving sends
// selectors only; "I know this" opens a short check that the server grades.
export function WordActions({
  save,
  knownCheckPath,
}: {
  save: SaveWordRequest;
  knownCheckPath?: string;
}) {
  const { words } = useContainer();
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => words.save(save),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["my-words"] }),
  });
  const saved = mutation.data;

  return (
    <div className="word-actions stack">
      <div className="row">
        <button
          type="button"
          className="btn secondary"
          onClick={() => mutation.mutate()}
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
      {mutation.isError ? <p className="error" role="alert">{saveError(mutation.error)}</p> : null}
    </div>
  );
}

function saveError(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) return "This word has no dictionary meaning to save yet.";
  return "This word could not be saved. Please try again.";
}
