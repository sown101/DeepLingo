import '../../../core/api/api_client.dart';
import '../domain/words.dart';

class ApiWordsRepository implements WordsRepository {
  const ApiWordsRepository(this.api);
  final ApiClient api;

  @override
  Future<List<MyWord>> list({String? languageCode}) async {
    final value = await api.get(
      '/learner/me/words',
      query: languageCode == null ? null : {'language_code': languageCode},
    );
    final words = value is Map ? value['words'] : null;
    if (words is! List) throw const FormatException('Invalid words response');
    return [
      for (final item in words)
        if (item is Map)
          MyWord.fromJson(Map<String, Object?>.from(item))
        else
          throw const FormatException('Invalid word'),
    ];
  }

  @override
  Future<MyWord> save(SaveWordRequest request) async {
    final value = await api.post('/learner/me/words', body: request.toJson());
    if (value is! Map) throw const FormatException('Invalid word');
    return MyWord.fromJson(Map<String, Object?>.from(value));
  }

  @override
  Future<void> remove(String conceptId) async {
    await api.request(
      'DELETE',
      '/learner/me/words/${Uri.encodeComponent(conceptId)}',
    );
  }

  @override
  Future<List<DictionaryEntryResult>> search(
    String languageCode,
    String query,
  ) async {
    final value = await api.get(
      '/learner/me/dictionary/search',
      query: {'language_code': languageCode, 'q': query},
    );
    if (value is! List) {
      throw const FormatException('Invalid dictionary response');
    }
    return [
      for (final item in value)
        if (item is Map)
          DictionaryEntryResult.fromJson(Map<String, Object?>.from(item))
        else
          throw const FormatException('Invalid dictionary entry'),
    ];
  }
}
