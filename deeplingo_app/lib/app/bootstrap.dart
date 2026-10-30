import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:supabase_flutter/supabase_flutter.dart';

import '../core/api/api_client.dart';
import '../core/auth/supabase_session_manager.dart';
import '../core/cache/read_cache.dart';
import '../core/config/app_config.dart';
import '../features/auth/data/session_auth_repository.dart';
import '../features/onboarding/application/onboarding_bloc.dart';
import '../features/onboarding/data/api_onboarding_repository.dart';
import '../features/library/data/api_library_repository.dart';
import '../features/learning_session/data/api_learning_session_repository.dart';
import '../features/review/data/api_review_repository.dart';
import '../features/shared/activity/data/pending_attempt_store.dart';
import '../features/progress/data/api_learning_progress_repository.dart';
import 'app.dart';
import 'router.dart';

Future<void> bootstrap() async {
  final config = AppConfig.fromEnvironment();
  if (!config.isConfigured) {
    runApp(
      const MaterialApp(
        home: Scaffold(
          body: Center(
            child: Text(
              'V2 build configuration missing: provide API URL, Supabase URL and publishable key.',
            ),
          ),
        ),
      ),
    );
    return;
  }
  await Supabase.initialize(
    url: config.supabaseUrl,
    publishableKey: config.supabasePublishableKey,
  );
  final session = SupabaseSessionManager(Supabase.instance.client);
  final readCache = ReadCache(session);
  final api = ApiClient(
    baseUrl: config.apiBaseUrl,
    session: session,
    httpClient: http.Client(),
    onWrite: readCache.markAllStale,
  );
  final authRepository = SessionAuthRepository(session);
  final onboardingRepository = ApiOnboardingRepository(api);
  final libraryRepository = ApiLibraryRepository(api, cache: readCache);
  final pendingAttempts = PendingAttemptStore(
    session: session,
    storage: PreferencesPendingAttemptStorage(),
  );
  final reviewRepository = ApiReviewRepository(
    api,
    pending: pendingAttempts,
    cache: readCache,
  );
  final learningSessionRepository = ApiLearningSessionRepository(
    api,
    pending: pendingAttempts,
  );
  final learningProgressRepository = ApiLearningProgressRepository(api);
  final onboardingBloc = OnboardingBloc(
    repository: onboardingRepository,
    session: session,
  );
  final router = buildRouter(session, onboardingBloc);
  runApp(
    DeepLingoV2App(
      router: router,
      session: session,
      readCache: readCache,
      api: api,
      authRepository: authRepository,
      onboardingRepository: onboardingRepository,
      onboardingBloc: onboardingBloc,
      libraryRepository: libraryRepository,
      reviewRepository: reviewRepository,
      learningSessionRepository: learningSessionRepository,
      learningProgressRepository: learningProgressRepository,
      pendingAttempts: pendingAttempts,
    ),
  );
  await session.restore();
}
