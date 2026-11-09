import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:deeplingo_app/features/companion/presentation/context_conversation.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../../core/api_client_test.dart' show FakeSession;
import 'video_fakes.dart';

void main() {
  testWidgets(
    'video pauses and the same watched sentence reaches Tata; closing never resumes it',
    (tester) async {
      final session = FakeSession();
      final calls = <http.Request>[];
      final api = ApiClient(
        baseUrl: 'https://fixture.invalid/api/v1/v3',
        session: session,
        httpClient: MockClient((request) async {
          calls.add(request);
          return http.Response('{}', 404);
        }),
      );
      final repo = FakeVideoRepository();
      final media = FakeVideoMedia();
      final video = VideoCubit(
        repository: repo,
        libraryItemId: 'item',
        mediaFactory: (_) => media,
      );
      final workspace = WatchWorkspaceCubit(
        repository: repo,
        libraryItemId: 'item',
        seek: (_) {},
      );
      await video.load();
      await workspace.load();
      final segment = video.state.transcript!.segments.last;
      media.update(segment.startMs + 1);
      await tester.pumpWidget(
        MultiRepositoryProvider(
          providers: [
            RepositoryProvider<ApiClient>.value(value: api),
            ChangeNotifierProvider<SessionManager>.value(value: session),
          ],
          child: MaterialApp(
            home: MultiBlocProvider(
              providers: [
                BlocProvider.value(value: video),
                BlocProvider.value(value: workspace),
              ],
              child: const VideoPlayerView(),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final beforePause = media.pauses, beforePlay = media.plays;
      await tester.tap(find.byKey(const Key('watch-agent')));
      await tester.pumpAndSettle();
      final host = tester.widget<ContextConversation>(
        find.byType(ContextConversation),
      );
      expect(host.context.segmentId, segment.id);
      expect(host.entry, CompanionEntry.video);
      expect(host.libraryItemId, 'item');
      expect(media.pauses, greaterThan(beforePause));
      expect(calls.where((r) => r.method != 'GET'), isEmpty);
      Navigator.of(tester.element(find.byType(ContextConversation))).pop();
      await tester.pumpAndSettle();
      expect(find.byType(ContextConversation), findsNothing);
      expect(media.plays, beforePlay);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(workspace.close);
      await tester.runAsync(video.close);
      session.dispose();
    },
  );
}
