import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../domain/concept_detail.dart';
import '../domain/concept_repository.dart';

enum ConceptStatus { loading, loaded, error }

class ConceptState {
  const ConceptState({
    this.status = ConceptStatus.loading,
    this.detail,
    this.error,
  });
  final ConceptStatus status;
  final ConceptDetail? detail;
  final AppFailure? error;
}

class ConceptCubit extends Cubit<ConceptState> {
  ConceptCubit({
    required this.repository,
    required this.libraryItemId,
    required this.learningObjectId,
  }) : super(const ConceptState());

  final ConceptRepository repository;
  final String libraryItemId;
  final String learningObjectId;

  Future<void> load() async {
    if (isClosed) return;
    emit(const ConceptState());
    try {
      final detail = await repository.loadConceptForLearningObject(
        libraryItemId,
        learningObjectId,
      );
      if (!isClosed) {
        emit(ConceptState(status: ConceptStatus.loaded, detail: detail));
      }
    } catch (error) {
      if (!isClosed) {
        emit(
          ConceptState(
            status: ConceptStatus.error,
            error: error is AppFailure ? error : const UnknownFailure(),
          ),
        );
      }
    }
  }
}
