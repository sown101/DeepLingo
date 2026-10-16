import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContainer } from "../../app/container";
import { localDay, planItemPath, type PlanItem, type StudyPlan } from "./planModels";

const KIND_LABEL: Record<PlanItem["kind"], string> = {
  review: "Review",
  conversation: "Talk with your companion",
  video_practice: "Practise a video",
  my_words: "My words",
  add_video: "Add a video",
};

/** Today's plan (ADR-021 G1): a secondary Home panel; its failure never blocks Home. */
export function StudyPlanCard() {
  const { plan } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const day = localDay();
  const key = ["home", "plan", day];
  const query = useQuery({ queryKey: key, queryFn: () => plan.today(day), retry: 1 });

  const replace = (updated: PlanItem) =>
    queryClient.setQueryData<StudyPlan>(key, (current) =>
      current ? { ...current, items: current.items.map((item) => (item.id === updated.id ? updated : item)) } : current,
    );

  const accept = useMutation({
    mutationFn: (item: PlanItem) => plan.accept(item.id),
    onSuccess: replace,
    // Recording the choice is secondary: the learner goes to the activity either way.
    onSettled: (_data, _error, item) => navigate(planItemPath(item)),
  });
  const dismiss = useMutation({ mutationFn: (item: PlanItem) => plan.dismiss(item.id), onSuccess: replace });

  if (query.isLoading) {
    return (
      <section className="plan-card" aria-labelledby="home-plan">
        <h2 id="home-plan">Today's plan</h2>
        <p className="muted small" role="status">Preparing your plan…</p>
      </section>
    );
  }
  if (query.isError || !query.data) {
    return (
      <section className="plan-card" aria-labelledby="home-plan">
        <h2 id="home-plan">Today's plan</h2>
        <p className="muted small">Your plan is unavailable right now.</p>
        <button type="button" className="btn ghost small" onClick={() => query.refetch()}>
          Try again
        </button>
      </section>
    );
  }

  const visible = query.data.items.filter((item) => item.status !== "dismissed");
  return (
    <section className="plan-card" aria-labelledby="home-plan">
      <h2 id="home-plan">Today's plan</h2>
      <p className="plan-intro" lang="vi">{query.data.intro}</p>
      {visible.length === 0 ? (
        <p className="muted small">Nothing left for today. Come back tomorrow.</p>
      ) : (
        <ol className="plan-items">
          {visible.map((item) => (
            <li key={item.id} className={`plan-item${item.status === "accepted" ? " done" : ""}`}>
              <div className="plan-item-body">
                <strong>{KIND_LABEL[item.kind]}</strong>
                <span className="muted small">
                  About {item.minutes} min{item.video_title ? ` · ${item.video_title}` : ""}
                </span>
                <span className="plan-reason" lang="vi">{item.reason}</span>
              </div>
              <div className="plan-item-actions">
                <button type="button" className="btn small" disabled={accept.isPending}
                  onClick={() => accept.mutate(item)}>
                  {item.status === "accepted" ? "Open again" : "Start"}
                </button>
                {item.status === "open" ? (
                  <button type="button" className="btn ghost small" disabled={dismiss.isPending}
                    onClick={() => dismiss.mutate(item)} aria-label={`Not today: ${KIND_LABEL[item.kind]}`}>
                    Not today
                  </button>
                ) : null}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
