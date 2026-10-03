import 'dart:async';
import 'package:deeplingo_app/app/app_shell.dart';
import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_skill.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:integration_test/integration_test.dart';

import '../test/features/library/fakes.dart';

class _CaptureReviewRepo extends Fake implements ReviewRepository {
  _CaptureReviewRepo({this.available = 2});
  int available;

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async {
    return ReviewQueuePreview(
      availableCount: available,
      dueCount: available,
      overdueCount: 0,
      newCount: 0,
    );
  }
}

class _CaptureProgressRepo implements ProgressRepository {
  @override
  Future<List<LearnerSkillState>> loadSkills() async => const [
    LearnerSkillState(
      languageCode: 'ja',
      skill: LearnerSkill.listening,
      score: 0.8,
      confidence: 0.85,
      sampleCount: 4,
    ),
  ];
}

Widget _buildVisualApp({required _CaptureReviewRepo reviewRepo}) {
  final router = GoRouter(
    initialLocation: AppRoutes.home,
    routes: [
      ShellRoute(
        builder: (context, state, child) => AppShell(child: child),
        routes: [
          GoRoute(
            path: AppRoutes.home,
            builder: (context, state) => const HomeScreen(),
          ),
          GoRoute(
            path: AppRoutes.review,
            builder: (context, state) => const Scaffold(body: Center(child: Text('Review Flow'))),
          ),
          GoRoute(
            path: AppRoutes.library,
            builder: (context, state) => const Scaffold(body: Center(child: Text('Library Flow'))),
          ),
          GoRoute(
            path: AppRoutes.progress,
            builder: (context, state) => const Scaffold(body: Center(child: Text('Progress Flow'))),
          ),
          GoRoute(
            path: AppRoutes.profile,
            builder: (context, state) => const Scaffold(body: Center(child: Text('Profile Flow'))),
          ),
        ],
      ),
    ],
  );

  return MultiRepositoryProvider(
    providers: [
      RepositoryProvider<ReviewRepository>.value(
        value: reviewRepo,
      ),
      RepositoryProvider<LibraryRepository>.value(
        value: FakeLibraryRepository()..library = [libraryDetail()],
      ),
      RepositoryProvider<ProgressRepository>.value(
        value: _CaptureProgressRepo(),
      ),
    ],
    child: MaterialApp.router(
      theme: AppTheme.lightTheme,
      routerConfig: router,
    ),
  );
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Capture Home screen on live Android emulator', (tester) async {
    final reviewRepo = _CaptureReviewRepo(available: 2);
    await tester.pumpWidget(_buildVisualApp(reviewRepo: reviewRepo));
    await tester.pumpAndSettle();

    // Stage 1: Home Screen with Review Due (Review CTA is primary)
    // Hold frame for 25 seconds for live ADB screencap
    for (int i = 0; i < 50; i++) {
      await tester.pump(const Duration(milliseconds: 500));
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }

    expect(find.text('Your next step'), findsOneWidget);
  });
}
