import 'package:flutter/foundation.dart';
import 'package:go_router/go_router.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../core/auth/session_manager.dart';
import '../features/auth/presentation/screens/auth_screen.dart';
import '../features/auth/presentation/screens/splash_screen.dart';
import '../features/auth/application/auth_bloc.dart';
import '../features/companion/domain/companion_models.dart';
import '../features/companion/presentation/companion_memory_screen.dart';
import '../features/companion/presentation/companion_screen.dart';
import '../features/companion/presentation/realtime_screen.dart';
import '../features/home/presentation/screens/home_screen.dart';
import '../features/privacy/presentation/privacy_screen.dart';
import '../features/privacy/presentation/profile_screen.dart';
import '../features/library/presentation/screens/library_screen.dart';
import '../features/library/presentation/screens/video_detail_screen.dart';
import '../features/learning_session/presentation/learning_session_screen.dart';
import '../features/onboarding/presentation/screens/onboarding_screen.dart';
import '../features/onboarding/application/onboarding_bloc.dart';
import '../features/progress/presentation/progress_screen.dart';
import '../features/review/presentation/screens/quick_review_screen.dart';
import '../features/review/presentation/screens/grammar_review_screen.dart';
import '../features/speaking/presentation/jam_screen.dart';
import '../features/words/presentation/my_words_screen.dart';
import '../features/words/presentation/notebooks_screen.dart';
import '../features/words/presentation/notebook_screen.dart';
import '../features/video/presentation/video_player_screen.dart';
import 'app_shell.dart';

abstract final class AppRoutes {
  static const splash = '/splash';
  static const auth = '/auth';
  static const onboarding = '/onboarding';
  static const home = '/home';
  static const progress = '/learning-progress';
  static const review = '/review';
  static const reviewSession = '/review/session/:sessionId';
  static const video = '/video/:videoId';
  static const library = '/library';
  static const libraryVideoDetail = '/library/videos/:libraryItemId';
  static const libraryVideoWatch = '/library/videos/:libraryItemId/watch';
  static const libraryVideoPractice = '/library/videos/:libraryItemId/practice';
  static const knownCheck =
      '/library/videos/:libraryItemId/known-check/:learningObjectId';
  static const myWords = '/words';
  static const notebooks = '/words/lists';
  static const examplePractice = '/words/:conceptId/practice';
  static const speakingJam = '/speaking/jam';
  static const companion = '/companion';
  static const companionMemory = '/companion/memory';
  static const companionRealtime = '/companion/realtime';
  static const privacy = '/privacy';
  static const profile = '/profile';

  static String libraryVideoPath(String libraryItemId) =>
      '/library/videos/${Uri.encodeComponent(libraryItemId)}';
  static String libraryWatchPath(String libraryItemId, {String? mode}) =>
      '${libraryVideoPath(libraryItemId)}/watch${mode == null ? '' : '?mode=$mode'}';
  static String knownCheckPath(String libraryItemId, String learningObjectId) =>
      '${libraryVideoPath(libraryItemId)}/known-check/${Uri.encodeComponent(learningObjectId)}';
  static String examplePracticePath(String conceptId) =>
      '/words/${Uri.encodeComponent(conceptId)}/practice';
  static String libraryPracticePath(String libraryItemId) =>
      '${libraryVideoPath(libraryItemId)}/practice';
  static String companionPath(
    CompanionEntry entry, {
    String? libraryItemId,
    bool realtime = false,
  }) =>
      Uri(
        path: realtime ? companionRealtime : companion,
        queryParameters: {
          'entry': entry.name,
          if (entry == CompanionEntry.video && libraryItemId != null)
            'item': libraryItemId,
        },
      ).toString();
}

GoRouter buildRouter(SessionManager session, OnboardingBloc onboarding) =>
    GoRouter(
      initialLocation: AppRoutes.splash,
      refreshListenable: Listenable.merge([session, onboarding]),
      redirect: (context, state) {
        final path = state.uri.path;
        if (session.status == SessionStatus.restoring) {
          return path == AppRoutes.splash ? null : AppRoutes.splash;
        }
        if (session.status == SessionStatus.unauthenticated) {
          return path == AppRoutes.auth ? null : AppRoutes.auth;
        }
        if (!onboarding.state.isComplete) {
          return path == AppRoutes.onboarding ? null : AppRoutes.onboarding;
        }
        if (path == AppRoutes.splash ||
            path == AppRoutes.auth ||
            path == AppRoutes.onboarding) {
          return AppRoutes.home;
        }
        return null;
      },
      routes: [
        GoRoute(path: '/progress', redirect: (_, _) => AppRoutes.home),
        GoRoute(
          path: AppRoutes.splash,
          builder: (context, state) => SplashScreen(sessionManager: session),
        ),
        GoRoute(
          path: AppRoutes.auth,
          builder: (context, state) => const AuthScreen(),
        ),
        GoRoute(
          path: AppRoutes.onboarding,
          builder: (context, state) => const OnboardingScreen(),
        ),
        GoRoute(
          path: AppRoutes.libraryVideoWatch,
          builder: (context, state) => VideoPlayerScreen(
            libraryItemId: state.pathParameters['libraryItemId']!,
            initialMode: WatchMode.parse(state.uri.queryParameters['mode']),
          ),
        ),
        GoRoute(
          path: AppRoutes.speakingJam,
          builder: (context, state) => const JamScreen(),
        ),
        GoRoute(
          path: AppRoutes.privacy,
          builder: (context, state) => const PrivacyScreen(),
        ),
        GoRoute(
          path: AppRoutes.companionMemory,
          builder: (context, state) => const CompanionMemoryScreen(),
        ),
        GoRoute(
          path: AppRoutes.companionRealtime,
          builder: (context, state) {
            final (entry, item) = _companionEntry(state.uri.queryParameters);
            return RealtimeScreen(entry: entry, libraryItemId: item);
          },
        ),
        GoRoute(
          path: AppRoutes.companion,
          builder: (context, state) {
            final query = state.uri.queryParameters;
            final entry = CompanionEntry.values.firstWhere(
              (value) => value.name == query['entry'],
              orElse: () => CompanionEntry.home,
            );
            final item = query['item'];
            return CompanionScreen(
              entry: entry == CompanionEntry.video && item == null
                  ? CompanionEntry.home
                  : entry,
              libraryItemId: entry == CompanionEntry.video ? item : null,
            );
          },
        ),
        GoRoute(
          path: AppRoutes.knownCheck,
          builder: (context, state) => KnownCheckScreen(
            libraryItemId: state.pathParameters['libraryItemId']!,
            learningObjectId: state.pathParameters['learningObjectId']!,
          ),
        ),
        GoRoute(
          path: AppRoutes.examplePractice,
          builder: (context, state) => ExamplePracticeScreen(
            conceptId: state.pathParameters['conceptId']!,
          ),
        ),
        GoRoute(
          path: AppRoutes.notebooks,
          builder: (context, state) => const NotebooksScreen(),
        ),
        GoRoute(
          path: '${AppRoutes.notebooks}/:notebookId',
          builder: (context, state) => NotebookScreen(
            notebookId: state.pathParameters['notebookId']!,
          ),
        ),
        GoRoute(
          path: AppRoutes.myWords,
          builder: (context, state) => const MyWordsScreen(),
        ),
        GoRoute(
          path: AppRoutes.libraryVideoPractice,
          builder: (context, state) => LearningSessionScreen(
            libraryItemId: state.pathParameters['libraryItemId']!,
          ),
        ),
        StatefulShellRoute.indexedStack(
          // Tabs keep their screens (and loaded data) alive across switches.
          builder: (context, state, navigationShell) =>
              AppShell(navigationShell: navigationShell),
          branches: [
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: AppRoutes.home,
                  builder: (context, state) => const HomeScreen(),
                ),
                GoRoute(
                  path: AppRoutes.video,
                  builder: (context, state) =>
                      const StructuralPage('Video · later'),
                ),
              ],
            ),
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: AppRoutes.review,
                  builder: (context, state) => state.uri.queryParameters['mode'] == 'grammar'
                    ? GrammarReviewScreen(vocabularyLocation: state.uri.replace(queryParameters: {
                        ...state.uri.queryParameters, 'mode': 'review',
                      }).toString())
                    : QuickReviewScreen(
                    mode: state.uri.queryParameters['mode'] ?? 'review',
                    groupId: state.uri.queryParameters['group_id'],
                    questionType: state.uri.queryParameters['question_type'] ?? 'mcq',
                  ),
                ),
                GoRoute(
                  path: AppRoutes.reviewSession,
                  builder: (context, state) => const QuickReviewScreen(),
                ),
              ],
            ),
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: AppRoutes.library,
                  builder: (context, state) => const LibraryScreen(),
                  routes: [
                    // Nested so returning from a video keeps the Library list.
                    GoRoute(
                      path: 'videos/:libraryItemId',
                      builder: (context, state) => VideoDetailScreen(
                        libraryItemId: state.pathParameters['libraryItemId']!,
                      ),
                    ),
                  ],
                ),
              ],
            ),
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: AppRoutes.progress,
                  builder: (context, state) => ProgressScreen(
                    languageCode: state.uri.queryParameters['language'],
                    libraryItemId: state.uri.queryParameters['video'],
                  ),
                ),
              ],
            ),
            StatefulShellBranch(
              routes: [
                GoRoute(
                  path: AppRoutes.profile,
                  builder: (context, state) => ProfileScreen(
                    onSignOut: () => context.read<AuthBloc>().add(
                      const AuthSignOutRequested(),
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ],
    );

(CompanionEntry, String?) _companionEntry(Map<String, String> query) {
  final entry = CompanionEntry.values.firstWhere(
    (value) => value.name == query['entry'],
    orElse: () => CompanionEntry.home,
  );
  final item = query['item'];
  if (entry == CompanionEntry.video && item == null) {
    return (CompanionEntry.home, null);
  }
  return (entry, entry == CompanionEntry.video ? item : null);
}
