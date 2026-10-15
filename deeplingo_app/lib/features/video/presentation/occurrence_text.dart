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
    this.onWordTap,
    this.unspaced = false,
    super.key,
  });

  final String text;
  final List<TranscriptOccurrence> occurrences;
  final TextStyle style;
  final Color accent;
  final ValueChanged<List<TranscriptOccurrence>>? onOccurrenceTap;

  /// Any other word (every character in Chinese) can be tapped for a lookup; the
  /// callback receives its code-point span.
  final void Function(int start, int end)? onWordTap;
  final bool unspaced;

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
    if (valid.isEmpty && widget.onWordTap == null) {
      return Text(widget.text, style: widget.style);
    }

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
      if (!emphasized && widget.onWordTap != null) {
        spans.addAll(_wordSpans(utf16Offsets, start, end));
        continue;
      }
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

  static final _word = RegExp(
    r"[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*",
    unicode: true,
  );
  static final _letter = RegExp(r'[\p{L}\p{N}]', unicode: true);

  /// Plain text between occurrences, split into tappable words (or characters).
  List<TextSpan> _wordSpans(List<int> utf16Offsets, int start, int end) {
    final spans = <TextSpan>[];
    var cursor = start;
    void plain(int to) {
      if (to > cursor) {
        spans.add(
          TextSpan(
            text: widget.text.substring(utf16Offsets[cursor], utf16Offsets[to]),
          ),
        );
      }
    }

    void word(int from, int to) {
      plain(from);
      final recognizer = _recognizers.putIfAbsent(
        'word:$from:$to',
        TapGestureRecognizer.new,
      );
      recognizer.onTap = () => widget.onWordTap?.call(from, to);
      spans.add(
        TextSpan(
          text: widget.text.substring(utf16Offsets[from], utf16Offsets[to]),
          recognizer: recognizer,
        ),
      );
      cursor = to;
    }

    if (widget.unspaced) {
      for (var i = start; i < end; i++) {
        final character = widget.text.substring(
          utf16Offsets[i],
          utf16Offsets[i + 1],
        );
        if (_letter.hasMatch(character)) word(i, i + 1);
      }
    } else {
      final piece = widget.text.substring(
        utf16Offsets[start],
        utf16Offsets[end],
      );
      for (final match in _word.allMatches(piece)) {
        final from = start + piece.substring(0, match.start).runes.length;
        word(from, from + match.group(0)!.runes.length);
      }
    }
    plain(end);
    return spans;
  }
}
