import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../design_system/components/app_icon.dart';
import '../core/auth/session_manager.dart';
import '../features/auth/presentation/screens/auth_screen.dart';
import '../features/auth/presentation/screens/splash_screen.dart';
import '../features/auth/application/auth_bloc.dart';
import '../features/companion/domain/companion_models.dart';
import '../features/companion/presentation/agent_screen.dart';
import '../features/companion/presentation/roleplay_screen.dart';
import '../features/home/presentation/screens/home_screen.dart';
import '../features/privacy/presentation/privacy_screen.dart';
import '../features/privacy/presentation/profile_screen.dart';
import '../features/progress/presentation/progress_screen.dart';
import '../features/learning_session/presentation/learning_session_screen.dart';
import '../features/onboarding/presentation/screens/onboarding_screen.dart';
import '../features/onboarding/application/onboarding_bloc.dart';
import '../features/review/data/api_quick_review_repository.dart';
import '../features/review/presentation/screens/quick_review_screen.dart';
import '../features/review/presentation/screens/grammar_review_screen.dart';
import '../features/speaking/presentation/jam_screen.dart';
import '../features/words/domain/notebook_review.dart';
import '../features/words/presentation/my_words_screen.dart';
import '../features/words/presentation/notebooks_screen.dart';
import '../features/words/presentation/notebook_screen.dart';
import '../features/words/presentation/notebook_study_screen.dart';
import '../features/words/presentation/word_sets_screen.dart';
import '../features/video/presentation/video_player_screen.dart';
import 'app_shell.dart';

abstract final class AppRoutes {
  static const splash = '/splash';
  static const auth = '/auth';
  static const onboarding = '/onboarding';
  static const home = '/home';
  static const progress = '/progress';
  static const review = '/review';
  static const library = '/library';
  static const libraryVideoDetail = '/library/videos/:libraryItemId';
  static const libraryVideoWatch = '/library/videos/:libraryItemId/watch';
  static const knownCheck =
      '/library/videos/:libraryItemId/known-check/:learningObjectId';
  static const myWords = '/words';
  static const notebooks = '/words/lists';
  static const wordSets = '/words/sets';
  static const examplePractice = '/words/:conceptId/practice';
  static const speakingJam = '/speaking/jam';
  static const agent = '/agent';
  static const privacy = '/privacy';
  static const profile = '/profile';

  static String notebookStudyPath(String id, NotebookStudyMode mode) =>
      '/notebook/${Uri.encodeComponent(id)}/${mode.name}';

  static String libraryVideoPath(String libraryItemId) =>
      '/library/videos/${Uri.encodeComponent(libraryItemId)}';
  static String libraryWatchPath(String libraryItemId, {String? mode}) =>
      '${libraryVideoPath(libraryItemId)}/watch${mode == null ? '' : '?mode=$mode'}';
  static String knownCheckPath(String libraryItemId, String learningObjectId) =>
      '${libraryVideoPath(libraryItemId)}/known-check/${Uri.encodeComponent(learningObjectId)}';
  static String agentPath(
    CompanionEntry entry, {
    String? libraryItemId,
    bool voice = false,
  }) => Uri(
    path: agent,
    queryParameters: {
      'mode': voice ? 'voice' : 'conversation',
      'entry': entry.name,
      if (entry == CompanionEntry.video && libraryItemId != null)
        'item': libraryItemId,
    },
  ).toString();
}

GoRouter buildRouter(
  SessionManager session,
  OnboardingBloc onboarding,
) => GoRouter(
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
    GoRoute(
      path: '/learning-progress',
      redirect: (_, state) =>
          state.uri.replace(path: AppRoutes.progress).toString(),
    ),
    GoRoute(
      path: '/review/quick',
      redirect: (_, state) =>
          state.uri.replace(path: AppRoutes.review).toString(),
    ),
    GoRoute(path: AppRoutes.library, redirect: (_, _) => AppRoutes.home),
    GoRoute(
      path: AppRoutes.libraryVideoDetail,
      redirect: (_, state) => state.uri
          .replace(
            path: AppRoutes.libraryWatchPath(
              state.pathParameters['libraryItemId']!,
            ),
          )
          .toString(),
    ),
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
        contextMs: _contextStart(state.uri.queryParameters['at']),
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
      path: AppRoutes.agent,
      builder: (context, state) {
        final query = state.uri.queryParameters;
        if (query['practice'] == 'roleplay') return const RoleplayScreen();
        final (entry, item) = _agentEntry(query);
        return AgentScreen(
          mode: query['mode'] == 'voice'
              ? AgentMode.voice
              : AgentMode.conversation,
          entry: entry,
          libraryItemId: item,
        );
      },
    ),
    // Links from before the agent was one screen.
    GoRoute(
      path: '/companion',
      redirect: (context, state) =>
          _agentLink(state.uri.queryParameters, voice: false),
    ),
    for (final old in const ['/companion/realtime', '/companion/speak'])
      GoRoute(
        path: old,
        redirect: (context, state) =>
            _agentLink(state.uri.queryParameters, voice: true),
      ),
    GoRoute(
      path: AppRoutes.knownCheck,
      builder: (context, state) => KnownCheckScreen(
        libraryItemId: state.pathParameters['libraryItemId']!,
        learningObjectId: state.pathParameters['learningObjectId']!,
      ),
    ),
    // The one-word example practice was removed (2026-11-05); an old link lands on My words.
    GoRoute(
      path: AppRoutes.examplePractice,
      redirect: (context, state) => AppRoutes.myWords,
    ),
    GoRoute(
      path: '${AppRoutes.notebooks}/:notebookId',
      builder: (context, state) =>
          NotebookScreen(notebookId: state.pathParameters['notebookId']!),
    ),
    GoRoute(
      path: AppRoutes.wordSets,
      builder: (context, state) => WordSetsScreen(
        key: ValueKey(context.watch<SessionManager?>()?.principalId),
      ),
    ),
    GoRoute(
      path: '${AppRoutes.wordSets}/:setKey',
      builder: (context, state) => WordSetsScreen(
        key: ValueKey((
          state.uri,
          context.watch<SessionManager?>()?.principalId,
        )),
        setKey: state.pathParameters['setKey'],
      ),
    ),
    GoRoute(
      path: '/notebook/:notebookId/:mode',
      redirect: (_, state) =>
          NotebookStudyMode.values.any(
            (mode) => mode.name == state.pathParameters['mode'],
          )
          ? null
          : AppRoutes.notebooks,
      builder: (context, state) => NotebookStudyScreen(
        key: ValueKey((
          state.uri,
          context.watch<SessionManager?>()?.principalId,
        )),
        id: state.pathParameters['notebookId']!,
        mode: NotebookStudyMode.values.byName(state.pathParameters['mode']!),
        reviewPlan: switch (state.extra) {
          final NotebookReviewPlan plan
              when plan.scope == state.pathParameters['notebookId'] =>
            plan,
          _ => null,
        },
      ),
    ),
    GoRoute(
      path: AppRoutes.profile,
      builder: (context, state) => Scaffold(
        appBar: AppBar(
          leading: IconButton(
            tooltip: MaterialLocalizations.of(context).backButtonTooltip,
            icon: const AppIcon.named(WebIconName.back),
            onPressed: () =>
                context.canPop() ? context.pop() : context.go(AppRoutes.home),
          ),
        ),
        body: ProfileScreen(
          onSignOut: () =>
              context.read<AuthBloc>().add(const AuthSignOutRequested()),
        ),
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
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: AppRoutes.notebooks,
              builder: (context, state) => const NotebooksScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: AppRoutes.progress,
              builder: (context, state) => const ProgressScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: AppRoutes.myWords,
              builder: (context, state) => MyWordsScreen(
                level: notebookReviewLevel(state.uri.queryParameters['level']),
              ),
            ),
          ],
        ),
        // Keep a pending answer alive across navigation; Review is opened from the notebook.
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: AppRoutes.review,
              builder: (context, state) =>
                  state.uri.queryParameters['mode'] == 'grammar'
                  ? GrammarReviewScreen(
                      vocabularyLocation: state.uri
                          .replace(
                            queryParameters: {
                              ...state.uri.queryParameters,
                              'mode': 'review',
                            },
                          )
                          .toString(),
                    )
                  : QuickReviewScreen(
                      key:
                          state.extra == true ||
                              state.uri.queryParameters.containsKey(
                                'concept_ids',
                              ) ||
                              state.uri.queryParameters['then'] == 'cloze'
                          ? ValueKey(state.uri)
                          : null,
                      conceptIds:
                          state.uri.queryParametersAll['concept_ids']
                              ?.take(ApiQuickReviewRepository.maxConceptIds)
                              .toList() ??
                          const [],
                      thenCloze: state.uri.queryParameters['then'] == 'cloze',
                      scheduled: state.extra == true,
                      mode: state.uri.queryParameters['mode'] ?? 'review',
                      groupId: state.uri.queryParameters['group_id'],
                      questionType:
                          state.uri.queryParameters['question_type'] ?? 'mcq',
                    ),
            ),
          ],
        ),
      ],
    ),
  ],
);

(CompanionEntry, String?) _agentEntry(Map<String, String> query) {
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

String _agentLink(Map<String, String> query, {required bool voice}) {
  final (entry, item) = _agentEntry(query);
  return AppRoutes.agentPath(entry, libraryItemId: item, voice: voice);
}

/// "See in context": a start in milliseconds, or null when absent or not a plain number.
int? _contextStart(String? raw) {
  final value = raw == null ? null : int.tryParse(raw);
  return value != null && value >= 0 ? value : null;
}
