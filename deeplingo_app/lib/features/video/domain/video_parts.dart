import 'session_summary.dart';
import 'video_models.dart';

class VideoPart {
  const VideoPart(this.range, this.title);
  final SummaryPart range;
  final String? title;
}

class VideoParts {
  const VideoParts(this.parts);
  final List<VideoPart> parts;
  factory VideoParts.fromJson(Object? raw) {
    final json = videoObject(raw);
    if (!['ai', 'fallback'].contains(json['source']) ||
        json['parts'] is! List ||
        !RegExp(
          r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$',
          caseSensitive: false,
        ).hasMatch(requiredText(json, 'transcript_id'))) {
      throw const FormatException('Invalid study parts');
    }
    final parts = <VideoPart>[];
    for (final item in json['parts'] as List) {
      final value = videoObject(item);
      final title = value['title'];
      if (title != null && title is! String) {
        throw const FormatException('Invalid part title');
      }
      parts.add(VideoPart(SummaryPart.fromJson(item), title as String?));
    }
    if (parts.isEmpty) throw const FormatException('Empty study parts');
    return VideoParts(List.unmodifiable(parts));
  }
  VideoPart at(int position) =>
      parts
          .where((p) => position >= p.range.startMs && position < p.range.endMs)
          .firstOrNull ??
      parts.where((p) => p.range.startMs >= position).firstOrNull ??
      parts.first;
  VideoPart? after(String endSegmentId) {
    final index = parts.indexWhere((p) => p.range.endSegmentId == endSegmentId);
    return index >= 0 && index + 1 < parts.length ? parts[index + 1] : null;
  }
}

abstract interface class VideoPartsRepository {
  Future<VideoParts> loadParts(String libraryItemId);
}
