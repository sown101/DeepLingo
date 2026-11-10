import { useId, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Icon } from "../../design/notebookIcons";
import { useT } from "../../i18n/i18n";
import { useModalDialog } from "../../lib/modalA11y";

export function ShelfDialog({ title, size = "tiny", closeButton = false, onClose, children }: {
  title: string; size?: "tiny" | "narrow"; closeButton?: boolean; onClose: () => void; children: ReactNode;
}) {
  const t = useT();
  const dialog = useModalDialog<HTMLDivElement>(onClose);
  const titleId = useId();
  return createPortal(
    <div className="nb-scrim nb-in shelf-portal" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div ref={dialog} className={`nb-modal ${size}`} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}>
        <div className="nb-m-head">
          <span id={titleId}>{title}</span>
          {closeButton ? <button type="button" aria-label={t("Close")} onClick={onClose}><Icon name="close" /></button> : null}
        </div>
        {children}
      </div>
    </div>, document.body);
}
