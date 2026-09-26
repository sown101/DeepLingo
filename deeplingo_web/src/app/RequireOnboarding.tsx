import { Navigate, Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "./container";

// Language-profile completeness is server authority; a learner who has not
// completed onboarding is routed there before entering the product shell.
export function RequireOnboarding() {
  const { onboarding } = useContainer();
  const profileQuery = useQuery({
    queryKey: ["language-profile"],
    queryFn: () => onboarding.loadProfile(),
    staleTime: Infinity,
    retry: false,
  });

  if (profileQuery.isPending) {
    return (
      <div className="page-center" role="status">
        <p>Loading your profile…</p>
      </div>
    );
  }
  if (profileQuery.isError) {
    return (
      <div className="page-center">
        <p>We could not load your learner profile.</p>
        <button type="button" className="btn primary" onClick={() => profileQuery.refetch()}>
          Retry
        </button>
      </div>
    );
  }
  if (!profileQuery.data?.is_complete) {
    return <Navigate to="/onboarding" replace />;
  }
  return <Outlet />;
}
