import { useEffect, useRef, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";
import "../words/notebook-base.css";
import "./study.css";

export function useEscape(onEscape: () => void, active = true) {
  const latest = useRef(onEscape);
  latest.current = onEscape;
  useEffect(() => {
    if (!active) return;
    const listener = (event: globalThis.KeyboardEvent) => { if (event.key === "Escape") latest.current(); };
    document.addEventListener("keydown", listener);
    return () => document.removeEventListener("keydown", listener);
  }, [active]);
}

/** A modal over the page: Escape or the scrim closes it, Tab stays inside and focus returns when it closes. */
export function StudyDialog({ label, className = "", onClose, children }: {
  label: string; className?: string; onClose: () => void; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEscape(onClose);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    box.current?.focus();
    return () => before?.focus?.();
  }, []);
  function keepFocus(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Tab" || !box.current) return;
    const items = [...box.current.querySelectorAll<HTMLElement>("button:not(:disabled),input,textarea,a[href]")];
    if (items.length === 0) return;
    const first = items[0], last = items[items.length - 1], current = document.activeElement;
    if (event.shiftKey && (current === first || current === box.current)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && current === last) { event.preventDefault(); first.focus(); }
  }
  const onScrim = (event: MouseEvent<HTMLDivElement>) => { if (event.target === event.currentTarget) onClose(); };
  return (
    <div className="nb-scrim nb-in" onClick={onScrim}>
      <div ref={box} className={`nb-modal ${className}`} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} onKeyDown={keepFocus}>
        {children}
      </div>
    </div>
  );
}
