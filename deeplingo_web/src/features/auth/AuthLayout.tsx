import type { ReactNode } from "react";
import { T } from "../../i18n/i18n";

/**
 * Two-panel layout for signed-out and setup screens: a brand panel and the
 * form panel. Stacks to one column on narrow viewports.
 */
export function AuthLayout({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className="auth-layout">
      <aside className="auth-brand" aria-hidden="true">
        <div className="auth-brand-logo">
          <span className="brand-mark light" />
          DeepLingo
        </div>
        <div className="auth-brand-copy">
          <p className="auth-brand-title"><T>Learn from the videos you already love.</T></p>
          <p className="auth-brand-text">
            <T>Every word you practise comes from a real moment you watched — then you get to use it.</T>
          </p>
        </div>
        <span className="auth-brand-wave one" />
        <span className="auth-brand-wave two" />
      </aside>
      <div className="auth-panel">
        <div className={wide ? "auth-panel-inner wide" : "auth-panel-inner"}>{children}</div>
      </div>
    </div>
  );
}
