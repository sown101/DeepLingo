import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/grammar_review.dart';

class ApiGrammarReviewRepository {
  const ApiGrammarReviewRepository(this.api);
  final ApiClient api;
  Future<GrammarCatalog> catalog({
    String? level,
    String? topicKey,
    String? grammarKey,
  }) async => GrammarCatalog.parse(
    await api.get(
      '/learner/me/grammar-review',
      query: {
        'level': ?level,
        'topic_key': ?topicKey,
        'grammar_key': ?grammarKey,
      },
    ),
    withQuestions: level != null,
  );
  Future<GrammarGrade> answer(
    GrammarAnswer answer,
    GrammarQuestion question,
  ) async {
    try {
      return GrammarGrade.parse(
        await api.post(
          '/learner/me/grammar-review/answers',
          body: answer.toJson(),
        ),
        answer,
        question,
      );
    } on AppFailure catch (failure) {
      if (failure.statusCode == 409) {
        final detail = failure.detail;
        final code = detail is Map ? detail['detail'] : null;
        throw GrammarAnswerConflict(
          code == 'bank_changed_or_unavailable'
              ? GrammarConflict.bank
              : GrammarConflict.attempt,
        );
      }
      rethrow;
    }
  }
}
