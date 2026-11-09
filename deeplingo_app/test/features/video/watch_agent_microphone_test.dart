import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/companion/presentation/context_conversation.dart';
import 'package:deeplingo_app/features/speaking/application/shadowing_cubit.dart';
import 'package:deeplingo_app/features/speaking/domain/speaking_repository.dart';
import 'package:deeplingo_app/features/speaking/presentation/shadowing_panel.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import '../../core/api_client_test.dart' show FakeSession;
import '../speaking/speaking_fakes.dart';
import 'video_fakes.dart';

void main() {
  testWidgets(
    'opening Tata releases Shadowing capture without submitting an attempt',
    (tester) async {
      final session = FakeSession();
      final repo = FakeVideoRepository();
      final speaking = FakeSpeakingRepository();
      final recorder = FakeRecorder();
      final video = VideoCubit(
        repository: repo,
        libraryItemId: 'item',
        mediaFactory: (_) => FakeVideoMedia(),
      );
      final workspace = WatchWorkspaceCubit(
        repository: repo,
        libraryItemId: 'item',
        seek: (_) {},
      );
      final api = ApiClient(
        baseUrl: 'https://fixture.invalid/api/v1/v3',
        session: session,
        httpClient: MockClient((_) async => http.Response('{}', 404)),
      );
      await video.load();
      await workspace.load();
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<ApiClient>.value(value: api),
            ChangeNotifierProvider<SessionManager>.value(value: session),
            RepositoryProvider<VideoRepository>.value(value: repo),
            RepositoryProvider<SpeakingRepository>.value(value: speaking),
          ],
          child: MaterialApp(
            home: MultiBlocProvider(
              providers: [
                BlocProvider.value(value: video),
                BlocProvider.value(value: workspace),
              ],
              child: VideoPlayerView(
                initialMode: WatchMode.shadowing,
                recorders: () => recorder,
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final shadowing = tester
          .element(find.byType(ShadowingPanel))
          .read<ShadowingCubit>();
      await tester.runAsync(shadowing.startRecording);
      await tester.pump();
      expect(shadowing.state.phase, ShadowingPhase.recording);
      await tester.runAsync(() async {
        await tester.tap(find.byKey(const Key('watch-agent')));
        await Future<void>.delayed(Duration.zero);
      });
      await tester.pumpAndSettle();
      final released = recorder.disposed;
      final phase = shadowing.state.phase;
      expect(find.byType(ContextConversation), findsOneWidget);
      expect(speaking.assessedSegments, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(workspace.close);
      await tester.runAsync(video.close);
      session.dispose();
      expect(released, isTrue);
      expect(phase, ShadowingPhase.idle);
    },
  );
}
