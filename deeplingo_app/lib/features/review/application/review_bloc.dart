import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../../../core/auth/session_manager.dart';
import '../../shared/activity/domain/activity_attempt_repository.dart';
import '../domain/activity_execution.dart';
import '../domain/review_models.dart';
import '../domain/review_repository.dart';
import 'review_ui_state.dart';

sealed class ReviewEvent {
  const ReviewEvent();
}

final class ReviewStarted extends ReviewEvent {
  const ReviewStarted();
}

final class ReviewSubmissionRequested extends ReviewEvent {
  const ReviewSubmissionRequested(this.answer);
  final ReviewAnswer answer;
}

final class ReviewContinueRequested extends ReviewEvent {
  const ReviewContinueRequested();
}

final class ReviewRetryRequested extends ReviewEvent {
  const ReviewRetryRequested();
}

final class ReviewResetRequested extends ReviewEvent {
  const ReviewResetRequested();
}

class ReviewBloc extends Bloc<ReviewEvent, ReviewUiState> {
  ReviewBloc({required this.repository, this.session})
    : super(const ReviewUiState.idle()) {
    on<ReviewStarted>(_onStart);
    on<ReviewSubmissionRequested>(_onSubmit);
    on<ReviewContinueRequested>(_onContinue);
    on<ReviewRetryRequested>(_onRetry);
    on<ReviewResetRequested>((_, emit) {
      _generation++;
      _pendingAssessmentAttemptId = null;
      emit(const ReviewUiState.idle());
    });
    _principal = session?.principalId;
    session?.addListener(_authChanged);
  }

  final ReviewRepository repository;
  final SessionManager? session;
  String? _principal;
  int _generation = 0;
  void _authChanged() {
    if (!isClosed &&
        session?.status != SessionStatus.restoring &&
        (session?.status == SessionStatus.unauthenticated ||
            session?.principalId != _principal)) {
      _principal = session?.principalId;
      _generation++;
      add(const ReviewResetRequested());
    }
  }

  String? _pendingAssessmentAttemptId;

  Future<void> _onStart(
    ReviewStarted event,
    Emitter<ReviewUiState> emit,
  ) async {
    final generation = _generation;
    emit(const ReviewUiState(stage: ReviewUiStage.loadingSession));
    try {
      final recovery = repository;
      if (recovery is PendingAttemptRecovery) {
        final restored = await (recovery as PendingAttemptRecovery)
            .recoverPending();
        if (generation != _generation) return;
        if (restored != null) {
          emit(
            ReviewUiState(
              stage: ReviewUiStage.assessing,
              sessionId: restored.sessionId,
              activity: restored.activity,
            ),
          );
          _pendingAssessmentAttemptId = restored.receipt.attemptId;
          await _assess(restored.receipt.attemptId, emit);
          return;
        }
      }
      final snapshot = await repository.startOrResume();
      if (generation != _generation) return;
      await _applySnapshot(snapshot, emit);
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        failure is SubmissionConflictFailure ? null : ReviewRetryAction.start,
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(emit, const UnknownFailure(), ReviewRetryAction.start);
    }
  }

  Future<void> _onSubmit(
    ReviewSubmissionRequested event,
    Emitter<ReviewUiState> emit,
  ) async {
    final generation = _generation;
    final activity = state.activity;
    if (state.stage != ReviewUiStage.ready ||
        activity == null ||
        activity is UnknownActivity) {
      return;
    }
    emit(
      ReviewUiState(
        stage: ReviewUiStage.submittingAttempt,
        sessionId: state.sessionId,
        activity: activity,
        progress: state.progress,
      ),
    );
    try {
      final receipt = await repository.submitAttempt(
        activity.sessionActivityId,
        event.answer,
      );
      if (generation != _generation) return;
      _pendingAssessmentAttemptId = receipt.attemptId;
      await _assess(receipt.attemptId, emit);
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        failure is SubmissionConflictFailure
            ? null
            : (repository is PendingAttemptRecovery
                  ? ReviewRetryAction.reconcile
                  : ReviewRetryAction.reloadSession),
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(
        emit,
        const UnknownFailure(),
        repository is PendingAttemptRecovery
            ? ReviewRetryAction.reconcile
            : ReviewRetryAction.reloadSession,
      );
    }
  }

  Future<void> _assess(String attemptId, Emitter<ReviewUiState> emit) async {
    final generation = _generation;
    emit(
      ReviewUiState(
        stage: ReviewUiStage.assessing,
        sessionId: state.sessionId,
        activity: state.activity,
        progress: state.progress,
      ),
    );
    try {
      final feedback = await repository.assessAttempt(attemptId);
      if (generation != _generation) return;
      _pendingAssessmentAttemptId = null;
      emit(
        ReviewUiState(
          stage: ReviewUiStage.showingFeedback,
          sessionId: state.sessionId,
          activity: state.activity,
          progress: state.progress,
          feedback: feedback,
        ),
      );
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(emit, failure, ReviewRetryAction.assess);
    } catch (_) {
      if (generation != _generation) return;
      _emitError(emit, const UnknownFailure(), ReviewRetryAction.assess);
    }
  }

  Future<void> _onContinue(
    ReviewContinueRequested event,
    Emitter<ReviewUiState> emit,
  ) async {
    final generation = _generation;
    final sessionId = state.sessionId;
    if (state.stage != ReviewUiStage.showingFeedback || sessionId == null) {
      return;
    }
    emit(
      ReviewUiState(
        stage: ReviewUiStage.loadingNext,
        sessionId: sessionId,
        progress: state.progress,
      ),
    );
    try {
      final next = await repository.getNextActivity(sessionId);
      if (generation != _generation) return;
      await _applySnapshot(next, emit);
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(emit, failure, ReviewRetryAction.next);
    } catch (_) {
      if (generation != _generation) return;
      _emitError(emit, const UnknownFailure(), ReviewRetryAction.next);
    }
  }

  Future<void> _onRetry(
    ReviewRetryRequested event,
    Emitter<ReviewUiState> emit,
  ) async {
    switch (state.retryAction) {
      case ReviewRetryAction.reconcile:
        return _onStart(const ReviewStarted(), emit);
      case ReviewRetryAction.start:
        return _onStart(const ReviewStarted(), emit);
      case ReviewRetryAction.assess:
        final attemptId = _pendingAssessmentAttemptId;
        if (attemptId != null) return _assess(attemptId, emit);
      case ReviewRetryAction.next:
        return _retryNext(emit);
      case ReviewRetryAction.reloadSession:
        return _reloadSession(emit);
      case null:
        return;
    }
  }

  Future<void> _retryNext(Emitter<ReviewUiState> emit) async {
    final generation = _generation;
    final sessionId = state.sessionId;
    if (sessionId == null) return;
    emit(
      ReviewUiState(
        stage: ReviewUiStage.loadingNext,
        sessionId: sessionId,
        progress: state.progress,
      ),
    );
    try {
      final next = await repository.getNextActivity(sessionId);
      if (generation != _generation) return;
      await _applySnapshot(next, emit);
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(emit, failure, ReviewRetryAction.next);
    } catch (_) {
      if (generation != _generation) return;
      _emitError(emit, const UnknownFailure(), ReviewRetryAction.next);
    }
  }

  Future<void> _reloadSession(Emitter<ReviewUiState> emit) async {
    final generation = _generation;
    final sessionId = state.sessionId;
    if (sessionId == null) return;
    emit(
      ReviewUiState(
        stage: ReviewUiStage.loadingSession,
        sessionId: sessionId,
        progress: state.progress,
      ),
    );
    try {
      final snapshot = await repository.getSessionState(sessionId);
      if (generation != _generation) return;
      if (snapshot.status == ReviewSessionStatus.active) {
        final next = await repository.getNextActivity(sessionId);
        if (generation != _generation) return;
        await _applySnapshot(next, emit);
      } else {
        await _applySnapshot(snapshot, emit);
      }
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(emit, failure, ReviewRetryAction.reloadSession);
    } catch (_) {
      if (generation != _generation) return;
      _emitError(emit, const UnknownFailure(), ReviewRetryAction.reloadSession);
    }
  }

  Future<void> _applySnapshot(
    ReviewSessionSnapshot snapshot,
    Emitter<ReviewUiState> emit,
  ) async {
    final generation = _generation;
    switch (snapshot.status) {
      case ReviewSessionStatus.nothingDue:
        emit(
          ReviewUiState(
            stage: ReviewUiStage.completed,
            progress: snapshot.progress,
            completion: ReviewCompletion.nothingDue,
          ),
        );
      case ReviewSessionStatus.completed:
        emit(
          ReviewUiState(
            stage: ReviewUiStage.completed,
            sessionId: snapshot.sessionId,
            progress: snapshot.progress,
            completion: ReviewCompletion.sessionCompleted,
          ),
        );
      case ReviewSessionStatus.materializationFailed:
        _emitError(
          emit,
          const ActivityUnavailable(),
          ReviewRetryAction.next,
          sessionId: snapshot.sessionId,
          progress: snapshot.progress,
        );
      case ReviewSessionStatus.active:
        var resolved = snapshot;
        if (resolved.currentActivity == null && resolved.sessionId != null) {
          resolved = await repository.getNextActivity(resolved.sessionId!);
          if (generation != _generation) return;
          if (resolved.status != ReviewSessionStatus.active) {
            return _applySnapshot(resolved, emit);
          }
        }
        final activity = resolved.currentActivity;
        if (activity == null) {
          return _emitError(
            emit,
            const ActivityUnavailable(),
            ReviewRetryAction.next,
            sessionId: resolved.sessionId,
            progress: resolved.progress,
          );
        }
        emit(
          ReviewUiState(
            stage: ReviewUiStage.ready,
            sessionId: resolved.sessionId,
            activity: activity,
            progress: resolved.progress,
          ),
        );
    }
  }

  @override
  Future<void> close() {
    session?.removeListener(_authChanged);
    return super.close();
  }

  void _emitError(
    Emitter<ReviewUiState> emit,
    AppFailure failure,
    ReviewRetryAction? retryAction, {
    String? sessionId,
    ReviewProgress? progress,
  }) => emit(
    ReviewUiState(
      stage: ReviewUiStage.error,
      sessionId: sessionId ?? state.sessionId,
      activity: state.activity,
      progress: progress ?? state.progress,
      failure: failure,
      retryAction: retryAction,
    ),
  );
}
