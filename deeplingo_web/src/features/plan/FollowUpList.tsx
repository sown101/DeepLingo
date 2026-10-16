import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContainer } from "../../app/container";
import { localDay, planItemPath, type PlanItem } from "./planModels";

const KIND_LABEL: Record<PlanItem["kind"], string> = {
  review: "Review",
  conversation: "Talk with your companion",
  video_practice: "Practise a video",
  my_words: "My words",
  add_video: "Add a video",
};

/** ADR-021 G4: next steps the companion added to today's plan when a conversation ended. */
export function FollowUpList({ items }: { items: PlanItem[] }) {
  const { plan } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const visible = items.filter((item) => !hidden.has(item.id));
  if (visible.length === 0) return null;

  // Home shows the same items; refresh its plan after a choice.
  const refreshPlan = () => queryClient.invalidateQueries({ queryKey: ["home", "plan", localDay()] });

  async function start(item: PlanItem) {
    setBusy(true);
    try {
      await plan.accept(item.id);
    } catch {
      // Recording the choice is secondary: the learner goes on either way.
    }
    void refreshPlan();
    navigate(planItemPath(item));
  }

  async function later(item: PlanItem) {
    setBusy(true);
    try {
      await plan.dismiss(item.id);
      setHidden((current) => new Set(current).add(item.id));
      void refreshPlan();
    } catch {
      // Keep it on screen; the learner can try again.
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card follow-ups" aria-label="Next steps">
      <h3>Gợi ý tiếp theo</h3>
      <ul className="plan-items">
        {visible.map((item) => (
          <li key={item.id} className="plan-item">
            <div className="plan-item-body">
              <strong>{KIND_LABEL[item.kind]}</strong>
              <span className="muted small">
                About {item.minutes} min{item.video_title ? ` · ${item.video_title}` : ""}
              </span>
              <span className="plan-reason" lang="vi">{item.reason}</span>
            </div>
            <div className="plan-item-actions">
              <button type="button" className="btn small" disabled={busy} onClick={() => void start(item)}>
                Start
              </button>
              <button type="button" className="btn ghost small" disabled={busy}
                aria-label={`Not today: ${KIND_LABEL[item.kind]}`} onClick={() => void later(item)}>
                Not today
              </button>
            </div>
          </li>
        ))}
      </ul>
      <span className="muted small">Also in today's plan on Home.</span>
    </section>
  );
}
