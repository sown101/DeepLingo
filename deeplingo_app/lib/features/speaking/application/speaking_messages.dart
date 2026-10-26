import '../../../core/audio/speech_recorder.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/speaking_models.dart';

/// Server error code from a learner-safe API failure body, if any.
String? speakingFailureCode(Object error) {
  if (error is! AppFailure) return null;
  final detail = error.detail;
  if (detail is Map && detail['detail'] is Map) {
    final code = (detail['detail'] as Map)['code'];
    return code is String ? code : null;
  }
  return null;
}

String speakingFailureMessage(Object error) {
  if (error is MicrophoneException) {
    return error.failure == MicrophoneFailure.denied
        ? 'Microphone access is off. Allow it in Settings and try again.'
        : 'The microphone is unavailable right now.';
  }
  return switch (speakingFailureCode(error)) {
    'no_speech_detected' =>
      'We could not hear any speech. Speak a little louder, close to the phone.',
    'audio_too_long' => 'That recording was too long. Repeat just this sentence.',
    'speaking_language_unsupported' =>
      'Speaking practice is not available for this language yet.',
    'speaking_rate_limited' =>
      "You're practising fast! Wait a few seconds and try again.",
    'speech_service_busy' => 'The speech service is busy. Try again in a moment.',
    'jam_ticket_invalid' => 'This session expired. Start a new one.',
    'language_profile_required' => 'Choose your learning language first.',
    _ when error is NetworkFailure =>
      'Connection problem. Check your network and retry.',
    _ => 'Speaking practice is temporarily unavailable. Please try again.',
  };
}

String bandTitle(FeedbackBand band) => switch (band) {
  FeedbackBand.excellent => 'Excellent!',
  FeedbackBand.good => 'Good job',
  FeedbackBand.fair => 'Getting there',
  FeedbackBand.retry => "Let's try again",
};

String bandHint(FeedbackBand band) => switch (band) {
  FeedbackBand.excellent => 'Native-like. Try a longer sentence next.',
  FeedbackBand.good => 'Clear overall — polish the highlighted words.',
  FeedbackBand.fair => 'Listen again and copy the rhythm.',
  FeedbackBand.retry => 'Play the original, then repeat slowly and clearly.',
};
