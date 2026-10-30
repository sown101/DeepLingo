import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../core/api/api_client.dart';
import '../core/auth/session_manager.dart';
import '../core/cache/read_cache.dart';
import '../core/l10n/review_strings.dart';
import '../design_system/theme/app_theme.dart';
import '../features/auth/application/auth_bloc.dart';
import '../features/auth/domain/auth_repository.dart';
import '../features/concept/data/api_concept_repository.dart';
import '../features/concept/domain/concept_repository.dart';
import '../features/onboarding/application/onboarding_bloc.dart';
import '../features/onboarding/domain/onboarding_repository.dart';
import '../features/progress/data/api_learner_stats_repository.dart';
import '../features/progress/domain/learning_progress.dart';
import '../features/progress/domain/learner_stats.dart';
import '../features/review/domain/review_forecast.dart';
import '../features/library/domain/library_repository.dart';
import '../features/learning_session/application/learning_session_bloc.dart';
import '../features/learning_session/domain/learning_session_repository.dart';
import '../features/review/application/review_bloc.dart';
import '../features/review/domain/review_repository.dart';
import '../features/shared/activity/data/pending_attempt_store.dart';
import '../features/companion/data/api_companion_repository.dart';
import '../features/words/data/api_words_repository.dart';
import '../features/words/domain/words.dart';
import '../features/companion/domain/companion_repository.dart';
import '../features/plan/data/api_plan_repository.dart';
import '../features/plan/domain/plan_repository.dart';
import '../features/privacy/data/account_data_repository.dart';
import '../features/privacy/data/account_settings_repository.dart';
import '../features/words/data/api_notebooks_repository.dart';
import '../features/speaking/data/api_speaking_repository.dart';
import '../features/speaking/domain/speaking_repository.dart';
import '../features/video/data/api_video_repository.dart';
import '../features/video/domain/video_repository.dart';

class DeepLingoV2App extends StatelessWidget {
  const DeepLingoV2App({
    required this.router,
    required this.session,
    required this.readCache,
    required this.api,
    required this.authRepository,
    required this.onboardingRepository,
    required this.onboardingBloc,
    required this.libraryRepository,
    required this.reviewRepository,
    required this.learningSessionRepository,
    required this.learningProgressRepository,
    this.pendingAttempts,
    super.key,
  });

  final GoRouter router;
  final SessionManager session;
  final ReadCache readCache;
  final ApiClient api;
  final AuthRepository authRepository;
  final OnboardingRepository onboardingRepository;
  final OnboardingBloc onboardingBloc;
  final LibraryRepository libraryRepository;
  final ReviewRepository reviewRepository;
  final LearningSessionRepository learningSessionRepository;
  final LearningProgressRepository learningProgressRepository;
  final PendingAttemptStore? pendingAttempts;

  @override
  Widget build(BuildContext context) => MultiProvider(
    providers: [
      ChangeNotifierProvider<SessionManager>.value(value: session),
      ChangeNotifierProvider<ReadCache>.value(value: readCache),
      RepositoryProvider<ApiClient>.value(value: api),
      RepositoryProvider<AuthRepository>.value(value: authRepository),
      RepositoryProvider<OnboardingRepository>.value(
        value: onboardingRepository,
      ),
      RepositoryProvider<LibraryRepository>.value(value: libraryRepository),
      RepositoryProvider<ReviewRepository>.value(value: reviewRepository),
      RepositoryProvider<PendingAttemptStore>(
        create: (context) =>
            pendingAttempts ??
            PendingAttemptStore(
              session: session,
              storage:
                  context.read<PendingAttemptStorage?>() ??
                  PreferencesPendingAttemptStorage(),
            ),
        dispose: (store) {
          if (pendingAttempts == null) store.dispose();
        },
      ),
      RepositoryProvider<LearningSessionRepository>.value(
        value: learningSessionRepository,
      ),
      RepositoryProvider<LearningProgressRepository>.value(
        value: learningProgressRepository,
      ),
      RepositoryProvider<ConceptRepository>(
        create: (_) => ApiConceptRepository(api),
      ),
      RepositoryProvider<VideoRepository>(
        create: (_) => ApiVideoRepository(api),
      ),
      RepositoryProvider<SpeakingRepository>(
        create: (_) => ApiSpeakingRepository(api),
      ),
      RepositoryProvider<CompanionRepository>(
        create: (_) => ApiCompanionRepository(api),
      ),
      RepositoryProvider<WordsRepository>(
        create: (_) => ApiWordsRepository(api),
      ),
      RepositoryProvider<StudyPlanRepository>(
        create: (_) => ApiStudyPlanRepository(api),
      ),
      RepositoryProvider<AccountSettingsRepository>(
        create: (_) => AccountSettingsRepository(api),
      ),
      RepositoryProvider<ApiNotebooksRepository>(
        create: (_) => ApiNotebooksRepository(api),
      ),
      RepositoryProvider<AccountDataRepository>(
        create: (_) => ApiAccountDataRepository(api),
      ),
      RepositoryProvider<ApiLearnerStatsRepository>(
        create: (_) => ApiLearnerStatsRepository(api),
      ),
      RepositoryProvider<LearnerStatsRepository>(
        create: (context) => context.read<ApiLearnerStatsRepository>(),
      ),
      RepositoryProvider<ReviewForecastRepository>(
        create: (context) => context.read<ApiLearnerStatsRepository>(),
      ),
    ],
    child: MultiBlocProvider(
      providers: [
        BlocProvider(create: (context) => AuthBloc(repository: authRepository)),
        BlocProvider<OnboardingBloc>.value(value: onboardingBloc),
        BlocProvider(
          create: (_) =>
              ReviewBloc(repository: reviewRepository, session: session),
        ),
        BlocProvider(
          create: (_) => LearningSessionBloc(
            repository: learningSessionRepository,
            session: session,
          ),
        ),
      ],
      child: BlocBuilder<OnboardingBloc, OnboardingState>(
        builder: (context, state) => MaterialApp.router(
          locale: Locale(
            session.status == SessionStatus.authenticated &&
                    state.profile.supportLanguageCode == 'vi'
                ? 'vi'
                : 'en',
          ),
          supportedLocales: const [Locale('en'), Locale('vi')],
          localizationsDelegates: const [
            ReviewStrings.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          title: 'DeepLingo V2',
          theme: AppTheme.lightTheme,
          darkTheme: AppTheme.darkTheme,
          // Locked to light until a dark design exists (owner decision 2026-10-14).
          themeMode: ThemeMode.light,
          routerConfig: router,
        ),
      ),
    ),
  );
}
