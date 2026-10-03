import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/concept_detail.dart';
import '../domain/concept_repository.dart';

class ApiConceptRepository implements ConceptRepository {
  const ApiConceptRepository(this.api);
  final ApiClient api;

  @override
  Future<ConceptDetail> loadConceptForLearningObject(
    String libraryItemId,
    String learningObjectId,
  ) async {
    final value = await api.get(
      '/learner/me/library/videos/${Uri.encodeComponent(libraryItemId)}'
      '/learning-objects/${Uri.encodeComponent(learningObjectId)}/concept',
    );
    final detail = decodeConcept(value);
    if (detail.libraryItemId != libraryItemId ||
        detail.learningObjectId != learningObjectId) {
      throw const UnknownFailure(detail: 'Mismatched Concept identity');
    }
    return detail;
  }
}
