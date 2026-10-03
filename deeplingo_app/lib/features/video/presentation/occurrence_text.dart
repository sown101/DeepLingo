import 'package:flutter/material.dart';
import 'package:flutter/gestures.dart';

import '../domain/video_models.dart';

/// Visually unions trusted occurrence spans; model IDs remain individually intact.
class OccurrenceText extends StatefulWidget {
  const OccurrenceText({
    required this.text,
    required this.occurrences,
    required this.style,
    required this.accent,
    this.onOccurrenceTap,
    super.key,
  });

  final String text;
  final List<TranscriptOccurrence> occurrences;
  final TextStyle style;
  final Color accent;
  final ValueChanged<List<TranscriptOccurrence>>? onOccurrenceTap;

  @override
  State<OccurrenceText> createState() => _OccurrenceTextState();
}

class _OccurrenceTextState extends State<OccurrenceText> {
  final Map<String, TapGestureRecognizer> _recognizers = {};

  @override
  void dispose() {
    for (final recognizer in _recognizers.values) {
      recognizer.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final utf16Offsets = <int>[0];
    for (final rune in widget.text.runes) {
      utf16Offsets.add(utf16Offsets.last + (rune > 0xFFFF ? 2 : 1));
    }
    final valid = widget.occurrences
        .where(
          (item) =>
              item.startCodepoint >= 0 &&
              item.endCodepoint > item.startCodepoint &&
              item.endCodepoint < utf16Offsets.length,
        )
        .toList();
    if (valid.isEmpty) return Text(widget.text, style: widget.style);

    final boundaries = <int>{0, utf16Offsets.length - 1};
    for (final item in valid) {
      boundaries.add(item.startCodepoint);
      boundaries.add(item.endCodepoint);
    }
    final ordered = boundaries.toList()..sort();
    final spans = <TextSpan>[];
    for (var i = 0; i + 1 < ordered.length; i++) {
      final start = ordered[i];
      final end = ordered[i + 1];
      final covering = valid
          .where(
            (item) => item.startCodepoint <= start && item.endCodepoint >= end,
          )
          .toList(growable: false);
      final emphasized = covering.isNotEmpty;
      TapGestureRecognizer? recognizer;
      if (emphasized && widget.onOccurrenceTap != null) {
        final key =
            '$start:$end:${covering.map((item) => item.learningObjectId).join(",")}';
        recognizer = _recognizers.putIfAbsent(key, TapGestureRecognizer.new);
        recognizer.onTap = () => widget.onOccurrenceTap?.call(covering);
      }
      spans.add(
        TextSpan(
          text: widget.text.substring(utf16Offsets[start], utf16Offsets[end]),
          recognizer: recognizer,
          style: emphasized
              ? TextStyle(
                  decoration: TextDecoration.underline,
                  decorationColor: widget.accent,
                  decorationThickness: 2,
                )
              : null,
        ),
      );
    }
    return Text.rich(TextSpan(style: widget.style, children: spans));
  }
}
