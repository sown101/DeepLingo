"""What the typed channel and the Live channel share (audit E10).

Both channels read the same learner facts, offer the agent the same tools, build the same learner context and
check the same voice consent. Each channel keeps its own lifecycle: typed chat runs one request per turn and
saves its state between turns; Live keeps one connection open and runs its relays in one task.
"""
from __future__ import annotations

import logging
from uuid import UUID

from app.modules.learning.application.agent.context import ContextBuilder, LearnerContext
from app.modules.learning.application.agent.session import AgentSession
from app.modules.learning.application.agent.setup import ConversationSetup
from app.modules.learning.application.agent.tools import ToolRegistry

logger = logging.getLogger(__name__)


class ChannelBase:
    setup: ConversationSetup
    consent = None  # VoiceConsent: has the learner allowed voice processing; None = never
    learning_log = None  # the learning log (activity module); None = not recording
    memory = None  # AgentMemory: what the agent remembers across conversations
    plan = None  # TodayPlanEditor: edits today's tasks for the agent
    video_regions = None  # VideoRegionChecker: checks a video part the agent wants to open
    tasks = None  # (user, day) -> today's plan items as JSON-ready dicts; None when not wired
    transcripts = None  # kept speech transcripts; None when not wired

    @property
    def facts(self):
        return self._facts

    @facts.setter
    def facts(self, value) -> None:
        self._facts = value
        self.context_builder = ContextBuilder(value, memory=self.memory)

    @property
    def tools(self) -> ToolRegistry:
        return ToolRegistry(facts=self.facts, word_lookup=self.setup.word_lookup,
                            tasks=self.tasks, learning_log=self.learning_log, memory=self.memory,
                            plan=self.plan, video_regions=self.video_regions, transcripts=self.transcripts)

    def _consent_given(self, user_id: UUID) -> bool:
        """No answer is not a yes."""
        if self.consent is None:
            return False
        try:
            return self.consent.has_consent(user_id) is True
        except Exception as exc:
            logger.warning("voice consent unavailable error=%s", type(exc).__name__)
            return False

    def _learner_context(self, session: AgentSession, *, include_memory: bool = True) -> LearnerContext:
        """What the agent knows about the learner (ContextBuilder caches it briefly)."""
        ticket = session.ticket
        return self.context_builder.build(session.user.id, ticket.language_code, ticket.support_language_code,
                                          region_id=ticket.region_id, include_memory=include_memory)

    def _lesson_menu(self, session: AgentSession):
        """The approved grammar points the agent may name; raises when the facts cannot be read."""
        ticket = session.ticket
        return self.facts.grammar_menu(session.user.id, ticket.language_code, ticket.support_language_code)
