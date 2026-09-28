import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// Modal Concept sheet. Semantics: focus moves into the dialog on open, Tab
// cycles inside it while open, Escape closes, and focus returns to the
// element that opened it. The sheet never mutates learner state.
export function ConceptSheet({
  libraryItemId,
  learningObjectId,
  onClose,
}: {
  libraryItemId: string;
  learningObjectId: string;
  onClose: () => void;
}) {
  const { playback } = useContainer();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);

  const conceptQuery = useQuery({
    queryKey: ["concept", libraryItemId, learningObjectId],
    queryFn: () => playback.getConcept(libraryItemId, learningObjectId),
    retry: false,
  });

  // Focus lifecycle: remember the opener, focus the dialog, restore on close.
  useEffect(() => {
    restoreFocusRef.current = document.activeElement as HTMLElement | null;
    const dialog = dialogRef.current;
    dialog?.focus();
    return () => {
      restoreFocusRef.current?.focus();
    };
  }, []);

  // Keyboard semantics: Escape closes; Tab cycles inside the dialog.
  useEffect(() => {
    function handleKeydown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (el) => el.offsetParent !== null || el === document.activeElement,
      );
      if (focusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !dialog.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !dialog.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", handleKeydown, true);
    return () => document.removeEventListener("keydown", handleKeydown, true);
  }, [onClose]);

  return (
    <div className="dialog-backdrop">
      <div
        ref={dialogRef}
        className="card dialog concept-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="concept-sheet-title"
        tabIndex={-1}
      >
        <div className="row between">
          <h2 id="concept-sheet-title">Concept</h2>
          <button type="button" className="btn ghost" onClick={onClose} aria-label="Close">
            Close
          </button>
        </div>

        {conceptQuery.isLoading ? <p role="status">Loading concept…</p> : null}

        {conceptQuery.isError ? (
          <div>
            <p className="error" role="alert">
              This concept could not be loaded. Please try again.
            </p>
            <button type="button" className="btn secondary" onClick={() => conceptQuery.refetch()}>
              Retry
            </button>
          </div>
        ) : null}

        {conceptQuery.data ? (
          <dl className="concept-details">
            <dt>Expression</dt>
            <dd className="expression">{conceptQuery.data.expression}</dd>
            <dt>Meaning in context</dt>
            <dd>{conceptQuery.data.contextual_meaning}</dd>
            <dt>Source sentence</dt>
            <dd className="muted">{conceptQuery.data.source_segment_text}</dd>
            {conceptQuery.data.explanation ? (
              <>
                <dt>Explanation</dt>
                <dd>{conceptQuery.data.explanation}</dd>
              </>
            ) : null}
          </dl>
        ) : null}
      </div>
    </div>
  );
}
