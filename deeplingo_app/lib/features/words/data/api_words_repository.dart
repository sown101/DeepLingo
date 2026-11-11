import '../../../core/api/api_client.dart';
import '../domain/words.dart';

class ApiWordsRepository implements WordsRepository, WordStatusRepository {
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
  Future<MyWord> setStatus(String conceptId, String status) async {
    if (status != 'active' && status != 'suspended') {
      throw const FormatException('Only pause and resume are learner choices');
    }
    final value = await api.put(
      '/learner/me/words/${Uri.encodeComponent(conceptId)}/status',
      body: {'status': status},
    );
    if (value is! Map) throw const FormatException('Invalid word response');
    return MyWord.fromJson(Map<String, Object?>.from(value));
  }

  @override
  Future<List<ExampleSentence>> examples(String conceptId) =>
      _readExamples(conceptId);

  Future<List<ExampleSentence>> practiceExamples(String conceptId) =>
      _readExamples(conceptId, readOnly: true);

  Future<List<ExampleSentence>> _readExamples(
    String conceptId, {
    bool readOnly = false,
  }) async => _examples(
    await api.get(
      '/learner/me/words/${Uri.encodeComponent(conceptId)}/examples',
      query: readOnly ? const {'read_only': 'true'} : null,
    ),
  );

  @override
  Future<List<ExampleSentence>> writeExample(String conceptId) async =>
      _examples(
        await api.post(
          '/learner/me/words/${Uri.encodeComponent(conceptId)}/examples',
          body: const <String, Object?>{},
        ),
      );

  List<ExampleSentence> _examples(Object? value) {
    final items = value is Map ? value['examples'] : null;
    if (items is! List) throw const FormatException('Invalid examples');
    return [
      for (final item in items)
        if (item is Map)
          ExampleSentence.fromJson(Map<String, Object?>.from(item))
        else
          throw const FormatException('Invalid example'),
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
