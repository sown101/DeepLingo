import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/home/presentation/screens/home_screen.dart';
import 'package:deeplingo_app/features/library/domain/library_repository.dart';
import 'package:deeplingo_app/features/progress/domain/learner_skill.dart';
import 'package:deeplingo_app/features/progress/presentation/progress_screen.dart';
import 'package:deeplingo_app/features/review/domain/review_models.dart';
import 'package:deeplingo_app/features/review/domain/review_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../library/fakes.dart';

class _Reviews extends Fake implements ReviewRepository {
  int calls = 0;
  int available = 0;
  bool failOnce = false;
  Completer<ReviewQueuePreview>? pending;

  @override
  Future<ReviewQueuePreview> previewQueue({int maxItems = 10}) async {
    calls++;
    if (failOnce) {
      failOnce = false;
      throw const ServerFailure();
    }
    if (pending case final wait?) return wait.future;
    return ReviewQueuePreview(
      availableCount: available,
      dueCount: available,
      overdueCount: 0,
      newCount: 0,
    );
  }

  @override
  ReviewQueuePreview? cachedPreview({int maxItems = 10}) => null;
}

class _Progress implements ProgressRepository {
  List<LearnerSkillState> skills = [];
  int calls = 0;
  bool failOnce = false;

  @override
  Future<List<LearnerSkillState>> loadSkills() async {
    calls++;
    if (failOnce) {
      failOnce = false;
      throw const NetworkFailure();
    }
    return skills;
  }

  @override
  List<LearnerSkillState>? get cachedSkills => null;
}

LearnerSkillState _skill(LearnerSkill skill, int samples) => LearnerSkillState(
  languageCode: 'ja',
  skill: skill,
  score: samples == 0 ? 0 : 0.6,
  confidence: samples == 0 ? 0 : 0.5,
  sampleCount: samples,
);

Future<GoRouter> _pump(
  WidgetTester tester, {
  required _Reviews reviews,
  required FakeLibraryRepository library,
  required _Progress progress,
  String initial = AppRoutes.home,
}) async {
  Widget destination(BuildContext context, String name) => Scaffold(
    body: Column(
      children: [
        Text('Existing $name flow'),
        TextButton(
          onPressed: () => context.go(AppRoutes.home),
          child: const Text('Back Home'),
        ),
      ],
    ),
  );
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(path: AppRoutes.home, builder: (_, _) => const HomeScreen()),
      GoRoute(
        path: AppRoutes.progress,
        builder: (_, _) => const ProgressScreen(),
      ),
      GoRoute(
        path: AppRoutes.library,
        builder: (context, _) => destination(context, 'Library'),
      ),
      GoRoute(
        path: AppRoutes.review,
        builder: (context, _) => destination(context, 'Review'),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    MultiRepositoryProvider(
      providers: [
        RepositoryProvider<ReviewRepository>.value(value: reviews),
        RepositoryProvider<LibraryRepository>.value(value: library),
        RepositoryProvider<ProgressRepository>.value(value: progress),
      ],
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
      ),
    ),
  );
  return router;
}

void main() {
  test('skill DTO requires bounded server scores and evidence count', () {
    final parsed = decodeSkillStates([
      {
        'language_code': 'ja',
        'skill': 'listening',
        'score': 0.6,
        'confidence': 0.5,
        'sample_count': 2,
      },
    ]);
    expect(parsed.single.isAssessed, isTrue);
    expect(parsed.single.skill, LearnerSkill.listening);
    expect(
      () => decodeSkillStates([
        {
          'language_code': 'ja',
          'skill': 'listening',
          'score': 1.2,
          'confidence': 0.5,
          'sample_count': 2,
        },
      ]),
      throwsA(isA<UnknownFailure>()),
    );
  });

  testWidgets('Home has loading and honest new-learner states', (tester) async {
    final reviews = _Reviews()..pending = Completer<ReviewQueuePreview>();
    await _pump(
      tester,
      reviews: reviews,
      library: FakeLibraryRepository(),
      progress: _Progress(),
    );
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    reviews.pending!.complete(
      const ReviewQueuePreview(
        availableCount: 0,
        dueCount: 0,
        overdueCount: 0,
        newCount: 0,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('No review is available right now.'), findsOneWidget);
    expect(find.text('Add a video to your Library to begin.'), findsOneWidget);
    expect(
      find.text('Your practice progress will appear here after assessment.'),
      findsOneWidget,
    );
  });

  testWidgets('Home uses server review state and existing route paths', (
    tester,
  ) async {
    final reviews = _Reviews()..available = 1;
    final library = FakeLibraryRepository()..library = [libraryDetail()];
    await _pump(
      tester,
      reviews: reviews,
      library: library,
      progress: _Progress(),
    );
    await tester.pumpAndSettle();
    expect(find.text('Review is available now.'), findsOneWidget);
    await tester.tap(find.text('Open Review'));
    await tester.pumpAndSettle();
    expect(find.text('Existing Review flow'), findsOneWidget);
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Continue in Library'));
    await tester.pumpAndSettle();
    expect(find.text('Existing Library flow'), findsOneWidget);
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView).first, const Offset(0, -250));
    await tester.pumpAndSettle();
    await tester.tap(find.text('View Progress'));
    await tester.pumpAndSettle();
    expect(find.text('Progress starts with practice'), findsOneWidget);
  });

  testWidgets('Home refreshes authoritative preview on return and retry', (
    tester,
  ) async {
    final reviews = _Reviews()..available = 1;
    await _pump(
      tester,
      reviews: reviews,
      library: FakeLibraryRepository(),
      progress: _Progress(),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Open Review'));
    await tester.pumpAndSettle();
    reviews.available = 0;
    await tester.tap(find.text('Back Home'));
    await tester.pumpAndSettle();
    expect(reviews.calls, 2);
    expect(find.text('No review is available right now.'), findsOneWidget);
    reviews.failOnce = true;
    // Pull to refresh (Home has no refresh button in the mockup).
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1200);
    await tester.pumpAndSettle();
    expect(find.text('Service Unavailable'), findsOneWidget);
    await tester.tap(find.text('Try Again'));
    await tester.pumpAndSettle();
    expect(find.text('No review is available right now.'), findsOneWidget);
  });

  testWidgets('Progress does not present initialized but unassessed skills', (
    tester,
  ) async {
    final progress = _Progress()
      ..skills = [
        _skill(LearnerSkill.speaking, 0),
        _skill(LearnerSkill.pronunciation, 0),
      ];
    await _pump(
      tester,
      reviews: _Reviews(),
      library: FakeLibraryRepository(),
      progress: progress,
      initial: AppRoutes.progress,
    );
    await tester.pumpAndSettle();
    expect(find.text('Progress starts with practice'), findsOneWidget);
    expect(find.text('Speaking · ja'), findsNothing);
  });

  testWidgets('Progress displays assessed server skill and refreshes', (
    tester,
  ) async {
    final progress = _Progress()
      ..skills = [
        _skill(LearnerSkill.listening, 2),
        _skill(LearnerSkill.speaking, 0),
      ];
    await _pump(
      tester,
      reviews: _Reviews(),
      library: FakeLibraryRepository(),
      progress: progress,
      initial: AppRoutes.progress,
    );
    await tester.pumpAndSettle();
    expect(find.text('Listening · ja'), findsOneWidget);
    expect(find.text('2 assessed activities'), findsOneWidget);
    expect(find.text('Speaking · ja'), findsNothing);
    progress.skills = [_skill(LearnerSkill.reading, 1)];
    // Pull to refresh (Progress has no refresh button in the mockup).
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1200);
    await tester.pumpAndSettle();
    expect(find.text('Reading · ja'), findsOneWidget);
    expect(find.text('Listening · ja'), findsNothing);
    await tester.tap(find.text('Open Review'));
    await tester.pumpAndSettle();
    expect(find.text('Existing Review flow'), findsOneWidget);
  });

  testWidgets('Progress failure is recoverable without writing learner state', (
    tester,
  ) async {
    final progress = _Progress()..failOnce = true;
    await _pump(
      tester,
      reviews: _Reviews(),
      library: FakeLibraryRepository(),
      progress: progress,
      initial: AppRoutes.progress,
    );
    await tester.pumpAndSettle();
    expect(find.text('No Connection'), findsOneWidget);
    await tester.tap(find.text('Try Again'));
    await tester.pumpAndSettle();
    expect(find.text('Progress starts with practice'), findsOneWidget);
    expect(progress.calls, 2);
  });
}
