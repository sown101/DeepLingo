import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/learning_progress.dart';

class ApiLearningProgressRepository implements LearningProgressRepository {
  const ApiLearningProgressRepository(this.api);
  final ApiClient api;

  @override
  Future<List<ProgressWord>> loadWords(String languageCode) async {
    _language(languageCode);
    final raw = await api.get(
      '/learner/me/words',
      query: {'language_code': languageCode},
    );
    return _decode(() => parseProgressWords(raw, languageCode));
  }

  @override
  Future<SpeakingHistoryPage> loadSpeakingHistory(
    String languageCode, {
    String? libraryItemId,
    String? cursor,
  }) async {
    _language(languageCode);
    if ((libraryItemId != null && !progressUuid.hasMatch(libraryItemId)) ||
        (cursor != null &&
            !RegExp(r'^[A-Za-z0-9_-]{1,512}$').hasMatch(cursor))) {
      throw const ValidationFailure();
    }
    final raw = await api.get(
      '/learner/me/speaking-sessions',
      query: {
        'language_code': languageCode,
        'limit': '20',
        'library_item_id': ?libraryItemId,
        'cursor': ?cursor,
      },
    );
    return _decode(() {
      final page = SpeakingHistoryPage.fromJson(raw);
      if (page.sessions.any(
        (item) =>
            item.languageCode != languageCode ||
            (libraryItemId != null && item.libraryItemId != libraryItemId),
      )) {
        throw const FormatException('History does not match selection');
      }
      return page;
    });
  }
}

void _language(String languageCode) {
  if (languageCode != 'en' && languageCode != 'zh') {
    throw const ValidationFailure();
  }
}

T _decode<T>(T Function() parse) {
  try {
    return parse();
  } catch (_) {
    throw const UnknownFailure(detail: 'Invalid learning progress response');
  }
}
