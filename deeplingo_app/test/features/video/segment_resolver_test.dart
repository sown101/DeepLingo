import 'package:flutter_test/flutter_test.dart';
import 'package:deeplingo_app/features/video/domain/segment_resolver.dart';

import 'video_fakes.dart';

void main() {
  final resolver = SegmentResolver([
    segment(0, 100, 1000),
    segment(1, 1200, 2000),
    segment(2, 1500, 1700),
    segment(3, 2000, 3000),
  ]);
  for (final (position, expected) in <(int, int?)>[
    (0, null),
    (100, 0),
    (999, 0),
    (1000, null),
    (1100, null),
    (1200, 1),
    (1500, 2),
    (1699, 2),
    (1700, 1),
    (2000, 3),
    (3000, null),
    (99999, null),
    (200, 0),
    (2500, 3),
  ]) {
    test(
      'half-open position $position resolves $expected including arbitrary seeks',
      () {
        expect(resolver.resolve(position), expected);
      },
    );
  }
  test(
    'equal-start overlap picks highest sequence; malformed segments ignored',
    () {
      final resolver = SegmentResolver([
        segment(0, 10, 100),
        segment(1, 10, 50),
        segment(2, 50, 50),
        segment(3, -1, 100),
      ]);
      expect(resolver.resolve(10), 1);
      expect(resolver.resolve(50), 0);
      expect(SegmentResolver([]).resolve(100), isNull);
    },
  );
}
