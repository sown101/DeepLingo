import 'package:flutter/widgets.dart';

import '../application/activity_renderer.dart';
import '../domain/activity_execution.dart';
import 'renderers/cloze_activity_renderer.dart';
import 'renderers/dictation_activity_renderer.dart';
import 'renderers/mcq_activity_renderer.dart';
import 'renderers/sentence_build_activity_renderer.dart';
import 'renderers/translation_activity_renderer.dart';
import 'renderers/unknown_activity_renderer.dart';

/// Default composite renderer that routes execution types to their respective renderers.
class CompositeActivityRenderer implements ActivityRenderer {
  const CompositeActivityRenderer({
    this.mcqRenderer = const McqActivityRenderer(),
    this.clozeRenderer = const ClozeActivityRenderer(),
    this.dictationRenderer = const DictationActivityRenderer(),
    this.translationRenderer = const TranslationActivityRenderer(),
    this.sentenceBuildRenderer = const SentenceBuildActivityRenderer(),
    this.unknownRenderer = const UnknownActivityRenderer(),
  });

  final ActivityRenderer mcqRenderer;
  final ActivityRenderer clozeRenderer;
  final ActivityRenderer dictationRenderer;
  final ActivityRenderer translationRenderer;
  final ActivityRenderer sentenceBuildRenderer;
  final ActivityRenderer unknownRenderer;

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    return switch (activity) {
      McqActivity() => mcqRenderer.build(context, activity),
      ClozeActivity() => clozeRenderer.build(context, activity),
      DictationActivity() => dictationRenderer.build(context, activity),
      TranslationActivity() => translationRenderer.build(context, activity),
      SentenceBuildActivity() => sentenceBuildRenderer.build(context, activity),
      _ => unknownRenderer.build(context, activity),
    };
  }
}
