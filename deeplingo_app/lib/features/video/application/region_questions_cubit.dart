import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/ids/uuid.dart';
import '../domain/region_questions.dart';
import '../domain/video_repository.dart';

enum QuestionsLoad { loading, failed, loaded }

/// What the learner did with one question.
class QuestionProgress {
  const QuestionProgress({
    this.selected,
    this.sending = false,
    this.failed = false,
    this.answer,
  });
  final int? selected;
  final bool sending;
  final bool failed;
  final QuestionAnswer? answer;
}

class RegionQuestionsState {
  const RegionQuestionsState({
    this.load = QuestionsLoad.loading,
    this.view,
    this.progress = const {},
  });
  final QuestionsLoad load;
  final RegionQuestions? view;
  final Map<String, QuestionProgress> progress;

  RegionQuestionsState copyWith({
    QuestionsLoad? load,
    RegionQuestions? view,
    Map<String, QuestionProgress>? progress,
  }) => RegionQuestionsState(
    load: load ?? this.load,
    view: view ?? this.view,
    progress: progress ?? this.progress,
  );
}

/// Questions about the study part. While the server prepares them they are read again shortly.
class RegionQuestionsCubit extends Cubit<RegionQuestionsState> {
  RegionQuestionsCubit({
    required this.repository,
    required this.libraryItemId,
    this.pollEvery = const Duration(seconds: 5),
  }) : super(const RegionQuestionsState());

  final VideoRepository repository;
  final String libraryItemId;
  final Duration pollEvery;
  Timer? _poll;

  // One event id per chosen option: resending after a failure is stored once.
  final _eventIds = <String, String>{};

  Future<void> load() async {
    _poll?.cancel();
    if (state.view == null) emit(const RegionQuestionsState());
    try {
      final view = await repository.loadRegionQuestions(libraryItemId);
      if (isClosed) return;
      emit(state.copyWith(load: QuestionsLoad.loaded, view: view));
      if (view.status == QuestionsState.preparing) {
        _poll = Timer(pollEvery, () {
          if (!isClosed) unawaited(load());
        });
      }
    } catch (_) {
      if (isClosed) return;
      emit(state.copyWith(load: QuestionsLoad.failed));
    }
  }

  Future<void> choose(String questionId, int option) async {
    final current = state.progress[questionId];
    if (current?.answer != null || current?.sending == true) return;
    _set(questionId, QuestionProgress(selected: option, sending: true));
    final id = _eventIds.putIfAbsent('$questionId/$option', newUuid);
    try {
      final answer = await repository.answerRegionQuestion(
        libraryItemId,
        questionId,
        id: id,
        selectedOption: option,
      );
      if (isClosed) return;
      _set(questionId, QuestionProgress(selected: option, answer: answer));
    } catch (_) {
      if (isClosed) return;
      _set(questionId, QuestionProgress(selected: option, failed: true));
    }
  }

  void _set(String questionId, QuestionProgress progress) =>
      emit(state.copyWith(progress: {...state.progress, questionId: progress}));

  @override
  Future<void> close() {
    _poll?.cancel();
    return super.close();
  }
}
