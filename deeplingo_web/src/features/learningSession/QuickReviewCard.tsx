import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";

// M1 S5: Quick review entry. Counts come from the server; the batch is built there too.
export function QuickReviewCard() {
  const { learningSession } = useContainer();
  const query = useQuery({
    queryKey: ["home", "quick-review"],
    queryFn: () => learningSession.previewQuickReview(),
    retry: false,
  });
  const preview = query.data;
  const total = preview ? preview.due_count + preview.new_count : 0;
  const text = !preview
    ? query.isError
      ? "Quick review status is unavailable."
      : "Checking your words…"
    : total === 0
      ? "Nothing to review right now. Save words while you watch to practise them here."
      : `${preview.due_count} due · ${preview.new_count} new`;

  return (
    <section className="card quick-review-card" aria-labelledby="quick-review-title">
      <div className="row between">
        <div className="stack tight">
          <h2 id="quick-review-title">Quick review</h2>
          <p className="muted small" role="status">{text}</p>
        </div>
        {preview && total > 0 ? (
          <Link className="btn primary" to="/review/quick">
            Start
          </Link>
        ) : null}
      </div>
    </section>
  );
}
