import '../../../../core/errors/app_failure.dart';

/// Learner-visible execution fields only; server authority is never decoded.
sealed class ActivityExecution {
  const ActivityExecution(this.sessionActivityId, this.languageCode);

  final String sessionActivityId;
  final String languageCode;

  static ActivityExecution fromResultJson(Map<String, dynamic> result) {
    if (result['status'] != 'ready' || result['activity'] is! Map) {
      throw const ActivityUnavailable();
    }
    final activity = Map<String, dynamic>.from(result['activity'] as Map);
    final id = activity['session_activity_id']?.toString() ?? '';
    final language = activity['language_code']?.toString() ?? '';
    final type = activity['activity_type']?.toString() ?? '';
    if (id.isEmpty || language.isEmpty) throw const ActivityUnavailable();
    if (activity['execution'] is! Map) {
      return UnknownActivity(id, language, type);
    }
    final execution = Map<String, dynamic>.from(activity['execution'] as Map);
    switch (type) {
      case 'mcq':
        final question = execution['question'];
        final options = execution['options'];
        if (question is String &&
            options is List &&
            options.length == 4 &&
            options.every((option) => option is String)) {
          return McqActivity(
            id,
            language,
            question,
            List<String>.from(options),
          );
        }
        break;
      case 'cloze':
        final text = execution['cloze_text'];
        if (text is String && text.isNotEmpty) {
          return ClozeActivity(id, language, text);
        }
        break;
      case 'dictation':
        final audio = execution['audio'];
        if (audio is Map &&
            audio['kind'] == 'source_media_window' &&
            audio['provider'] is String &&
            audio['external_video_id'] is String &&
            audio['start_ms'] is int &&
            audio['end_ms'] is int &&
            (audio['end_ms'] as int) > (audio['start_ms'] as int)) {
          return DictationActivity(
            id,
            language,
            prompt: execution['prompt'] is String
                ? execution['prompt'] as String
                : 'Type what you hear.',
            audio: SourceMediaWindow(
              provider: audio['provider'] as String,
              externalVideoId: audio['external_video_id'] as String,
              startMs: audio['start_ms'] as int,
              endMs: audio['end_ms'] as int,
              watchUrl: audio['watch_url'] is String
                  ? audio['watch_url'] as String
                  : null,
            ),
          );
        }
        break;
      case 'translation':
        final instruction = execution['instruction'];
        final sourceText = execution['source_text'];
        final targetText = execution['target_text'];
        final responseLanguage = execution['response_language'];
        if (instruction is String &&
            instruction.trim().isNotEmpty &&
            sourceText is String &&
            sourceText.trim().isNotEmpty &&
            targetText is String &&
            targetText.trim().isNotEmpty &&
            sourceText.contains(targetText) &&
            responseLanguage is String &&
            responseLanguage.trim().isNotEmpty) {
          return TranslationActivity(
            id,
            language,
            instruction: instruction,
            sourceText: sourceText,
            targetText: targetText,
            responseLanguage: responseLanguage,
          );
        }
        break;
      case 'sentence_build':
        final instruction = execution['instruction'];
        final targetExpression = execution['target_expression'];
        final meaningHint = execution['meaning_hint'];
        final responseLanguage = execution['response_language'];
        if (instruction is String &&
            instruction.trim().isNotEmpty &&
            targetExpression is String &&
            targetExpression.trim().isNotEmpty &&
            meaningHint is String &&
            meaningHint.trim().isNotEmpty &&
            responseLanguage is String &&
            responseLanguage.trim().isNotEmpty) {
          return SentenceBuildActivity(
            id,
            language,
            instruction: instruction,
            targetExpression: targetExpression,
            meaningHint: meaningHint,
            responseLanguage: responseLanguage,
          );
        }
        break;
    }
    return UnknownActivity(id, language, type);
  }
}

final class McqActivity extends ActivityExecution {
  const McqActivity(super.id, super.language, this.question, this.options);
  final String question;
  final List<String> options;
}

final class ClozeActivity extends ActivityExecution {
  const ClozeActivity(super.id, super.language, this.clozeText);
  final String clozeText;
}

final class DictationActivity extends ActivityExecution {
  const DictationActivity(
    super.id,
    super.language, {
    required this.prompt,
    required this.audio,
  });
  final String prompt;
  final SourceMediaWindow audio;
}

final class TranslationActivity extends ActivityExecution {
  const TranslationActivity(
    super.id,
    super.language, {
    required this.instruction,
    required this.sourceText,
    required this.targetText,
    required this.responseLanguage,
  });

  final String instruction;
  final String sourceText;
  final String targetText;
  final String responseLanguage;
}

final class SentenceBuildActivity extends ActivityExecution {
  const SentenceBuildActivity(
    super.id,
    super.language, {
    required this.instruction,
    required this.targetExpression,
    required this.meaningHint,
    required this.responseLanguage,
  });

  final String instruction;
  final String targetExpression;
  final String meaningHint;
  final String responseLanguage;
}

final class UnknownActivity extends ActivityExecution {
  const UnknownActivity(super.id, super.language, this.serverType);
  final String serverType;
}

class SourceMediaWindow {
  const SourceMediaWindow({
    required this.provider,
    required this.externalVideoId,
    required this.startMs,
    required this.endMs,
    this.watchUrl,
  });

  final String provider;
  final String externalVideoId;
  final int startMs;
  final int endMs;
  final String? watchUrl;
}
