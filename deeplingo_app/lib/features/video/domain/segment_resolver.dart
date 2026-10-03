import 'dart:collection';

import 'video_models.dart';

/// Precomputes nonoverlapping active intervals. Latest start wins overlaps;
/// highest sequence wins equal starts. Earlier intervals resume when needed.
/// Half-open boundaries: start <= position < end. Lookup is O(log N).
class SegmentResolver {
  SegmentResolver(List<TranscriptSegmentView> segments) {
    final events = <int, List<(int, bool)>>{};
    for (var i = 0; i < segments.length; i++) {
      final segment = segments[i];
      if (segment.startMs < 0 || segment.endMs <= segment.startMs) continue;
      events.putIfAbsent(segment.startMs, () => []).add((i, true));
      events.putIfAbsent(segment.endMs, () => []).add((i, false));
    }
    final active = SplayTreeSet<int>((a, b) {
      final start = segments[a].startMs.compareTo(segments[b].startMs);
      if (start != 0) return start;
      final sequence = segments[a].sequence.compareTo(segments[b].sequence);
      return sequence != 0 ? sequence : b.compareTo(a);
    });
    for (final time in events.keys.toList()..sort()) {
      for (final event in events[time]!) {
        if (event.$2) {
          active.add(event.$1);
        } else {
          active.remove(event.$1);
        }
      }
      _times.add(time);
      _indices.add(active.isEmpty ? null : active.last);
    }
  }
  final List<int> _times = [];
  final List<int?> _indices = [];

  int? resolve(int positionMs) {
    var low = 0;
    var high = _times.length;
    while (low < high) {
      final mid = (low + high) ~/ 2;
      if (_times[mid] <= positionMs) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    return low == 0 ? null : _indices[low - 1];
  }
}
