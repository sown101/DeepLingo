// Opt-in development acceptance. Requires a disposable learner and an approved
// provider budget; normal flutter test never discovers integration_test/.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/auth/supabase_session_manager.dart';
import 'package:deeplingo_app/features/companion/data/api_companion_repository.dart';
import 'package:deeplingo_app/features/companion/domain/agent_context.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/domain/roleplay.dart';
import 'package:deeplingo_app/features/companion/presentation/companion_screen.dart';
import 'package:deeplingo_app/features/companion/presentation/context_conversation.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/application/watch_workspace_cubit.dart';
import 'package:deeplingo_app/features/video/data/api_video_repository.dart';
import 'package:deeplingo_app/features/video/data/youtube_video_controller.dart';
import 'package:deeplingo_app/features/video/presentation/video_player_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:provider/provider.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class _BoundedClient extends http.BaseClient {
  final _inner = http.Client();
  final calls = <String, int>{};
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    if (request.url.host != '34-143-205-183.sslip.io') {
      throw StateError('Unexpected API target');
    }
    for (final (suffix, limit) in const [
      ('/parts', 1),
      ('/workspace/region', 1),
      ('/companion/sessions', 2),
      ('/companion/turns', 2),
      ('/companion/finish', 2),
    ]) {
      if (request.url.path.endsWith(suffix)) {
        final count = calls.update(suffix, (n) => n + 1, ifAbsent: () => 1);
        if (count > limit) throw StateError('Approved request limit exceeded');
      }
    }
    return _inner.send(request);
  }

  @override
  void close() => _inner.close();
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('bounded development video, Tata and roleplay acceptance', (
    tester,
  ) async {
    const apiBase = String.fromEnvironment('DEEPLINGO_API_BASE_URL');
    const url = String.fromEnvironment('SUPABASE_URL');
    const key = String.fromEnvironment('SUPABASE_PUBLISHABLE_KEY');
    const item = String.fromEnvironment('SMOKE_LIBRARY_ITEM');
    if (apiBase != 'https://34-143-205-183.sslip.io/api/v1/v3' ||
        url != 'https://sqlcckgdfxyrepqawahn.supabase.co' ||
        key.isEmpty ||
        item.isEmpty ||
        const String.fromEnvironment('SMOKE_APPROVED_BUDGET_USD') != '1') {
      throw StateError('Approved development configuration is required');
    }
    final reportPrint = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {};
    final outcomes = <String, bool>{};
    void report(String stage, bool passed) {
      outcomes[stage] = passed;
      reportPrint(
        'LIVE_ACCEPTANCE ${jsonEncode({'stage': stage, 'passed': passed})}',
      );
    }

    void require(bool condition, String stage) {
      report(stage, condition);
      if (!condition) throw StateError(stage);
    }

    Future<bool> until(bool Function() ready, int seconds) async {
      final deadline = DateTime.now().add(Duration(seconds: seconds));
      while (!ready() && DateTime.now().isBefore(deadline)) {
        await tester.pump(const Duration(milliseconds: 200));
        await Future<void>.delayed(const Duration(milliseconds: 200));
      }
      return ready();
    }

    final auth = SupabaseClient(
      url,
      key,
      authOptions: const AuthClientOptions(autoRefreshToken: false),
    );
    final session = SupabaseSessionManager(auth);
    final transport = _BoundedClient();
    final api = ApiClient(
      baseUrl: apiBase,
      session: session,
      httpClient: transport,
      timeout: const Duration(seconds: 90),
    );
    final repository = ApiVideoRepository(api);
    final video = VideoCubit(
      repository: repository,
      libraryItemId: item,
      mediaFactory: YouTubeVideoController.new,
    );
    final workspace = WatchWorkspaceCubit(
      repository: repository,
      libraryItemId: item,
      seek: (ms) => unawaited(video.seekTo(ms)),
    );
    final audio = JustAudioReplyPlayer();
    try {
      require(
        await until(
          () =>
              File(const String.fromEnvironment('SMOKE_TATA_PCM_PATH'))
                  .existsSync() &&
              File(const String.fromEnvironment('SMOKE_ROLEPLAY_PCM_PATH'))
                  .existsSync() &&
              File(const String.fromEnvironment('SMOKE_TATA_PCM_PATH'))
                      .lengthSync() ==
                  const int.fromEnvironment('SMOKE_TATA_PCM_BYTES') &&
              File(const String.fromEnvironment('SMOKE_ROLEPLAY_PCM_PATH'))
                      .lengthSync() ==
                  const int.fromEnvironment('SMOKE_ROLEPLAY_PCM_BYTES'),
          60,
        ),
        'local_synthetic_audio_ready',
      );
      await session.signIn(
        email: const String.fromEnvironment('SMOKE_EMAIL'),
        password: const String.fromEnvironment('SMOKE_PASSWORD'),
      );
      require(
        await until(
          () =>
              session.principalId ==
              const String.fromEnvironment('SMOKE_OWNER_ID'),
          10,
        ),
        'authenticated_owner',
      );
      await video.load();
      await workspace.load();
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<ApiClient>.value(value: api),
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
      require(
        await until(
          () => workspace.state.parts != null && workspace.state.region != null,
          90,
        ),
        'server_parts_and_region',
      );
      require(
        video.state.transcript?.segments.isNotEmpty == true,
        'server_transcript',
      );
      await until(
        () => video.state.media.status != VideoMediaStatus.loading,
        30,
      );
      await video.play();
      report(
        'youtube_playback',
        await until(() => video.state.media.position.inMilliseconds > 500, 20),
      );
      await video.pause();
      await tester.tap(find.byKey(const Key('watch-agent')));
      await tester.pump(const Duration(milliseconds: 500));
      final host = tester.widget<ContextConversation>(
        find.byType(ContextConversation),
      );
      require(
        host.libraryItemId == item && host.context.segmentId != null,
        'watch_tata_context',
      );
      Navigator.of(tester.element(find.byType(ContextConversation))).pop();
      await tester.pump(const Duration(milliseconds: 500));
      final segment = host.context.segmentId!;
      final scenarios = RoleplayScenario.parse(
        await api.get('/learner/me/companion/scenarios'),
      );
      require(scenarios.isNotEmpty, 'server_roleplay_catalog');
      final scenes = [
        (
          CompanionEntry.video,
          AgentContext(segmentId: segment),
          'tata',
          'SMOKE_TATA_PCM',
        ),
        (
          CompanionEntry.home,
          AgentContext(scenarioId: scenarios.first.id, swapRoles: true),
          'roleplay',
          'SMOKE_ROLEPLAY_PCM',
        ),
      ];
      for (final (entry, selectors, name, fixture) in scenes) {
        final companion = ApiCompanionRepository(api, context: selectors);
        final first = await companion.start(
          entry,
          libraryItemId: entry == CompanionEntry.video ? item : null,
        );
        require(
          first.reply.trim().isNotEmpty &&
              first.languageCode == 'en' &&
              first.audio != null,
          '${name}_model_and_tts',
        );
        await audio.play(first.audio!);
        report('${name}_android_audio_decode', true);
        final path = fixture == 'SMOKE_TATA_PCM'
            ? const String.fromEnvironment('SMOKE_TATA_PCM_PATH')
            : const String.fromEnvironment('SMOKE_ROLEPLAY_PCM_PATH');
        final pcm = await File(path).readAsBytes();
        require(
          pcm.length >= 32000 && pcm.length <= 320000,
          '${name}_bounded_synthetic_audio',
        );
        final next = await companion.turn(first.sessionTicket!, pcm);
        require(
          next.learnerTranscript?.trim().isNotEmpty == true &&
              next.reply.trim().isNotEmpty &&
              next.audio != null,
          '${name}_speech_model_roundtrip',
        );
        if (!next.finished && next.sessionTicket != null) {
          await companion.finish(next.sessionTicket!);
        }
        report('${name}_finished', true);
      }
      reportPrint(
        'LIVE_ACCEPTANCE ${jsonEncode({'bounded_calls': transport.calls})}',
      );
      expect(outcomes.values.every((passed) => passed), isTrue);
    } catch (error) {
      reportPrint(
        'LIVE_ACCEPTANCE ${jsonEncode({'failure_type': error.runtimeType.toString()})}',
      );
      throw StateError(
        'Live acceptance did not complete; see redacted stage results',
      );
    } finally {
      await tester.pumpWidget(const SizedBox.shrink());
      await workspace.close();
      await video.close();
      await audio.dispose();
      session.dispose();
      await auth.dispose();
      transport.close();
      debugPrint = reportPrint;
    }
  }, timeout: const Timeout(Duration(minutes: 8)));
}
