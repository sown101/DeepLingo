import 'package:deeplingo_app/app/router.dart';
import 'package:deeplingo_app/core/l10n/review_strings.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/presentation/agent_dock.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/quick_review_fixture.dart';

final _video = reviewId(77);
final _vi = ReviewStrings(const Locale('vi'));

Future<void> _go(WidgetTester tester, QuickReviewFixture f, String to) async {
  f.router.go(to);
  await tester.pumpAndSettle();
}

Uri _here(QuickReviewFixture f) => f.router.routeInformationProvider.value.uri;

void main() {
  group('agent routes', () {
    test('agentPath keeps the entry and only a video carries its item', () {
      expect(
        AppRoutes.agentPath(CompanionEntry.home, libraryItemId: _video),
        '/agent?mode=conversation&entry=home',
      );
      expect(
        AppRoutes.agentPath(
          CompanionEntry.video,
          libraryItemId: _video,
          voice: true,
        ),
        '/agent?mode=voice&entry=video&item=$_video',
      );
    });

    test('the dock decides the entry from the screen it sits on', () {
      expect(agentEntryFor('/home').entry, CompanionEntry.home);
      expect(agentEntryFor('/review').entry, CompanionEntry.review);
      expect(agentEntryFor('/words').entry, CompanionEntry.home);
      final video = agentEntryFor('/library/videos/$_video');
      expect(video.entry, CompanionEntry.video);
      expect(video.libraryItemId, _video);
      expect(
        agentEntryFor('/library/videos/not-an-id').entry,
        CompanionEntry.home,
      );
    });

    testWidgets('old companion links land on the one Agent screen', (
      tester,
    ) async {
      final f = QuickReviewFixture();
      await f.pump(tester);
      for (final (from, mode, entry) in [
        ('/companion', 'conversation', 'home'),
        ('/companion?entry=review', 'conversation', 'review'),
        ('/companion/realtime?entry=home', 'voice', 'home'),
        ('/companion/speak', 'voice', 'home'),
      ]) {
        await _go(tester, f, from);
        expect(_here(f).path, '/agent', reason: from);
        expect(_here(f).queryParameters['mode'], mode, reason: from);
        expect(_here(f).queryParameters['entry'], entry, reason: from);
        expect(
          find.byKey(const Key('agent-modes')),
          findsOneWidget,
          reason: from,
        );
      }
      await _go(tester, f, '/companion/realtime?entry=video&item=$_video');
      expect(_here(f).queryParameters['item'], _video);
      // A video link without its item falls back to Home rather than a broken page.
      await _go(tester, f, '/companion?entry=video');
      expect(_here(f).queryParameters['entry'], 'home');
      await f.dispose(tester);
    });

    testWidgets('the mode switch moves between conversation and live voice', (
      tester,
    ) async {
      final f = QuickReviewFixture();
      await f.pump(tester);
      await _go(tester, f, AppRoutes.agentPath(CompanionEntry.home));
      expect(find.byKey(const Key('companion-log')), findsOneWidget);
      expect(find.byKey(const Key('realtime-log')), findsNothing);

      await tester.tap(find.text(_vi.t('Live voice')));
      await tester.pumpAndSettle();
      expect(_here(f).queryParameters['mode'], 'voice');
      expect(find.byKey(const Key('realtime-log')), findsOneWidget);
      expect(find.byKey(const Key('companion-log')), findsNothing);

      await tester.tap(find.text(_vi.t('Conversation')));
      await tester.pumpAndSettle();
      expect(_here(f).queryParameters['mode'], 'conversation');
      expect(find.byKey(const Key('companion-log')), findsOneWidget);
      await f.dispose(tester);
    });

    testWidgets(
      'the Agent screen links to the one-minute talk and to what the agent knows',
      (tester) async {
        final f = QuickReviewFixture();
        await f.pump(tester);
        await _go(tester, f, AppRoutes.agentPath(CompanionEntry.home));
        await tester.tap(find.byKey(const Key('agent-knows')));
        await tester.pumpAndSettle();
        expect(_here(f).path, AppRoutes.profile);
        await f.dispose(tester);
      },
    );
  });

  group('agent dock', () {
    testWidgets(
      'opens a small conversation that waits for the learner, then closes',
      (tester) async {
        final f = QuickReviewFixture();
        await f.pump(tester);
        await _go(tester, f, AppRoutes.home);
        expect(find.byKey(const Key('agent-launcher')), findsOneWidget);
        expect(find.byKey(const Key('agent-panel')), findsNothing);

        await tester.tap(find.byKey(const Key('agent-launcher')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('agent-panel')), findsOneWidget);
        // Opening the panel does not start a conversation or call the server.
        expect(find.byKey(const Key('companion-begin')), findsOneWidget);
        expect(
          f.calls.where((r) => r.url.path.contains('/companion/')),
          isEmpty,
        );
        // The screen underneath is still there.
        expect(_here(f).path, AppRoutes.home);

        await tester.tap(find.byKey(const Key('agent-close')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('agent-panel')), findsNothing);
        expect(find.byKey(const Key('agent-launcher')), findsOneWidget);
        await f.dispose(tester);
      },
    );

    testWidgets(
      'asks the server to start only when the learner presses Start talking',
      (tester) async {
        final f = QuickReviewFixture();
        await f.pump(tester);
        await _go(tester, f, AppRoutes.home);
        await tester.tap(find.byKey(const Key('agent-launcher')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('companion-begin')));
        await tester.pumpAndSettle();
        final starts = f.calls.where(
          (r) =>
              r.method == 'POST' && r.url.path.endsWith('/companion/sessions'),
        );
        expect(starts, hasLength(1));
        expect(starts.single.body, contains('"entry":"home"'));
        await f.dispose(tester);
      },
    );

    testWidgets(
      'Open full conversation goes to the Agent screen for this screen',
      (tester) async {
        final f = QuickReviewFixture();
        await f.pump(tester);
        await _go(tester, f, AppRoutes.review);
        await tester.tap(find.byKey(const Key('agent-launcher')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('agent-open-full')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('agent-modes')), findsOneWidget);
        expect(find.byKey(const Key('agent-panel')), findsNothing);
        // The full conversation starts by itself, for the screen it was opened from.
        final starts = f.calls.where(
          (r) =>
              r.method == 'POST' && r.url.path.endsWith('/companion/sessions'),
        );
        expect(starts.single.body, contains('"entry":"review"'));
        await f.dispose(tester);
      },
    );

    testWidgets('leaving the screen closes the panel', (tester) async {
      final f = QuickReviewFixture();
      await f.pump(tester);
      await _go(tester, f, AppRoutes.home);
      await tester.tap(find.byKey(const Key('agent-launcher')));
      await tester.pumpAndSettle();
      f.router.go(AppRoutes.myWords);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('agent-panel')), findsNothing);
      await f.dispose(tester);
    });
  });

  testWidgets('the dock panel and the Agent screen fit 320dp with 2x text', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final f = QuickReviewFixture();
    await f.pump(tester, textScale: 2);
    await _go(tester, f, AppRoutes.home);
    await tester.tap(find.byKey(const Key('agent-launcher')));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const Key('companion-begin')),
      100,
      scrollable: find
          .descendant(
            of: find.byKey(const Key('companion-log')),
            matching: find.byType(Scrollable),
          )
          .first,
    );
    await tester.tap(find.byKey(const Key('companion-begin')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('agent-panel')), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.byKey(const Key('agent-close')));
    await tester.pumpAndSettle();
    for (final mode in [false, true]) {
      await _go(
        tester,
        f,
        AppRoutes.agentPath(CompanionEntry.home, voice: mode),
      );
      expect(tester.takeException(), isNull, reason: 'voice=$mode');
    }
    await f.dispose(tester);
  });
}
