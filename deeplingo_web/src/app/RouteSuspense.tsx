import { Suspense, type ReactNode } from "react";

// Loading state for lazy-loaded route chunks. Never fabricates learner
// state; route guards (RequireAuth / RequireOnboarding) resolve before the
// lazy route content mounts.
export function RouteLoading() {
  return (
    <div className="page-center" role="status">
      <p>Loading…</p>
    </div>
  );
}

export function RouteSuspense({ children }: { children: ReactNode }) {
  return <Suspense fallback={<RouteLoading />}>{children}</Suspense>;
}
