import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { useT } from "../../i18n/i18n";
import { Icon } from "../../design/Icon";
import { GrammarReview } from "./GrammarReview";
import { QuickReviewScreen } from "./QuickReviewScreen";

// Keep word Review intact so its cloze/recognition controls evolve independently.
export function ReviewScreen() {
  const t = useT();
  const [params] = useSearchParams();
  const { onboarding } = useContainer();
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  function modeLink(mode: string) {
    const next = new URLSearchParams(params);
    next.set("mode", mode);
    return `?${next.toString()}`;
  }
  if (params.get("mode") !== "grammar") return <div className="stack review-workspace">
    <Link className="small review-grammar-link" to={modeLink("grammar")}>{t("Grammar review")}</Link>
    <QuickReviewScreen />
  </div>;
  const scope = `${profile.data?.learning_language}:${profile.data?.support_language}`;
  return <section className="stack session-screen review-screen">
    <div className="page-head grammar-page-head"><Link className="dl-icon-btn" to={modeLink("review")} aria-label={t("Vocabulary review")} title={t("Vocabulary review")}><Icon name="back" /></Link><h1>{t("Grammar review")}</h1></div>
    <GrammarReview key={scope} scope={scope} />
  </section>;
}
