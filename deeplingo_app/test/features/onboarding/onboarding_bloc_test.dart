import 'dart:async';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes.dart';

void main() {
  late FakeOnboardingRepository repository;
  late OnboardingBloc bloc;

  setUp(() {
    repository = FakeOnboardingRepository();
    bloc = OnboardingBloc(repository: repository);
  });

  tearDown(() => bloc.close());

  test(
    'loading incomplete profile enters editing with backend languages',
    () async {
      final states = expectLater(
        bloc.stream,
        emitsInOrder([
          isA<OnboardingState>().having(
            (state) => state.stage,
            'stage',
            OnboardingStage.loadingProfile,
          ),
          isA<OnboardingState>()
              .having((state) => state.stage, 'stage', OnboardingStage.editing)
              .having((state) => state.isComplete, 'complete', isFalse),
        ]),
      );

      bloc.add(const OnboardingLoadRequested());
      await states;

      expect(bloc.state.languages, testLanguages);
    },
  );

  test('loading complete profile exposes authoritative completion', () async {
    repository.profile = const LearnerLanguageProfile(
      learningLanguageCode: 'ja',
      supportLanguageCode: 'vi',
      isComplete: true,
    );
    bloc.add(const OnboardingLoadRequested());

    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>().having(
          (state) => state.isComplete,
          'complete',
          isTrue,
        ),
      ),
    );

    expect(bloc.state.learningLanguageCode, 'ja');
    expect(bloc.state.supportLanguageCode, 'vi');
  });

  test('editing saves both selections and becomes saved', () async {
    bloc.add(const OnboardingLoadRequested());
    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>().having(
          (state) => state.stage,
          'stage',
          OnboardingStage.editing,
        ),
      ),
    );
    bloc.add(const LearningLanguageSelected('ja'));
    bloc.add(const SupportLanguageSelected('vi'));
    await Future<void>.delayed(Duration.zero);
    final states = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<OnboardingState>().having(
          (state) => state.stage,
          'stage',
          OnboardingStage.saving,
        ),
        isA<OnboardingState>()
            .having((state) => state.stage, 'stage', OnboardingStage.saved)
            .having((state) => state.isComplete, 'complete', isTrue),
      ]),
    );

    bloc.add(const OnboardingSaveRequested());
    await states;

    expect(repository.savedSelection?.learningLanguageCode, 'ja');
    expect(repository.savedSelection?.supportLanguageCode, 'vi');
  });

  test('save failure remains authenticated and can retry loading', () async {
    repository.saveFailure = const NetworkFailure();
    bloc.add(const OnboardingLoadRequested());
    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>().having(
          (state) => state.stage,
          'stage',
          OnboardingStage.editing,
        ),
      ),
    );
    bloc.add(const LearningLanguageSelected('ja'));
    bloc.add(const SupportLanguageSelected('vi'));
    await Future<void>.delayed(Duration.zero);
    bloc.add(const OnboardingSaveRequested());
    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>()
            .having((state) => state.stage, 'stage', OnboardingStage.error)
            .having((state) => state.failure, 'failure', isA<NetworkFailure>()),
      ),
    );

    repository.saveFailure = null;
    bloc.add(const OnboardingRetryRequested());
    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>().having(
          (state) => state.stage,
          'stage',
          OnboardingStage.editing,
        ),
      ),
    );

    expect(repository.loadProfileCalls, 2);
  });

  test('duplicate save is blocked while request is in flight', () async {
    final completion = Completer<void>();
    final slowRepository = _SlowRepository(completion.future);
    await bloc.close();
    bloc = OnboardingBloc(repository: slowRepository);
    bloc.add(const OnboardingLoadRequested());
    await expectLater(
      bloc.stream,
      emitsThrough(
        isA<OnboardingState>().having(
          (state) => state.stage,
          'stage',
          OnboardingStage.editing,
        ),
      ),
    );
    bloc.add(const LearningLanguageSelected('ja'));
    bloc.add(const SupportLanguageSelected('vi'));
    await Future<void>.delayed(Duration.zero);

    bloc.add(const OnboardingSaveRequested());
    bloc.add(const OnboardingSaveRequested());
    await Future<void>.delayed(Duration.zero);
    expect(slowRepository.saveCalls, 1);
    completion.complete();
  });
}

class _SlowRepository extends FakeOnboardingRepository {
  _SlowRepository(this.pending);

  final Future<void> pending;

  @override
  Future<LearnerLanguageProfile> saveProfile(
    LanguageSelection selection,
  ) async {
    saveCalls++;
    await pending;
    return LearnerLanguageProfile(
      learningLanguageCode: selection.learningLanguageCode,
      supportLanguageCode: selection.supportLanguageCode,
      isComplete: true,
    );
  }
}
