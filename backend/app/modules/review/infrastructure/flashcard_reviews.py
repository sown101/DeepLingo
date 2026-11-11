from uuid import UUID


class FlashcardReviewRepository:
    def __init__(self, client):
        self.client = client.schema("v3")

    def context(self, user_id: UUID, concept_id: UUID) -> dict | None:
        data = self.client.rpc("flashcard_review_context", {
            "p_user_id": str(user_id), "p_concept_id": str(concept_id),
        }).execute().data
        if data is not None and not isinstance(data, dict):
            raise RuntimeError("Invalid flashcard review context")
        return data

    def commit(self, user_id: UUID, concept_id: UUID, transition: dict) -> str:
        return self.client.rpc("commit_flashcard_review", {
            "p_user_id": str(user_id), "p_concept_id": str(concept_id), "p_transition": transition,
        }).execute().data
