import 'concept_detail.dart';

abstract interface class ConceptRepository {
  Future<ConceptDetail> loadConceptForLearningObject(
    String libraryItemId,
    String learningObjectId,
  );
}
