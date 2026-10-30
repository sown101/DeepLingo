import 'package:deeplingo_app/features/auth/presentation/widgets/auth_header.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/auth/application/auth_bloc.dart';
import 'package:deeplingo_app/features/auth/data/session_auth_repository.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learning_progress.dart';
import 'package:deeplingo_app/features/review/application/review_bloc.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../features/onboarding/fakes.dart';
import '../features/library/fakes.dart';
import '../support/home_progress_fakes.dart';
import '../support/quick_review_fixture.dart';

class RouterSession extends SessionManager {
  RouterSession({this.token, this.current = SessionStatus.restoring});
  String? token;
  SessionStatus current;

  @override
  String? get accessToken => token;
  @override
  SessionStatus get status => current;
  @override
  Future<void> restore() async {
    current = token == null
        ? SessionStatus.unauthenticated
        : SessionStatus.authenticated;
    notifyListeners();
  }

  @override
  Future<void> signIn({required String email, required String password}) async {
    token = 'valid-jwt';
    current = SessionStatus.authenticated;
    notifyListeners();
  }

  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async {
    await signIn(email: email, password: password);
    return SessionSignUpOutcome.authenticated;
  }

  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> signOut() async => invalidate();
  @override
  Future<void> invalidate() async {
    token = null;
    current = SessionStatus.unauthenticated;
    notifyListeners();
  }
}

typedef RouterApp = ({
  AuthBloc authBloc,
  OnboardingBloc onboardingBloc,
  ReviewBloc reviewBloc,
  FakeOnboardingRepository onboardingRepository,
  GoRouter router,
});

class RouterReviewRepository implements ReviewRepository {
  @override
  Future<ReviewAssessmentFeedback> assessAttempt(String attemptId) =>
      throw UnimplementedError();

  @override
  Future<ReviewSessionSnapshot> getNextActivity(String sessionId) =>
      throw UnimplementedError();

  @override
  Future<ReviewSessionSnapshot> getSessionState(String sessionId) =>
      throw UnimplementedError();

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async =>
      const ReviewQueuePreview(
        availableCount: 0,
        dueCount: 0,
        overdueCount: 0,
        newCount: 0,
      );

  @override
  Future<ReviewSessionSnapshot> startOrResume({int maxItems = 10}) async =>
      const ReviewSessionSnapshot(
        status: ReviewSessionStatus.nothingDue,
        progress: ReviewProgress.empty(),
      );

  @override
  Future<AttemptReceipt> submitAttempt(
    String sessionActivityId,
    ReviewAnswer answer,
  ) => throw UnimplementedError();

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) => null;
}

void main() {
  Future<void> pumpNavigation(WidgetTester tester) async {
    for (var frame = 0; frame < 10; frame++) {
      await tester.pump(const Duration(milliseconds: 100));
      await tester.runAsync(() => Future<void>.delayed(Duration.zero));
    }
  }

  Future<void> disposeRouterApp(WidgetTester tester, RouterApp app) async {
    await tester.pumpWidget(const SizedBox.shrink());
    app.router.dispose();
    await tester.runAsync(app.authBloc.close);
    await tester.runAsync(app.onboardingBloc.close);
    await tester.runAsync(app.reviewBloc.close);
  }

  Future<RouterApp> pumpRouter(
    WidgetTester tester,
    RouterSession session, {
    LearnerLanguageProfile profile = const LearnerLanguageProfile.incomplete(),
    AppFailure? loadFailure,
  }) async {
    final authRepository = SessionAuthRepository(session);
    final authBloc = AuthBloc(repository: authRepository);
    final onboardingRepository = FakeOnboardingRepository()
      ..profile = profile
      ..loadFailure = loadFailure;
    final onboardingBloc = OnboardingBloc(
      repository: onboardingRepository,
      session: session,
    );
    final reviewRepository = RouterReviewRepository();
    final reviewBloc = ReviewBloc(repository: reviewRepository);
    final router = buildRouter(session, onboardingBloc);
    await tester.pumpWidget(
      MultiRepositoryProvider(
        providers: [
          RepositoryProvider<ReviewRepository>.value(value: reviewRepository),
          RepositoryProvider<LibraryRepository>.value(
            value: FakeLibraryRepository(),
          ),
          RepositoryProvider<StudyPlanRepository>.value(value: HomeTestPlan()),
          RepositoryProvider<LearningProgressRepository>.value(
            value: ProgressTestRepository(),
          ),
        ],
        child: MultiBlocProvider(
          providers: [
            BlocProvider<AuthBloc>.value(value: authBloc),
            BlocProvider<OnboardingBloc>.value(value: onboardingBloc),
            BlocProvider<ReviewBloc>.value(value: reviewBloc),
          ],
          child: MaterialApp.router(routerConfig: router),
        ),
      ),
    );
    await tester.pump();
    return (
      authBloc: authBloc,
      onboardingBloc: onboardingBloc,
      reviewBloc: reviewBloc,
      onboardingRepository: onboardingRepository,
      router: router,
    );
  }

  testWidgets(
    'restoring stays on splash then signed-out restore goes to auth',
    (tester) async {
      final session = RouterSession();
      final app = await pumpRouter(tester, session);
      expect(find.text('Restoring session'), findsOneWidget);
      await session.restore();
      await pumpNavigation(tester);
      expect(find.byType(AuthHeader), findsOneWidget);
      await disposeRouterApp(tester, app);
    },
  );

  testWidgets('signed-in incomplete learner goes to onboarding', (
    tester,
  ) async {
    final session = RouterSession(token: 'persisted-jwt');
    final app = await pumpRouter(tester, session);
    await session.restore();
    await pumpNavigation(tester);
    expect(find.text('What language are you learning?'), findsOneWidget);
    expect(find.text('Preview · Backend contract pending'), findsNothing);
    await disposeRouterApp(tester, app);
  });

  testWidgets('restart with complete profile restores directly to home', (
    tester,
  ) async {
    final session = RouterSession(token: 'persisted-jwt');
    final app = await pumpRouter(
      tester,
      session,
      profile: const LearnerLanguageProfile(
        learningLanguageCode: 'ja',
        supportLanguageCode: 'vi',
        isComplete: true,
      ),
    );
    await session.restore();
    await pumpNavigation(tester);
    expect(find.text('Home'), findsWidgets);
    await disposeRouterApp(tester, app);
  });

  testWidgets('profile network failure stays authenticated with retry UI', (
    tester,
  ) async {
    final session = RouterSession(token: 'persisted-jwt');
    final app = await pumpRouter(
      tester,
      session,
      loadFailure: const NetworkFailure(),
    );
    await session.restore();
    await pumpNavigation(tester);
    expect(find.text('Unable to load your languages'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
    expect(session.status, SessionStatus.authenticated);
    await disposeRouterApp(tester, app);
  });

  testWidgets('sign-in loads profile and routes incomplete learner', (
    tester,
  ) async {
    final session = RouterSession(current: SessionStatus.unauthenticated);
    final app = await pumpRouter(tester, session);
    await pumpNavigation(tester);
    expect(find.byType(AuthHeader), findsOneWidget);
    app.authBloc.add(
      const AuthSignInRequested(
        email: 'learner@example.com',
        password: 'secret12',
      ),
    );
    await pumpNavigation(tester);
    expect(find.text('What language are you learning?'), findsOneWidget);
    await disposeRouterApp(tester, app);
  });

  testWidgets('saving onboarding redirects to home', (tester) async {
    final session = RouterSession(
      token: 'valid-jwt',
      current: SessionStatus.authenticated,
    );
    final app = await pumpRouter(tester, session);
    await pumpNavigation(tester);
    app.onboardingBloc.add(const LearningLanguageSelected('ja'));
    app.onboardingBloc.add(const SupportLanguageSelected('vi'));
    await pumpNavigation(tester);
    app.onboardingBloc.add(const OnboardingSaveRequested());
    await pumpNavigation(tester);
    expect(find.text('Home'), findsWidgets);
    await disposeRouterApp(tester, app);
  });

  testWidgets('sign-out from complete shell returns to auth', (tester) async {
    final session = RouterSession(
      token: 'valid-jwt',
      current: SessionStatus.authenticated,
    );
    final app = await pumpRouter(
      tester,
      session,
      profile: const LearnerLanguageProfile(
        learningLanguageCode: 'ja',
        supportLanguageCode: 'vi',
        isComplete: true,
      ),
    );
    await pumpNavigation(tester);
    expect(find.text('Home'), findsWidgets);
    app.router.go(AppRoutes.profile);
    await pumpNavigation(tester);
    await tester.tap(find.text('Sign out'));
    await pumpNavigation(tester);
    expect(find.byType(AuthHeader), findsOneWidget);
    await disposeRouterApp(tester, app);
  });

  testWidgets('complete-profile learner can enter real review route', (
    tester,
  ) async {
    final fixture = QuickReviewFixture();
    await fixture.pump(tester);
    expect(
      fixture.router.routeInformationProvider.value.uri.path,
      AppRoutes.review,
    );
    expect(find.text('Ôn nhanh'), findsOneWidget);
    expect(find.text('tea?'), findsOneWidget);
    expect(
      fixture.calls.any(
        (r) =>
            r.url.path.endsWith('/quick-review/sessions') && r.method == 'POST',
      ),
      isTrue,
    );
    await tapReview(tester, 'option-0');
    await tapReview(tester, 'answer-submit');
    expect(fixture.answers.values.single['raw_response'], {
      'selected_option': 0,
    });
    expect(find.text('Chưa đúng'), findsOneWidget);
    expect(
      fixture.calls.any(
        (r) =>
            r.url.path.contains('review-sessions') ||
            r.url.path.contains('/attempts'),
      ),
      isFalse,
    );
    await fixture.dispose(tester);
  });

  testWidgets('the retired progress path redirects to Home', (tester) async {
    final session = RouterSession(
      token: 'valid-jwt',
      current: SessionStatus.authenticated,
    );
    final app = await pumpRouter(
      tester,
      session,
      profile: const LearnerLanguageProfile(
        learningLanguageCode: 'en',
        supportLanguageCode: 'vi',
        isComplete: true,
      ),
    );
    await pumpNavigation(tester);
    app.router.go('/progress');
    await pumpNavigation(tester);
    expect(app.router.routeInformationProvider.value.uri.path, AppRoutes.home);
    expect(find.byKey(const Key('home-plan-intro')), findsOneWidget);
    await disposeRouterApp(tester, app);
  });
}
