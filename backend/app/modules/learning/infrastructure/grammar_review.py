from uuid import UUID

from app.platform.persistence import V3Repository


class GrammarReviewResults(V3Repository):
    table_name = "learner_grammar_review_results"

    def summary(self, user_id: UUID) -> list[dict]:
        return self.client.schema(self.schema).rpc("grammar_review_summary", {"p_user_id": str(user_id)}).execute().data or []

    def record(self, user_id: UUID, values: dict) -> dict:
        return self.client.schema(self.schema).rpc("record_grammar_review_result", {
            "p_user_id": str(user_id), "p_result": values}).execute().data
