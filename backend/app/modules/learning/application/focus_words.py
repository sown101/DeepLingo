"""The agent chooses the words to practise (PRD FR-3.1).

From the words that are due for review it takes those of one topic (one of the learner's notebooks) so
practice stays coherent: at most twelve, most overdue first. The learner may change the topic to another
of their own notebooks; they never pick words one by one.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.modules.learning.application.learned_items import LearnedItem
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import MAX_ITEMS

GENERAL_TOPIC = "Words you are reviewing today"
_DUE_READ = 500
_MAX_NOTEBOOKS = 50


@dataclass(frozen=True)
class FocusChoice:
    title: str
    topic_id: UUID | None
    items: list[LearnedItem]


class FocusWordChooser:
    def __init__(self, *, due, groups, group_items, targets, catalog):
        self.due, self.groups, self.group_items = due, groups, group_items
        self.targets, self.catalog = targets, catalog

    def choose(self, user_id: UUID, *, language_code: str, support_language_code: str,
               topic_id: UUID | None = None) -> FocusChoice | None:
        rows = [row for row in self.targets.list_for_user(user_id, language_code=language_code)
                if row.get("status") in {"active", "backlog"}]
        concept_of = {str(row["id"]): str(row["concept_id"]) for row in rows}
        saved = set(concept_of.values())
        saved -= {str(item) for item in self.catalog.known.concept_ids_for(
            user_id, [UUID(value) for value in saved])} if saved else set()
        # Due order is kept: the most overdue word first.
        due = [value for value in dict.fromkeys(self.due.due_concept_ids(user_id, limit=_DUE_READ)) if value in saved]
        notebooks = {str(group["id"]): group for group in
                     self.groups.list_for_user(user_id, language_code=language_code)[:_MAX_NOTEBOOKS]}
        if topic_id is not None and str(topic_id) not in notebooks:
            raise SpeakingPracticeError("not_found", "companion_topic_not_found", "That topic was not found.")
        if not due:
            return None
        members = {group_id: {concept_of[str(saved_id)] for saved_id in self.group_items.saved_ids(UUID(group_id))
                              if str(saved_id) in concept_of} for group_id in notebooks}
        due_in = {group_id: [value for value in due if value in concept_ids]
                  for group_id, concept_ids in members.items()}
        chosen = str(topic_id) if topic_id is not None and due_in.get(str(topic_id)) else None
        if chosen is None and topic_id is None:
            best = max(due_in, key=lambda group_id: (len(due_in[group_id]), notebooks[group_id].get("name", "")),
                       default=None)
            chosen = best if best is not None and due_in[best] else None
        words = (due_in[chosen] if chosen else due)[:MAX_ITEMS]
        items = self.catalog.select(user_id, [UUID(value) for value in words], language_code=language_code,
                                    support_language_code=support_language_code)
        title = str(notebooks[chosen].get("name") or GENERAL_TOPIC) if chosen else GENERAL_TOPIC
        return FocusChoice(title=title, topic_id=UUID(chosen) if chosen else None, items=items)
