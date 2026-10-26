import 'dart:async';

import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/library/application/library_bloc.dart';
import 'package:deeplingo_app/features/library/application/video_detail_cubit.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/presentation/screens/library_screen.dart';
import 'package:deeplingo_app/features/library/presentation/screens/video_detail_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../features/library/fakes.dart';

Future<LibraryBloc> _pumpLibrary(
  WidgetTester tester,
  FakeLibraryRepository repository,
) async {
  final bloc = LibraryBloc(
    repository: repository,
    pollInterval: const Duration(hours: 1),
  )..add(const LibraryStarted());
  await tester.pumpWidget(
    BlocProvider<LibraryBloc>.value(
      value: bloc,
      child: MaterialApp(theme: AppTheme.lightTheme, home: const LibraryView()),
    ),
  );
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  return bloc;
}

void main() {
  libraryImportLimitTests();
  testWidgets('empty Library shows Add Video interaction and submits URL', (
    tester,
  ) async {
    final repository = FakeLibraryRepository();
    final bloc = await _pumpLibrary(tester, repository);

    expect(find.text('No videos yet'), findsOneWidget);
    expect(find.text('Add a YouTube video'), findsOneWidget);

    await tester.tap(find.byTooltip('Add video'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Add a YouTube video'), findsNWidgets(2));

    await tester.enterText(
      find.byType(TextFormField),
      'https://youtu.be/example123',
    );
    await tester.tap(find.text('Add to Library'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(repository.importedUrl, 'https://youtu.be/example123');
    expect(find.text('Everyday Japanese'), findsOneWidget);
    expect(find.text('Waiting to process'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(bloc.close);
  });

  testWidgets('failed card renders safe error and invokes real retry', (
    tester,
  ) async {
    const failure = LibraryVideoFailure(
      code: 'transcript_unavailable',
      retryable: true,
    );
    final repository = FakeLibraryRepository()
      ..library = [
        libraryDetail(status: VideoProcessingStatus.failed, failure: failure),
      ];
    final bloc = await _pumpLibrary(tester, repository);

    expect(
      find.text('This video does not have a usable transcript.'),
      findsOneWidget,
    );
    await tester.tap(find.text('Retry'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(repository.retriedId, 'library-1');
    expect(find.text('Waiting to process'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(bloc.close);
  });

  testWidgets('ready card navigates using Library item identity', (
    tester,
  ) async {
    final repository = FakeLibraryRepository()
      ..library = [
        libraryDetail(
          status: VideoProcessingStatus.ready,
          transcriptAvailable: true,
        ),
      ];
    final bloc = LibraryBloc(
      repository: repository,
      pollInterval: const Duration(hours: 1),
    )..add(const LibraryStarted());
    final router = GoRouter(
      initialLocation: AppRoutes.library,
      routes: [
        GoRoute(
          path: AppRoutes.library,
          builder: (_, _) => const LibraryView(),
        ),
        GoRoute(
          path: AppRoutes.libraryVideoDetail,
          builder: (_, state) =>
              Text('Detail ${state.pathParameters['libraryItemId']}'),
        ),
      ],
    );
    await tester.pumpWidget(
      BlocProvider<LibraryBloc>.value(
        value: bloc,
        child: MaterialApp.router(
          theme: AppTheme.lightTheme,
          routerConfig: router,
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    await tester.tap(find.text('Everyday Japanese'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    expect(find.text('Detail library-1'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    router.dispose();
    await tester.runAsync(bloc.close);
  });

  testWidgets('Video Detail renders loading then authoritative detail', (
    tester,
  ) async {
    final repository = _CompletingRepository();
    final cubit = VideoDetailCubit(
      repository: repository,
      libraryItemId: 'library-1',
    );
    await tester.pumpWidget(
      BlocProvider<VideoDetailCubit>.value(
        value: cubit,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const VideoDetailView(),
        ),
      ),
    );

    unawaited(cubit.load());
    await tester.pump();
    expect(find.text('Loading video…'), findsOneWidget);

    repository.completer.complete(
      libraryDetail(
        status: VideoProcessingStatus.ready,
        transcriptAvailable: true,
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(repository.loadedDetailId, 'library-1');
    expect(find.text('Everyday Japanese'), findsOneWidget);
    expect(find.text('Transcript ready'), findsOneWidget);
    expect(find.text('A safe video description.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(cubit.close);
  });

  testWidgets('Video Detail maps repository failure to safe error UI', (
    tester,
  ) async {
    final repository = FakeLibraryRepository()
      ..detailFailure = const NetworkFailure();
    final cubit = VideoDetailCubit(
      repository: repository,
      libraryItemId: 'library-1',
    );
    await tester.pumpWidget(
      BlocProvider<VideoDetailCubit>.value(
        value: cubit,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const VideoDetailView(),
        ),
      ),
    );
    await cubit.load();
    await tester.pump();

    expect(find.text('No Connection'), findsOneWidget);
    expect(find.textContaining('Socket'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(cubit.close);
  });
}

class _CompletingRepository extends FakeLibraryRepository {
  final completer = Completer<LibraryVideoDetail>();

  @override
  Future<LibraryVideoDetail> loadVideoDetail(String libraryItemId) {
    loadedDetailId = libraryItemId;
    return completer.future;
  }
}

void libraryImportLimitTests() {
  test('import budget and rate limits get their own plain messages', () {
    const budget = ServerFailure(
      statusCode: 429,
      detail: {
        'detail': {
          'code': 'new_video_budget_exhausted',
          'message': 'internal text',
        },
      },
    );
    final shown = importLimitPresentation(budget)!;
    expect(shown.$1, 'Import limit reached');
    expect(shown.$2, contains('already prepared do not count'));
    expect(shown.$2, isNot(contains('internal text')));

    const limited = UnknownFailure(
      detail: {
        'detail': {'code': 'import_rate_limited', 'message': 'x'},
      },
    );
    expect(importLimitPresentation(limited)!.$1, 'Slow down a little');
    expect(importLimitPresentation(const NetworkFailure()), isNull);
    expect(
      importLimitPresentation(
        const ServerFailure(
          detail: {
            'detail': {'code': 'content_backlog_full'},
          },
        ),
      ),
      isNull,
    );
  });
}
