import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/language_selection.dart';
import '../domain/onboarding_repository.dart';

enum OnboardingStage { inactive, loadingProfile, editing, saving, saved, error }

class OnboardingState {
  const OnboardingState({
    required this.stage,
    this.profile = const LearnerLanguageProfile.incomplete(),
    this.languages = const [],
    this.learningLanguageCode,
    this.supportLanguageCode,
    this.failure,
  });

  final OnboardingStage stage;
  final LearnerLanguageProfile profile;
  final List<SupportedLanguage> languages;
  final String? learningLanguageCode;
  final String? supportLanguageCode;
  final AppFailure? failure;

  bool get isComplete => profile.isComplete;
  bool get canSave =>
      learningLanguageCode != null && supportLanguageCode != null;

  OnboardingState copyWith({
    OnboardingStage? stage,
    LearnerLanguageProfile? profile,
    List<SupportedLanguage>? languages,
    String? learningLanguageCode,
    String? supportLanguageCode,
    bool clearFailure = false,
    AppFailure? failure,
  }) => OnboardingState(
    stage: stage ?? this.stage,
    profile: profile ?? this.profile,
    languages: languages ?? this.languages,
    learningLanguageCode: learningLanguageCode ?? this.learningLanguageCode,
    supportLanguageCode: supportLanguageCode ?? this.supportLanguageCode,
    failure: clearFailure ? null : failure ?? this.failure,
  );
}

sealed class OnboardingEvent {
  const OnboardingEvent();
}

final class OnboardingLoadRequested extends OnboardingEvent {
  const OnboardingLoadRequested();
}

final class OnboardingRetryRequested extends OnboardingEvent {
  const OnboardingRetryRequested();
}

final class LearningLanguageSelected extends OnboardingEvent {
  const LearningLanguageSelected(this.code);
  final String code;
}

final class SupportLanguageSelected extends OnboardingEvent {
  const SupportLanguageSelected(this.code);
  final String code;
}

final class OnboardingSaveRequested extends OnboardingEvent {
  const OnboardingSaveRequested();
}

final class _SessionStatusChanged extends OnboardingEvent {
  const _SessionStatusChanged(this.status);
  final SessionStatus status;
}

class OnboardingBloc extends Bloc<OnboardingEvent, OnboardingState>
    implements Listenable {
  OnboardingBloc({required this.repository, this.session})
    : super(const OnboardingState(stage: OnboardingStage.inactive)) {
    on<OnboardingLoadRequested>(_onLoad);
    on<OnboardingRetryRequested>(_onRetry);
    on<LearningLanguageSelected>(_onLearningSelected);
    on<SupportLanguageSelected>(_onSupportSelected);
    on<OnboardingSaveRequested>(_onSave);
    on<_SessionStatusChanged>(_onSessionStatusChanged);
    _routerSubscription = stream.listen((_) => _notifyListeners());
    session?.addListener(_sessionChanged);
    if (session?.status == SessionStatus.authenticated) {
      add(const OnboardingLoadRequested());
    }
  }

  final OnboardingRepository repository;
  final SessionManager? session;
  final Set<VoidCallback> _listeners = {};
  late final StreamSubscription<OnboardingState> _routerSubscription;
  bool _operationInFlight = false;

  @override
  void addListener(VoidCallback listener) => _listeners.add(listener);

  @override
  void removeListener(VoidCallback listener) => _listeners.remove(listener);

  void _notifyListeners() {
    for (final listener in List<VoidCallback>.of(_listeners)) {
      listener();
    }
  }

  void _sessionChanged() {
    final current = session;
    if (current != null && !isClosed) {
      add(_SessionStatusChanged(current.status));
    }
  }

  void _onSessionStatusChanged(
    _SessionStatusChanged event,
    Emitter<OnboardingState> emit,
  ) {
    if (event.status == SessionStatus.authenticated) {
      if (state.stage == OnboardingStage.inactive) {
        add(const OnboardingLoadRequested());
      }
      return;
    }
    if (event.status == SessionStatus.unauthenticated) {
      emit(const OnboardingState(stage: OnboardingStage.inactive));
    }
  }

  Future<void> _onLoad(
    OnboardingLoadRequested event,
    Emitter<OnboardingState> emit,
  ) => _load(emit);

  Future<void> _onRetry(
    OnboardingRetryRequested event,
    Emitter<OnboardingState> emit,
  ) => _load(emit);

  Future<void> _load(Emitter<OnboardingState> emit) async {
    if (_operationInFlight) return;
    _operationInFlight = true;
    emit(
      state.copyWith(stage: OnboardingStage.loadingProfile, clearFailure: true),
    );
    try {
      final profile = await repository.loadProfile();
      final languages = await repository.loadSupportedLanguages();
      if (session != null && session!.status != SessionStatus.authenticated) {
        emit(const OnboardingState(stage: OnboardingStage.inactive));
        return;
      }
      emit(
        OnboardingState(
          stage: OnboardingStage.editing,
          profile: profile,
          languages: languages,
          learningLanguageCode: profile.learningLanguageCode,
          supportLanguageCode: profile.supportLanguageCode,
        ),
      );
    } on AppFailure catch (failure) {
      emit(state.copyWith(stage: OnboardingStage.error, failure: failure));
    } catch (_) {
      emit(
        state.copyWith(
          stage: OnboardingStage.error,
          failure: const UnknownFailure(),
        ),
      );
    } finally {
      _operationInFlight = false;
    }
  }

  void _onLearningSelected(
    LearningLanguageSelected event,
    Emitter<OnboardingState> emit,
  ) {
    if (state.stage == OnboardingStage.saving) return;
    emit(
      state.copyWith(
        stage: OnboardingStage.editing,
        learningLanguageCode: event.code,
        clearFailure: true,
      ),
    );
  }

  void _onSupportSelected(
    SupportLanguageSelected event,
    Emitter<OnboardingState> emit,
  ) {
    if (state.stage == OnboardingStage.saving) return;
    emit(
      state.copyWith(
        stage: OnboardingStage.editing,
        supportLanguageCode: event.code,
        clearFailure: true,
      ),
    );
  }

  Future<void> _onSave(
    OnboardingSaveRequested event,
    Emitter<OnboardingState> emit,
  ) async {
    if (_operationInFlight) return;
    final learning = state.learningLanguageCode;
    final support = state.supportLanguageCode;
    if (learning == null || support == null) {
      emit(
        state.copyWith(
          stage: OnboardingStage.error,
          failure: const ValidationFailure(
            detail: 'Choose both learning and explanation languages.',
          ),
        ),
      );
      return;
    }
    _operationInFlight = true;
    emit(state.copyWith(stage: OnboardingStage.saving, clearFailure: true));
    try {
      final profile = await repository.saveProfile(
        LanguageSelection(
          learningLanguageCode: learning,
          supportLanguageCode: support,
        ),
      );
      if (session != null && session!.status != SessionStatus.authenticated) {
        emit(const OnboardingState(stage: OnboardingStage.inactive));
        return;
      }
      emit(
        state.copyWith(
          stage: OnboardingStage.saved,
          profile: profile,
          clearFailure: true,
        ),
      );
    } on AppFailure catch (failure) {
      emit(state.copyWith(stage: OnboardingStage.error, failure: failure));
    } catch (_) {
      emit(
        state.copyWith(
          stage: OnboardingStage.error,
          failure: const UnknownFailure(),
        ),
      );
    } finally {
      _operationInFlight = false;
    }
  }

  @override
  Future<void> close() async {
    session?.removeListener(_sessionChanged);
    await _routerSubscription.cancel();
    await super.close();
  }
}
