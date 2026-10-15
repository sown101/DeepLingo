import 'video_models.dart';
import 'word_lookup.dart';

abstract interface class VideoRepository {
  Future<PlayableVideo> loadVideo(String libraryItemId);
  Future<VideoTranscript> loadTranscript(String libraryItemId);

  /// Meaning of the word or phrase at [start, end) code points of [segment].
  Future<WordLookup> lookupWord(
    String libraryItemId,
    TranscriptSegmentView segment, {
    required int start,
    required int end,
  });
}
