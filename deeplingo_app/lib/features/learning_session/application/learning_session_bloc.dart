import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/errors/app_failure.dart';
import '../../shared/activity/domain/activity_execution.dart';
import '../../shared/activity/domain/activity_attempt_repository.dart';
import '../../shared/activity/domain/activity_feedback.dart';
import '../domain/learning_session_models.dart';
import '../domain/learning_session_repository.dart';
import 'learning_session_state.dart';

sealed class LearningSessionEvent {
  const LearningSessionEvent();
}

final class LearningSessionStarted extends LearningSessionEvent {
  const LearningSessionStarted(this.libraryItemId);
  final String libraryItemId;
}

final class LearningSessionAttemptSubmitted extends LearningSessionEvent {
  const LearningSessionAttemptSubmitted(this.answer);
  final ActivityAnswer answer;
}

final class LearningSessionContinued extends LearningSessionEvent {
  const LearningSessionContinued();
}

final class LearningSessionRetryRequested extends LearningSessionEvent {
  const LearningSessionRetryRequested();
}

final class LearningSessionReset extends LearningSessionEvent {
  const LearningSessionReset();
}

class _PendingAssessment {
  const _PendingAssessment({
    required this.attemptId,
    required this.libraryItemId,
    required this.sessionId,
    required this.activityCount,
    required this.completedCount,
    required this.activity,
  });

  final String attemptId;
  final String libraryItemId;
  final String sessionId;
  final int activityCount;
  final int completedCount;
  final ActivityExecution activity;
}

class LearningSessionBloc
    extends Bloc<LearningSessionEvent, LearningSessionState> {
  LearningSessionBloc({
    required this.repository,
    this.session,
    this.knownCheckLearningObjectId,
    this.examplePracticeConceptId,
  }) : assert(
         knownCheckLearningObjectId != null || examplePracticeConceptId != null,
         'A session is a known check or an example practice',
       ),
       super(const LearningSessionState.idle()) {
    on<LearningSessionStarted>(_onStart);
    on<LearningSessionAttemptSubmitted>(_onSubmit);
    on<LearningSessionContinued>(_onContinue);
    on<LearningSessionRetryRequested>(_onRetry);
    on<LearningSessionReset>((_, emit) => _reset(emit));
    _principal = session?.principalId;
    session?.addListener(_authChanged);
  }

  final LearningSessionRepository repository;
  final SessionManager? session;

  /// Set for a known check: this bloc then runs that check on one occurrence.
  final String? knownCheckLearningObjectId;

  /// Set for example practice: this bloc then practises that saved word from its example.
  final String? examplePracticeConceptId;
  final Map<String, _PendingAssessment> _pendingAssessments = {};
  final Set<String> _ambiguousAttemptKeys = {};
  bool _startInFlight = false;
  int _generation = 0;
  String? _principal;

  void _authChanged() {
    if (!isClosed &&
        session?.status != SessionStatus.restoring &&
        (session?.status == SessionStatus.unauthenticated ||
            session?.principalId != _principal)) {
      _principal = session?.principalId;
      _generation++;
      add(const LearningSessionReset());
    }
  }

  Future<void> _onStart(
    LearningSessionStarted event,
    Emitter<LearningSessionState> emit,
  ) async {
    final generation = _generation;
    if (_startInFlight ||
        state.stage == LearningSessionStage.starting ||
        state.stage == LearningSessionStage.loadingNext ||
        state.stage == LearningSessionStage.submittingAttempt ||
        state.stage == LearningSessionStage.assessing) {
      return;
    }
    final pendingAssessment = _pendingAssessments[event.libraryItemId];
    if (pendingAssessment != null) {
      emit(
        LearningSessionState(
          stage: LearningSessionStage.error,
          libraryItemId: pendingAssessment.libraryItemId,
          sessionId: pendingAssessment.sessionId,
          activityCount: pendingAssessment.activityCount,
          completedCount: pendingAssessment.completedCount,
          activity: pendingAssessment.activity,
          failure: const NetworkFailure(),
          retryAction: LearningSessionRetryAction.assess,
        ),
      );
      return;
    }
    if (state.libraryItemId == event.libraryItemId &&
        (state.stage == LearningSessionStage.showingFeedback ||
            state.stage == LearningSessionStage.unsupportedActivity ||
            (state.stage == LearningSessionStage.error &&
                state.retryAction != null &&
                state.retryAction != LearningSessionRetryAction.start) ||
            (state.attemptOutcomeUnknown &&
                repository is! PendingAttemptRecovery))) {
      return;
    }

    _startInFlight = true;
    final sameSession = state.libraryItemId == event.libraryItemId;
    emit(
      LearningSessionState(
        stage: LearningSessionStage.starting,
        libraryItemId: event.libraryItemId,
        sessionId: sameSession ? state.sessionId : null,
        activityCount: sameSession ? state.activityCount : 0,
        completedCount: sameSession ? state.completedCount : 0,
      ),
    );
    try {
      final knownCheck = knownCheckLearningObjectId;
      final exampleWord = examplePracticeConceptId;
      final summary = exampleWord != null
          ? await repository.startExamplePractice(exampleWord)
          : await repository.startKnownCheck(event.libraryItemId, knownCheck!);
      if (generation != _generation) return;
      final recovery = repository;
      if (recovery is PendingAttemptRecovery) {
        final restored = await (recovery as PendingAttemptRecovery)
            .recoverPending();
        if (generation != _generation) return;
        if (restored != null) {
          await _assess(
            _PendingAssessment(
              attemptId: restored.receipt.attemptId,
              libraryItemId: event.libraryItemId,
              sessionId: restored.sessionId,
              activityCount: summary.activityCount,
              completedCount: 0,
              activity: restored.activity,
            ),
            emit,
          );
          return;
        }
      }
      if (summary.status == LearningSessionStatus.completed &&
          knownCheck == null) {
        _clearAmbiguousForSession(summary.sessionId);
        emit(
          LearningSessionState(
            stage: LearningSessionStage.completed,
            libraryItemId: event.libraryItemId,
            sessionId: summary.sessionId,
            sessionCreated: summary.created,
            activityCount: summary.activityCount,
          ),
        );
        return;
      }
      _startInFlight = false;
      await _loadNext(
        emit,
        libraryItemId: event.libraryItemId,
        sessionId: summary.sessionId,
        sessionCreated: summary.created,
      );
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      final errorCode = learningSessionErrorCode(failure);
      _emitError(
        emit,
        failure,
        failure is SubmissionConflictFailure ||
                errorCode == 'learning_not_ready' ||
                errorCode == 'learning_language_not_ready' ||
                errorCode == 'practice_unavailable' ||
                errorCode == 'practice_needs_more_words' ||
                errorCode == 'word_known' ||
                errorCode == 'example_unavailable' ||
                errorCode == 'word_not_found'
            ? null
            : LearningSessionRetryAction.start,
        libraryItemId: event.libraryItemId,
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(
        emit,
        const UnknownFailure(),
        LearningSessionRetryAction.start,
        libraryItemId: event.libraryItemId,
      );
    } finally {
      _startInFlight = false;
    }
  }

  Future<void> _loadNext(
    Emitter<LearningSessionState> emit, {
    required String libraryItemId,
    required String sessionId,
    bool? sessionCreated,
  }) async {
    final generation = _generation;
    emit(
      LearningSessionState(
        stage: LearningSessionStage.loadingNext,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        sessionCreated: sessionCreated ?? state.sessionCreated,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
      ),
    );
    try {
      final next = await repository.loadNext(sessionId);
      if (generation != _generation) return;
      if (next.sessionId != sessionId) {
        throw const UnknownFailure(detail: 'Session identity changed');
      }
      if (next.status == LearningSessionStatus.completed) {
        _clearAmbiguousForSession(sessionId);
        emit(
          LearningSessionState(
            stage: LearningSessionStage.completed,
            libraryItemId: libraryItemId,
            sessionId: sessionId,
            activityCount: next.activityCount,
            completedCount: next.completedCount,
            known: next.known,
          ),
        );
        return;
      }
      if (next.status == LearningSessionStatus.materializationFailed) {
        _emitError(
          emit,
          const ActivityUnavailable(),
          LearningSessionRetryAction.loadNext,
          libraryItemId: libraryItemId,
          sessionId: sessionId,
          activityCount: next.activityCount,
          completedCount: next.completedCount,
        );
        return;
      }
      final activity = next.currentActivity!;
      if (_ambiguousAttemptKeys.contains(
        _ambiguousKey(sessionId, activity.sessionActivityId),
      )) {
        emit(
          LearningSessionState(
            stage: LearningSessionStage.error,
            libraryItemId: libraryItemId,
            sessionId: sessionId,
            activityCount: next.activityCount,
            completedCount: next.completedCount,
            activity: activity,
            failure: const NetworkFailure(),
            attemptOutcomeUnknown: true,
          ),
        );
        return;
      }
      if (activity is UnknownActivity) {
        emit(
          LearningSessionState(
            stage: LearningSessionStage.unsupportedActivity,
            libraryItemId: libraryItemId,
            sessionId: sessionId,
            activityCount: next.activityCount,
            completedCount: next.completedCount,
            activity: activity,
            failure: const ActivityUnavailable(),
          ),
        );
        return;
      }
      emit(
        LearningSessionState(
          stage: LearningSessionStage.ready,
          libraryItemId: libraryItemId,
          sessionId: sessionId,
          sessionCreated: sessionCreated ?? state.sessionCreated,
          activityCount: next.activityCount,
          completedCount: next.completedCount,
          activity: activity,
        ),
      );
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        LearningSessionRetryAction.loadNext,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(
        emit,
        const UnknownFailure(),
        LearningSessionRetryAction.loadNext,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
      );
    }
  }

  Future<void> _onSubmit(
    LearningSessionAttemptSubmitted event,
    Emitter<LearningSessionState> emit,
  ) async {
    final generation = _generation;
    final activity = state.activity;
    final sessionId = state.sessionId;
    final libraryItemId = state.libraryItemId;
    if (!state.canSubmit ||
        activity == null ||
        sessionId == null ||
        libraryItemId == null) {
      return;
    }
    emit(
      LearningSessionState(
        stage: LearningSessionStage.submittingAttempt,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
        activity: activity,
      ),
    );
    try {
      final receipt = await repository.submitAttempt(
        activity.sessionActivityId,
        event.answer,
      );
      if (generation != _generation) return;
      final pending = _PendingAssessment(
        attemptId: receipt.attemptId,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
        activity: activity,
      );
      _pendingAssessments[libraryItemId] = pending;
      await _assess(pending, emit);
    } on SubmissionConflictFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(emit, failure, null);
    } on ValidationFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        null,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
        activity: activity,
      );
    } on AppFailure catch (_) {
      if (generation != _generation) return;
      _ambiguousAttemptKeys.add(
        _ambiguousKey(sessionId, activity.sessionActivityId),
      );
      _emitError(
        emit,
        const NetworkFailure(),
        repository is PendingAttemptRecovery
            ? LearningSessionRetryAction.reconcile
            : null,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
        activity: activity,
        attemptOutcomeUnknown: true,
      );
    } catch (_) {
      if (generation != _generation) return;
      _ambiguousAttemptKeys.add(
        _ambiguousKey(sessionId, activity.sessionActivityId),
      );
      _emitError(
        emit,
        const NetworkFailure(),
        repository is PendingAttemptRecovery
            ? LearningSessionRetryAction.reconcile
            : null,
        libraryItemId: libraryItemId,
        sessionId: sessionId,
        activityCount: state.activityCount,
        completedCount: state.completedCount,
        activity: activity,
        attemptOutcomeUnknown: true,
      );
    }
  }

  Future<void> _assess(
    _PendingAssessment pending,
    Emitter<LearningSessionState> emit,
  ) async {
    final generation = _generation;
    _pendingAssessments[pending.libraryItemId] = pending;
    emit(
      LearningSessionState(
        stage: LearningSessionStage.assessing,
        libraryItemId: pending.libraryItemId,
        sessionId: pending.sessionId,
        activityCount: pending.activityCount,
        completedCount: pending.completedCount,
        activity: pending.activity,
      ),
    );
    try {
      final feedback = await repository.assessAttempt(pending.attemptId);
      if (generation != _generation) return;
      _pendingAssessments.remove(pending.libraryItemId);
      emit(
        LearningSessionState(
          stage: LearningSessionStage.showingFeedback,
          libraryItemId: pending.libraryItemId,
          sessionId: pending.sessionId,
          activityCount: pending.activityCount,
          completedCount: pending.completedCount,
          activity: pending.activity,
          feedback: feedback,
        ),
      );
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        LearningSessionRetryAction.assess,
        libraryItemId: pending.libraryItemId,
        sessionId: pending.sessionId,
        activityCount: pending.activityCount,
        completedCount: pending.completedCount,
        activity: pending.activity,
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(
        emit,
        const UnknownFailure(),
        LearningSessionRetryAction.assess,
        libraryItemId: pending.libraryItemId,
        sessionId: pending.sessionId,
        activityCount: pending.activityCount,
        completedCount: pending.completedCount,
        activity: pending.activity,
      );
    }
  }

  Future<void> _onContinue(
    LearningSessionContinued event,
    Emitter<LearningSessionState> emit,
  ) async {
    final sessionId = state.sessionId;
    final libraryItemId = state.libraryItemId;
    if (state.stage != LearningSessionStage.showingFeedback ||
        sessionId == null ||
        libraryItemId == null) {
      return;
    }
    await _loadNext(emit, libraryItemId: libraryItemId, sessionId: sessionId);
  }

  Future<void> _onRetry(
    LearningSessionRetryRequested event,
    Emitter<LearningSessionState> emit,
  ) async {
    switch (state.retryAction) {
      case LearningSessionRetryAction.start:
        final libraryItemId = state.libraryItemId;
        if (libraryItemId != null) {
          return _onStart(LearningSessionStarted(libraryItemId), emit);
        }
      case LearningSessionRetryAction.loadNext:
        final libraryItemId = state.libraryItemId;
        final sessionId = state.sessionId;
        if (libraryItemId != null && sessionId != null) {
          return _loadNext(
            emit,
            libraryItemId: libraryItemId,
            sessionId: sessionId,
          );
        }
      case LearningSessionRetryAction.reconcile:
        return _reconcile(emit);
      case LearningSessionRetryAction.assess:
        final libraryItemId = state.libraryItemId;
        final pending = libraryItemId == null
            ? null
            : _pendingAssessments[libraryItemId];
        if (pending != null) return _assess(pending, emit);
      case null:
        return;
    }
  }

  Future<void> _reconcile(Emitter<LearningSessionState> emit) async {
    final generation = _generation;
    final recovery = repository;
    final libraryItemId = state.libraryItemId;
    if (recovery is! PendingAttemptRecovery || libraryItemId == null) return;
    try {
      final restored = await (recovery as PendingAttemptRecovery)
          .recoverPending();
      if (generation != _generation) return;
      if (restored == null) {
        _emitError(
          emit,
          const UnknownFailure(),
          LearningSessionRetryAction.start,
        );
        return;
      }
      await _assess(
        _PendingAssessment(
          attemptId: restored.receipt.attemptId,
          libraryItemId: libraryItemId,
          sessionId: restored.sessionId,
          activityCount: state.activityCount,
          completedCount: state.completedCount,
          activity: restored.activity,
        ),
        emit,
      );
    } on AppFailure catch (failure) {
      if (generation != _generation) return;
      _emitError(
        emit,
        failure,
        failure is SubmissionConflictFailure
            ? null
            : LearningSessionRetryAction.reconcile,
      );
    } catch (_) {
      if (generation != _generation) return;
      _emitError(
        emit,
        const UnknownFailure(),
        LearningSessionRetryAction.reconcile,
      );
    }
  }

  void _emitError(
    Emitter<LearningSessionState> emit,
    AppFailure failure,
    LearningSessionRetryAction? retryAction, {
    String? libraryItemId,
    String? sessionId,
    int? activityCount,
    int? completedCount,
    ActivityExecution? activity,
    bool attemptOutcomeUnknown = false,
  }) => emit(
    LearningSessionState(
      stage: LearningSessionStage.error,
      libraryItemId: libraryItemId ?? state.libraryItemId,
      sessionId: sessionId ?? state.sessionId,
      activityCount: activityCount ?? state.activityCount,
      completedCount: completedCount ?? state.completedCount,
      activity: activity ?? state.activity,
      failure: failure,
      retryAction: retryAction,
      attemptOutcomeUnknown: attemptOutcomeUnknown,
    ),
  );

  void _clearAmbiguousForSession(String sessionId) {
    _ambiguousAttemptKeys.removeWhere((key) => key.startsWith('$sessionId::'));
  }

  void _reset(Emitter<LearningSessionState> emit) {
    _generation++;
    _pendingAssessments.clear();
    _ambiguousAttemptKeys.clear();
    emit(const LearningSessionState.idle());
  }

  String _ambiguousKey(String sessionId, String activityId) =>
      '$sessionId::$activityId';

  @override
  Future<void> close() {
    session?.removeListener(_authChanged);
    return super.close();
  }
}
