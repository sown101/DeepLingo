import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/domain/language_selection.dart';
import 'package:deeplingo_app/features/plan/domain/plan_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'router_test.dart' show RouterSession;
import '../features/library/fakes.dart';
import '../features/onboarding/fakes.dart';
import '../support/home_progress_fakes.dart';

void main() {
  testWidgets(
    'Home owns videos and navigation shows Home, Notebook, Tata and Progress',
    (tester) async {
      final session = RouterSession(
        token: 'test-jwt',
        current: SessionStatus.authenticated,
      );
      final onboarding = OnboardingBloc(
        repository: FakeOnboardingRepository()
          ..profile = const LearnerLanguageProfile(
            learningLanguageCode: 'en',
            supportLanguageCode: 'vi',
            isComplete: true,
          ),
        session: session,
      );
      final library = FakeLibraryRepository()
        ..library = [
          libraryDetail(
            status: VideoProcessingStatus.ready,
            title: 'My saved video',
          ),
        ];
      final router = buildRouter(session, onboarding);
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<LibraryRepository>.value(value: library),
            Provider<StudyPlanRepository>.value(value: HomeTestPlan(items: [])),
          ],
          child: MaterialApp.router(routerConfig: router),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byTooltip('Notebook'), findsOneWidget);
      expect(find.byTooltip('Tata'), findsOneWidget);
      expect(find.byTooltip('Progress'), findsOneWidget);
      expect(find.byIcon(Icons.local_library_outlined), findsNothing);
      expect(find.byIcon(Icons.auto_stories_outlined), findsNothing);
      expect(find.byKey(const Key('home-video-url')), findsOneWidget);
      router.go(AppRoutes.library);
      await tester.pumpAndSettle();
      expect(router.routeInformationProvider.value.uri.path, AppRoutes.home);
      await tester.pumpWidget(const SizedBox.shrink());
      router.dispose();
      await tester.runAsync(onboarding.close);
      session.dispose();
    },
  );
}
