from uuid import UUID

from app.modules.content.contracts import Concept, LearningObject, TranscriptSegment, VideoTranscript
from app.modules.learning.application.activity_context import GroundingChain
from app.modules.learning.application.quick_review import QuickReviewSnapshot
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.platform.persistence import V3Repository


class LearningSessionRepository(V3Repository):
    table_name = "learning_sessions"

    def get_for_user(self, *, session_id: UUID, user_id: UUID) -> LearningSession | None:
        result = (
            self.table()
            .select("*")
            .eq("id", str(session_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return LearningSession(**rows[0]) if rows else None

    def create_for_user(self, data: dict) -> LearningSession:
        result = self.table().insert(data).execute()
        return LearningSession(**result.data[0])

    def start_or_resume_review_session(
        self,
        *,
        user_id: UUID,
        language_code: str,
        goal: dict,
        max_items: int,
    ) -> tuple[LearningSession, bool]:
        result = (
            self.client.rpc(
                "start_or_resume_review_session",
                {
                    "p_user_id": str(user_id),
                    "p_language_code": language_code,
                    "p_goal": goal,
                    "p_max_items": max_items,
                },
            )
            .execute()
        )
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        session = LearningSession(**row["session"])
        return session, bool(row.get("created"))

    def start_or_resume_video_learning_session(
        self, *, user_id: UUID, library_item_id: UUID, video_id: UUID,
        language_code: str, support_language_code: str, policy_version: str,
        selected: list[dict],
    ) -> tuple[LearningSession, bool]:
        result = self.client.rpc(
            "start_or_resume_video_learning_session",
            {
                "p_user_id": str(user_id),
                "p_library_item_id": str(library_item_id),
                "p_video_id": str(video_id),
                "p_language_code": language_code,
                "p_support_language_code": support_language_code,
                "p_policy_version": policy_version,
                "p_selected": selected,
            },
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return LearningSession(**row["session"]), bool(row["created"])

    def start_or_resume_known_check_session(
        self, *, user_id: UUID, library_item_id: UUID, video_id: UUID, learning_object_id: UUID,
        concept_id: UUID, language_code: str, support_language_code: str, policy_version: str,
        activity_types: list[str],
    ) -> tuple[LearningSession, bool]:
        result = self.client.rpc(
            "start_or_resume_known_check_session",
            {
                "p_user_id": str(user_id),
                "p_library_item_id": str(library_item_id),
                "p_video_id": str(video_id),
                "p_learning_object_id": str(learning_object_id),
                "p_concept_id": str(concept_id),
                "p_language_code": language_code,
                "p_support_language_code": support_language_code,
                "p_policy_version": policy_version,
                "p_activity_types": activity_types,
            },
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return LearningSession(**row["session"]), bool(row["created"])

    def start_or_resume_example_practice_session(
        self, *, user_id: UUID, concept_id: UUID, example_sentence_id: UUID, language_code: str,
        support_language_code: str, policy_version: str, prompt_payload: dict, expected_response_payload: dict,
    ) -> tuple[LearningSession, bool]:
        result = self.client.rpc(
            "start_or_resume_example_practice_session",
            {
                "p_user_id": str(user_id),
                "p_concept_id": str(concept_id),
                "p_example_sentence_id": str(example_sentence_id),
                "p_language_code": language_code,
                "p_support_language_code": support_language_code,
                "p_policy_version": policy_version,
                "p_prompt_payload": prompt_payload,
                "p_expected_response_payload": expected_response_payload,
            },
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return LearningSession(**row["session"]), bool(row["created"])

    def open_quick_review_session(self, *, user_id: UUID, language_code: str) -> LearningSession | None:
        """The batch `start_or_resume_quick_review_session` would resume: the same predicate and order."""
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("language_code", language_code)
            .eq("type", "practice")
            .in_("status", ["planned", "active"])
            .eq("goal->>origin", "quick_review")
            .order("created_at")
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return LearningSession(**rows[0]) if rows else None

    def quick_review_next_snapshot(self, *, user_id: UUID, session_id: UUID) -> QuickReviewSnapshot:
        """The learner's batch, its applied answers and the first open question with its source rows,
        in one round trip (`v3.quick_review_next_snapshot`); the caller rechecks every row."""
        result = self.client.rpc(
            "quick_review_next_snapshot", {"p_user_id": str(user_id), "p_session_id": str(session_id)},
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        row = row or {}
        if not row.get("session"):
            return QuickReviewSnapshot(session=None, activities=[], applied_activity_ids=set())
        activities = [SessionActivity(**item) for item in row.get("activities") or []]
        open_id = row.get("open_activity_id")
        chain = None
        if open_id and row.get("learning_object"):
            listed = next((item for item in activities if str(item.id) == str(open_id)), None)
            if listed is not None:
                chain = GroundingChain(
                    activity=listed,
                    learning_object=LearningObject(**row["learning_object"]),
                    concept=Concept(**row["concept"]) if row.get("concept") else None,
                    transcript_segment=(TranscriptSegment(**row["transcript_segment"])
                                        if row.get("transcript_segment") else None),
                    transcript=VideoTranscript(**row["transcript"]) if row.get("transcript") else None,
                )
        return QuickReviewSnapshot(
            session=LearningSession(**row["session"]), activities=activities,
            applied_activity_ids={UUID(str(item)) for item in row.get("applied_activity_ids") or []},
            open_question=chain,
        )

    def start_or_resume_quick_review_session(
        self, *, user_id: UUID, language_code: str, support_language_code: str, policy_version: str,
        items: list[dict],
    ) -> tuple[LearningSession, bool]:
        """M1 S5: resume the open Quick review batch, or store this one (the database rechecks it)."""
        result = self.client.rpc(
            "start_or_resume_quick_review_session",
            {
                "p_user_id": str(user_id),
                "p_language_code": language_code,
                "p_support_language_code": support_language_code,
                "p_policy_version": policy_version,
                "p_items": items,
            },
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return LearningSession(**row["session"]), bool(row["created"])

    def skip_quick_review_item(self, *, user_id: UUID, session_id: UUID, activity_id: UUID) -> dict:
        """M1 S7d: "Bỏ mục này". LookupError when the session or question is not this learner's."""
        try:
            result = self.client.rpc("skip_quick_review_item", {
                "p_user_id": str(user_id), "p_session_id": str(session_id), "p_activity_id": str(activity_id),
            }).execute()
        except Exception as exc:
            if "quick_review_conflict" in str(exc):
                raise LookupError("Quick review question not found") from exc
            raise
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return row

    def mark_concept_known(self, *, user_id: UUID, session_id: UUID) -> bool:
        result = self.client.rpc(
            "mark_concept_known", {"p_user_id": str(user_id), "p_session_id": str(session_id)},
        ).execute()
        row = result.data
        if isinstance(row, list):
            row = row[0] if row else {}
        return bool((row or {}).get("known"))

    def list_active_review_for_user_language(self, *, user_id: UUID, language_code: str) -> list[LearningSession]:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("language_code", language_code)
            .eq("type", "review")
            .in_("status", ["planned", "active"])
            .order("created_at")
            .execute()
        )
        return [LearningSession(**row) for row in (result.data or [])]

    def list_active_5h_review_for_user_language(
        self,
        *,
        user_id: UUID,
        language_code: str,
        policy_version: str,
    ) -> list[LearningSession]:
        return [
            session
            for session in self.list_active_review_for_user_language(user_id=user_id, language_code=language_code)
            if isinstance(session.goal, dict) and session.goal.get("session_policy_version") == policy_version
        ]

    def update_status_for_user(self, *, session_id: UUID, user_id: UUID, status: str) -> LearningSession | None:
        result = (
            self.table()
            .update({"status": status})
            .eq("id", str(session_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = result.data or []
        return LearningSession(**rows[0]) if rows else None

    def delete_for_user(self, *, session_id: UUID, user_id: UUID) -> None:
        (
            self.table()
            .delete()
            .eq("id", str(session_id))
            .eq("user_id", str(user_id))
            .execute()
        )
