import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import type { MemoryKind, MemoryNote } from "./companionModels";

// What the companion remembers (ADR-018 phase 2). Learner-owned: view, correct (ADR-021 G3), delete, turn off.
const KIND_LABEL: Record<MemoryKind, string> = {
  interest: "Bạn thích",
  recurring_error: "Lỗi hay gặp",
  practised_item: "Từ đã dùng khi nói",
  preference: "Cách bạn muốn được giúp",
  session_summary: "Tóm tắt buổi trò chuyện",
};

export function CompanionMemoryScreen() {
  const { companion } = useContainer();
  const queryClient = useQueryClient();
  const memoryQuery = useQuery({ queryKey: ["companion-memory"], queryFn: () => companion.getMemory(), retry: false });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["companion-memory"] });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => companion.setMemoryEnabled(enabled),
    onSuccess: (memory) => queryClient.setQueryData(["companion-memory"], memory),
  });
  const removeOne = useMutation({ mutationFn: (id: string) => companion.deleteMemoryNote(id), onSettled: refresh });
  const removeAll = useMutation({ mutationFn: () => companion.deleteAllMemory(), onSettled: refresh });
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const edit = useMutation({
    mutationFn: (draft: { id: string; text: string }) => companion.editMemoryNote(draft.id, draft.text),
    onSuccess: () => setEditing(null),
    onSettled: refresh,
  });
  const memory = memoryQuery.data;
  const busy = toggle.isPending || removeOne.isPending || removeAll.isPending || edit.isPending;

  return (
    <div className="page companion-memory">
      <h1>What your companion remembers</h1>
      <p className="muted small">
        Short notes only, never recordings or whole conversations. Notes are deleted after 180 days. They help
        the companion talk with you; they never change your scores or reviews.
      </p>
      {memoryQuery.isLoading ? <p role="status">Loading…</p> : null}
      {memoryQuery.isError || toggle.isError || removeOne.isError || removeAll.isError || edit.isError ? (
        <p className="error" role="alert">Something went wrong. Please try again.</p>
      ) : null}
      {memory ? (
        <>
          <div className="row">
            <span>
              {memory.status === "ask" ? "You have not decided yet." : <>Memory is <strong>{memory.status}</strong>.</>}
            </span>
            {memory.status === "ask" ? (
              <>
                <button type="button" className="btn primary small" disabled={busy} onClick={() => toggle.mutate(true)}>
                  Allow memory
                </button>
                <button type="button" className="btn ghost small" disabled={busy} onClick={() => toggle.mutate(false)}>
                  No thanks
                </button>
              </>
            ) : memory.status === "on" ? (
              <button type="button" className="btn secondary small" disabled={busy}
                onClick={() => toggle.mutate(false)}>
                Turn off and delete everything
              </button>
            ) : (
              <button type="button" className="btn primary small" disabled={busy}
                onClick={() => toggle.mutate(true)}>
                Turn on
              </button>
            )}
          </div>
          {memory.status === "on" && memory.notes.length === 0 ? (
            <p className="muted">Nothing yet. Notes appear after you talk with your companion.</p>
          ) : null}
          {memory.notes.length > 0 ? (
            <>
              <ul className="memory-notes">
                {memory.notes.map((note: MemoryNote) => (
                  <li key={note.id} className="card">
                    <span className="small muted">{KIND_LABEL[note.kind]} · {note.language_code}</span>
                    {editing?.id === note.id ? (
                      <form className="row" onSubmit={(event) => { event.preventDefault(); edit.mutate(editing); }}>
                        <input aria-label="Note text" maxLength={200} value={editing.text}
                          onChange={(event) => setEditing({ id: note.id, text: event.target.value })} />
                        <button type="submit" className="btn primary small" disabled={busy || !editing.text.trim()}>
                          Save
                        </button>
                        <button type="button" className="btn ghost small" onClick={() => setEditing(null)}>
                          Cancel
                        </button>
                      </form>
                    ) : (
                      <span>{note.text}{note.kind === "practised_item" ? ` (×${note.usage_count})` : ""}</span>
                    )}
                    {note.kind !== "practised_item" && note.usage_count > 1 ? (
                      <span className="small muted">Noticed {note.usage_count} times</span>
                    ) : null}
                    {note.example_quote ? <span className="small muted">“{note.example_quote}”</span> : null}
                    <div className="row">
                      {note.kind !== "practised_item" && editing?.id !== note.id ? (
                        <button type="button" className="btn ghost small" disabled={busy}
                          aria-label={`Edit note: ${note.text}`} onClick={() => setEditing({ id: note.id, text: note.text })}>
                          Edit
                        </button>
                      ) : null}
                      <button type="button" className="btn ghost small" disabled={busy}
                        aria-label={`Delete note: ${note.text}`} onClick={() => removeOne.mutate(note.id)}>
                        Delete
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <button type="button" className="btn secondary small" disabled={busy} onClick={() => removeAll.mutate()}>
                Delete all notes
              </button>
            </>
          ) : null}
        </>
      ) : null}
      <p><Link to="/companion?entry=home">Back to your companion</Link></p>
    </div>
  );
}
