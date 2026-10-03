import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/video/application/video_cubit.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';

import 'video_fakes.dart';

void main() {
  late FakeVideoRepository repository;
  late FakeVideoMedia media;
  late VideoCubit cubit;
  setUp(() {
    repository = FakeVideoRepository();
    media = FakeVideoMedia();
    cubit = VideoCubit(
      repository: repository,
      libraryItemId: 'item',
      mediaFactory: (_) => media,
    );
  });
  tearDown(() async {
    if (!cubit.isClosed) await cubit.close();
  });

  test('load, ready, positions, seek and optional displays', () async {
    await cubit.load();
    expect(cubit.state.loadingVideo, isFalse);
    expect(cubit.state.loadingTranscript, isFalse);
    expect(cubit.state.media.status, VideoMediaStatus.ready);
    media.update(2300);
    expect(cubit.state.activeIndex, 1);
    await cubit.seekSegment(5);
    expect(media.sought, const Duration(seconds: 10));
    expect(cubit.state.activeIndex, 1); // wait for actual media event
    media.update(10000);
    expect(cubit.state.activeIndex, 5);
    cubit.toggleTranslation();
    cubit.toggleRomanization();
    cubit.setFollow(false);
    expect(cubit.state.showTranslation, isFalse);
    expect(cubit.state.showRomanization, isTrue);
    expect(cubit.state.follow, isFalse);
    await cubit.seekSegment(-1);
    expect(media.sought, const Duration(seconds: 10));
  });
  test(
    'background pauses; foreground never autoplays; dispose closes once',
    () async {
      await cubit.load();
      cubit.setForeground(false);
      await Future<void>.delayed(Duration.zero);
      expect(media.pauses, 1);
      await cubit.play();
      expect(media.plays, 0);
      media.update(2000);
      await Future<void>.delayed(Duration.zero);
      expect(media.pauses, 2);
      cubit.setForeground(true);
      expect(media.plays, 0);
      await cubit.close();
      expect(media.closes, 1);
    },
  );
  test('player command errors are safe state', () async {
    await cubit.load();
    media.commandFails = true;
    await cubit.play();
    expect(cubit.state.media.status, VideoMediaStatus.error);
  });
  test(
    'transcript failure does not block video and retry preserves media',
    () async {
      repository.transcriptError = const NetworkFailure();
      await cubit.load();
      expect(cubit.state.video, isNotNull);
      expect(cubit.state.transcriptFailure, isA<NetworkFailure>());
      repository.transcriptError = null;
      await cubit.retryTranscript();
      expect(cubit.state.transcript, isNotNull);
      expect(cubit.state.transcriptFailure, isNull);
      expect(media.closes, 0);
    },
  );
  test(
    'missing optional data hides toggles and metadata errors remain safe',
    () async {
      repository.transcript = VideoTranscript(
        libraryItemId: 'item',
        segments: [
          const TranscriptSegmentView(
            id: '1',
            sequence: 1,
            text: 'Original',
            startMs: 0,
            endMs: 1,
          ),
        ],
      );
      repository.videoError = StateError('private diagnostic');
      await cubit.load();
      expect(cubit.state.videoFailure, isA<UnknownFailure>());
      cubit.toggleRomanization();
      cubit.toggleTranslation();
      expect(cubit.state.showRomanization, isFalse);
      expect(cubit.state.showTranslation, isTrue);
    },
  );
  test('late metadata after route disposal does not create player', () async {
    repository.pendingVideo = Completer<PlayableVideo>();
    final loading = cubit.load();
    await cubit.close();
    repository.pendingVideo!.complete(video);
    await loading;
    expect(cubit.player, isNull);
    expect(media.closes, 0);
  });
}
