/// Selectors only. Ownership, roles and conversation context are resolved by the server.
class AgentContext {
  const AgentContext({
    this.segmentId,
    this.scenarioId,
    this.swapRoles = false,
    this.topicId,
  });
  final String? segmentId, scenarioId, topicId;
  final bool swapRoles;
  Map<String, Object?> toJson() => {
    if (segmentId != null) 'segment_id': segmentId,
    if (topicId != null) 'topic_id': topicId,
    if (scenarioId != null) ...{
      'scenario_id': scenarioId,
      'swap_roles': swapRoles,
    },
  };
}
