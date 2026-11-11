import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../domain/segment_resolver.dart';
import '../domain/video_models.dart';
import '../domain/video_repository.dart';
import 'video_media_controller.dart';

const _unchanged = Object();

class VideoState {
  const VideoState({
    this.video,
    this.transcript,
    this.loadingVideo = true,
    this.loadingTranscript = true,
    this.videoFailure,
    this.transcriptFailure,
    this.media = const VideoMediaSnapshot(),
    this.activeIndex,
    this.showTranslation = true,
    this.showRomanization = false,
    this.follow = true,
  });
  final PlayableVideo? video;
  final VideoTranscript? transcript;
  final bool loadingVideo;
  final bool loadingTranscript;
  final AppFailure? videoFailure;
  final AppFailure? transcriptFailure;
  final VideoMediaSnapshot media;
  final int? activeIndex;
  final bool showTranslation;
  final bool showRomanization;
  final bool follow;

  VideoState copyWith({
    PlayableVideo? video,
    VideoTranscript? transcript,
    bool? loadingVideo,
    bool? loadingTranscript,
    Object? videoFailure = _unchanged,
    Object? transcriptFailure = _unchanged,
    VideoMediaSnapshot? media,
    Object? activeIndex = _unchanged,
    bool? showTranslation,
    bool? showRomanization,
    bool? follow,
  }) => VideoState(
    video: video ?? this.video,
    transcript: transcript ?? this.transcript,
    loadingVideo: loadingVideo ?? this.loadingVideo,
    loadingTranscript: loadingTranscript ?? this.loadingTranscript,
    videoFailure: identical(videoFailure, _unchanged)
        ? this.videoFailure
        : videoFailure as AppFailure?,
    transcriptFailure: identical(transcriptFailure, _unchanged)
        ? this.transcriptFailure
        : transcriptFailure as AppFailure?,
    media: media ?? this.media,
    activeIndex: identical(activeIndex, _unchanged)
        ? this.activeIndex
        : activeIndex as int?,
    showTranslation: showTranslation ?? this.showTranslation,
    showRomanization: showRomanization ?? this.showRomanization,
    follow: follow ?? this.follow,
  );
}

class VideoCubit extends Cubit<VideoState> {
  VideoCubit({
    required this.repository,
    required this.libraryItemId,
    required this.mediaFactory,
  }) : super(const VideoState());
  final VideoRepository repository;
  final String libraryItemId;
  final VideoMediaFactory mediaFactory;
  VideoMediaController? player;
  SegmentResolver? _resolver;
  bool _closing = false;
  bool _background = false;
  int _generation = 0;

  Future<void> load() async {
    if (_closing || isClosed) return;
    final generation = ++_generation;
    final old = player;
    player = null;
    old?.removeListener(_onMedia);
    await old?.close();
    if (!_valid(generation)) return;
    _resolver = null;
    emit(const VideoState());
    await Future.wait([_loadVideo(generation), _loadTranscript(generation)]);
  }

  bool _valid(int generation) =>
      !_closing && !isClosed && generation == _generation;

  Future<void> _loadVideo(int generation) async {
    try {
      final video = await repository.loadVideo(libraryItemId);
      if (!_valid(generation)) return;
      final created = mediaFactory(video.externalVideoId);
      player = created;
      created.addListener(_onMedia);
      emit(
        state.copyWith(
          video: video,
          loadingVideo: false,
          media: created.snapshot,
        ),
      );
      if (_background) await pause();
    } catch (error) {
      if (_valid(generation)) {
        emit(
          state.copyWith(
            loadingVideo: false,
            videoFailure: error is AppFailure ? error : const UnknownFailure(),
          ),
        );
      }
    }
  }

  Future<void> _loadTranscript(int generation) async {
    try {
      final transcript = await repository.loadTranscript(libraryItemId);
      if (!_valid(generation)) return;
      _resolver = SegmentResolver(transcript.segments);
      emit(
        state.copyWith(
          transcript: transcript,
          loadingTranscript: false,
          transcriptFailure: null,
          activeIndex: _resolver!.resolve(state.media.position.inMilliseconds),
        ),
      );
    } catch (error) {
      if (_valid(generation)) {
        emit(
          state.copyWith(
            loadingTranscript: false,
            transcriptFailure: error is AppFailure
                ? error
                : const UnknownFailure(),
          ),
        );
      }
    }
  }

  Future<void> retryTranscript() async {
    if (_closing || isClosed || state.loadingTranscript) return;
    emit(state.copyWith(loadingTranscript: true, transcriptFailure: null));
    await _loadTranscript(_generation);
  }

  void _onMedia() {
    if (_closing || isClosed || player == null) return;
    final snapshot = player!.snapshot;
    final clip = _clip;
    // Positions arrive about every 250 ms; stop a little early rather than run on.
    if (clip != null &&
        snapshot.status == VideoMediaStatus.playing &&
        snapshot.position.inMilliseconds >= clip.endMs - 120) {
      _clip = null;
      unawaited(pause());
      clip.onEnd?.call();
    }
    emit(
      state.copyWith(
        media: snapshot,
        activeIndex: _resolver?.resolve(snapshot.position.inMilliseconds),
      ),
    );
    if (_background && snapshot.status == VideoMediaStatus.playing) {
      unawaited(pause());
    }
  }

  Future<void> _command(
    Future<void> Function(VideoMediaController) action,
  ) async {
    final current = player;
    if (_closing || isClosed || current == null) return;
    try {
      await action(current).timeout(const Duration(seconds: 5));
    } catch (_) {
      if (!_closing && !isClosed && identical(current, player)) {
        emit(
          state.copyWith(
            media: VideoMediaSnapshot(
              status: VideoMediaStatus.error,
              position: state.media.position,
              duration: state.media.duration,
            ),
          ),
        );
      }
    }
  }

  Future<void> play() async {
    if (!_background) await _command((player) => player.play());
  }

  Future<void> playFrom(int startMs) async {
    _clip = null;
    await _command((player) async {
      await player.seek(Duration(milliseconds: startMs));
      if (!_background) await player.play();
    });
  }

  Future<void> pause() => _command((player) => player.pause());

  _Clip? _clip;

  /// Plays one sentence and pauses at its end (dictation and shadowing practice).
  Future<void> playClip(
    int startMs,
    int endMs, {
    void Function()? onEnd,
  }) async {
    _clip = _Clip(endMs, onEnd);
    await _command((player) async {
      await player.seek(Duration(milliseconds: startMs));
      if (!_background) await player.play();
    });
  }

  /// Stops a clip without its end callback (switching mode, leaving practice).
  Future<void> stopClip() {
    _clip = null;
    return pause();
  }

  /// Moves the player to [ms]: the resume point, or back from a practice tool.
  Future<void> seekTo(int ms) async {
    _clip = null;
    await _command(
      (player) => player.seek(Duration(milliseconds: ms < 0 ? 0 : ms)),
    );
  }

  Future<void> setRate(double rate) =>
      _command((player) => player.setRate(rate));
  Future<void> seekSegment(int index) async {
    _clip = null;
    final segments = state.transcript?.segments;
    if (segments == null || index < 0 || index >= segments.length) return;
    await _command(
      (player) => player.seek(Duration(milliseconds: segments[index].startMs)),
    );
    // Active index comes only from the player's subsequent position event.
  }

  void setForeground(bool foreground) {
    _background = !foreground;
    if (!foreground) unawaited(pause());
  }

  void toggleTranslation() {
    if (state.transcript?.hasTranslation == true) {
      emit(state.copyWith(showTranslation: !state.showTranslation));
    }
  }

  void toggleRomanization() {
    if (state.transcript?.hasRomanization == true) {
      emit(state.copyWith(showRomanization: !state.showRomanization));
    }
  }

  void setFollow(bool value) => emit(state.copyWith(follow: value));

  @override
  Future<void> close() async {
    _closing = true;
    ++_generation;
    player?.removeListener(_onMedia);
    final current = player;
    player = null;
    try {
      await current?.close();
    } finally {
      await super.close();
    }
  }
}

class _Clip {
  const _Clip(this.endMs, this.onEnd);
  final int endMs;
  final void Function()? onEnd;
}
