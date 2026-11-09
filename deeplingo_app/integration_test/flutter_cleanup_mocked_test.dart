// Android UI proof with fake repositories only: no Auth, backend or AI calls.
import 'package:deeplingo_app/features/home/presentation/home_videos.dart';
import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:integration_test/integration_test.dart';

import '../test/core/flutter_cleanup_sync_test.dart' as navigation;
import '../test/features/library/fakes.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  navigation.main();
  testWidgets(
    'Android imports a video on Home and opens Watch without a detail page',
    (tester) async {
      final library = FakeLibraryRepository()
        ..importResult = LibraryVideoImportResult(
          commandStatus: LibraryImportCommandStatus.accepted,
          item: libraryDetail(status: VideoProcessingStatus.ready),
        );
      final router = GoRouter(
        initialLocation: '/home',
        routes: [
          GoRoute(
            path: '/home',
            builder: (_, _) => Scaffold(
              body: SingleChildScrollView(
                child: HomeVideos(repository: library),
              ),
            ),
          ),
          GoRoute(
            path: '/library/videos/:id/watch',
            builder: (_, state) =>
                Scaffold(body: Text('Watching ${state.pathParameters['id']}')),
          ),
        ],
      );
      await tester.pumpWidget(MaterialApp.router(routerConfig: router));
      await tester.pumpAndSettle();
      expect(find.text('Your videos'), findsOneWidget);
      expect(find.text('Add'), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('home-video-url')),
        'https://youtu.be/jNQXAC9IVRw',
      );
      await tester.tap(find.byKey(const Key('home-video-add')));
      await tester.pumpAndSettle();
      expect(library.importCalls, 1);
      expect(library.importedUrl, 'https://youtu.be/jNQXAC9IVRw');
      expect(find.text('https://youtu.be/jNQXAC9IVRw'), findsNothing);
      await tester.ensureVisible(find.text('Everyday Japanese'));
      await tester.tap(find.text('Everyday Japanese'));
      await tester.pumpAndSettle();
      expect(find.text('Watching library-1'), findsOneWidget);
      expect(library.detailCalls, 0);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      router.dispose();
    },
  );
}
