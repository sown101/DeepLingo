import 'dart:async';

import 'package:flutter/material.dart';
import 'package:deeplingo_app/features/video/application/video_media_controller.dart';
import 'package:deeplingo_app/features/video/domain/video_models.dart';
import 'package:deeplingo_app/features/video/domain/video_repository.dart';
import 'package:deeplingo_app/features/video/domain/word_lookup.dart';

const video = PlayableVideo(
  libraryItemId: 'item',
  externalVideoId: 'jNQXAC9IVRw',
  title: 'Everyday Japanese',
  languageCode: 'ja',
  durationMs: 60000,
);

TranscriptSegmentView segment(int index, int start, int end) =>
    TranscriptSegmentView(
      id: '$index',
      sequence: index + 1,
      text: 'Original sentence $index',
      startMs: start,
      endMs: end,
      translation: 'Translation $index',
      romanization: 'Reading $index',
    );

class FakeVideoRepository implements VideoRepository {
  Object? videoError;
  Object? transcriptError;
  Completer<PlayableVideo>? pendingVideo;
  VideoTranscript transcript = VideoTranscript(
    libraryItemId: 'item',
    segments: List.generate(30, (i) => segment(i, i * 2000, (i + 1) * 2000)),
  );
  @override
  Future<PlayableVideo> loadVideo(String id) async {
    if (videoError != null) throw videoError!;
    return pendingVideo == null ? video : await pendingVideo!.future;
  }

  @override
  Future<VideoTranscript> loadTranscript(String id) async {
    if (transcriptError != null) throw transcriptError!;
    return transcript;
  }

  final lookups = <(String, int, int)>[];
  WordLookup Function(TranscriptSegmentView, int, int)? lookupResult;

  @override
  Future<WordLookup> lookupWord(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
  }) async {
    lookups.add((segment.id, start, end));
    final result = lookupResult;
    if (result == null) throw StateError('no lookup configured');
    return result(segment, start, end);
  }
}

class FakeVideoMedia extends ChangeNotifier implements VideoMediaController {
  @override
  VideoMediaSnapshot snapshot = const VideoMediaSnapshot(
    status: VideoMediaStatus.ready,
  );
  int pauses = 0;
  int plays = 0;
  int closes = 0;
  Duration? sought;
  bool commandFails = false;
  void update(int ms, [VideoMediaStatus status = VideoMediaStatus.playing]) {
    snapshot = VideoMediaSnapshot(
      position: Duration(milliseconds: ms),
      status: status,
      duration: const Duration(minutes: 1),
    );
    notifyListeners();
  }

  @override
  Widget buildHost() => const ColoredBox(
    color: Color(0xff20252b),
    child: Center(
      child: Icon(Icons.play_circle_outline, color: Colors.white, size: 48),
    ),
  );
  @override
  Future<void> pause() async {
    pauses++;
  }

  @override
  Future<void> play() async {
    plays++;
    if (commandFails) throw StateError('secret');
  }

  @override
  Future<void> seek(Duration position) async {
    sought = position;
  }

  double? rate;
  @override
  Future<void> setRate(double rate) async {
    this.rate = rate;
  }

  @override
  Future<void> close() async {
    closes++;
    dispose();
  }
}
