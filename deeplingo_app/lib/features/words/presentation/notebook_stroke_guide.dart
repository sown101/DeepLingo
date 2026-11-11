import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/theme/app_theme_extension.dart';

final _han = RegExp(r'^\p{Script=Han}$', unicode: true);

/// The same public Hanzi Writer data as the web, without a learner session.
Future<List<List<Offset>>> loadNotebookStrokes(String character) async {
  if (!_han.hasMatch(character)) {
    throw const FormatException('Invalid Han character');
  }
  final uri = Uri.https(
    'cdn.jsdelivr.net',
    '/npm/hanzi-writer-data@2.0.1/$character.json',
  );
  final response = await http.get(uri).timeout(const Duration(seconds: 8));
  if (response.statusCode != 200 || response.bodyBytes.length > 100000) {
    throw const FormatException('Stroke data unavailable');
  }
  return decodeNotebookStrokes(jsonDecode(utf8.decode(response.bodyBytes)));
}

List<List<Offset>> decodeNotebookStrokes(Object? data) {
  final medians = data is Map ? data['medians'] : null;
  if (medians is! List || medians.isEmpty || medians.length > 64) {
    throw const FormatException('Invalid stroke data');
  }
  return medians
      .map((stroke) {
        if (stroke is! List || stroke.length < 2 || stroke.length > 512) {
          throw const FormatException('Invalid stroke');
        }
        return stroke
            .map((point) {
              if (point is! List ||
                  point.length != 2 ||
                  point[0] is! num ||
                  point[1] is! num) {
                throw const FormatException('Invalid stroke point');
              }
              final x = (point[0] as num).toDouble();
              final y = (point[1] as num).toDouble();
              if (!x.isFinite ||
                  !y.isFinite ||
                  x.abs() > 2048 ||
                  y.abs() > 2048) {
                throw const FormatException('Invalid stroke coordinate');
              }
              return Offset(x / 1024, (900 - y) / 1024);
            })
            .toList(growable: false);
      })
      .toList(growable: false);
}

class NotebookStrokeGuide extends StatefulWidget {
  const NotebookStrokeGuide({
    required this.text,
    this.load = loadNotebookStrokes,
    super.key,
  });

  final String text;
  final Future<List<List<Offset>>> Function(String) load;

  @override
  State<NotebookStrokeGuide> createState() => _NotebookStrokeGuideState();
}

class _NotebookStrokeGuideState extends State<NotebookStrokeGuide>
    with SingleTickerProviderStateMixin {
  late final _characters = widget.text.characters.where(_han.hasMatch).toList();
  late final _motion = AnimationController(vsync: this);
  final _ink = <Offset?>[];
  final _cache = <String, List<List<Offset>>>{};
  List<List<Offset>> _strokes = const [];
  int _index = 0;
  int _request = 0;
  bool _loading = false;
  bool _failed = false;

  void _select(int index) {
    _request++;
    _motion.reset();
    setState(() {
      _index = index;
      _strokes = const [];
      _ink.clear();
      _loading = false;
      _failed = false;
    });
  }

  Future<void> _show() async {
    final character = _characters[_index];
    final request = ++_request;
    final reducedMotion = MediaQuery.disableAnimationsOf(context);
    setState(() {
      _loading = true;
      _failed = false;
    });
    try {
      final strokes = _cache[character] ?? await widget.load(character);
      if (!mounted || request != _request) return;
      _cache[character] = strokes;
      setState(() {
        _strokes = strokes;
        _loading = false;
      });
      if (reducedMotion) {
        _motion.value = 1;
      } else {
        _motion.duration = Duration(milliseconds: 340 * strokes.length);
        _motion.forward(from: 0);
      }
    } catch (_) {
      if (mounted && request == _request) {
        setState(() {
          _loading = false;
          _failed = true;
        });
      }
    }
  }

  @override
  void dispose() {
    _motion.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    return Column(
      children: [
        Wrap(
          spacing: 4,
          children: [
            for (final (index, character) in _characters.indexed)
              ChoiceChip(
                label: Text(character),
                selected: index == _index,
                onSelected: (_) => _select(index),
              ),
          ],
        ),
        const SizedBox(height: 8),
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 320),
            child: AspectRatio(
              aspectRatio: 1,
              child: Semantics(
                label: s.t('Writing area'),
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onPanStart: (event) =>
                      setState(() => _ink.add(event.localPosition)),
                  onPanUpdate: (event) =>
                      setState(() => _ink.add(event.localPosition)),
                  onPanEnd: (_) => setState(() => _ink.add(null)),
                  onPanCancel: () => setState(() => _ink.add(null)),
                  child: AnimatedBuilder(
                    animation: _motion,
                    builder: (context, _) => CustomPaint(
                      painter: _StrokeGrid(
                        List.of(_ink),
                        _strokes,
                        _motion.value,
                        theme.primary,
                        theme.border,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
        Wrap(
          children: [
            TextButton(
              onPressed: _characters.isEmpty || _loading ? null : _show,
              child: Text(s.t('Show stroke order')),
            ),
            TextButton(
              onPressed: () => _select(_index),
              child: Text(s.t('Erase')),
            ),
          ],
        ),
        if (_loading) Text(s.t('Loading…')),
        if (_failed)
          Text(
            s.t(
              'This character could not be loaded. Check your connection and try again.',
            ),
          ),
      ],
    );
  }
}

class _StrokeGrid extends CustomPainter {
  const _StrokeGrid(
    this.ink,
    this.strokes,
    this.progress,
    this.color,
    this.border,
  );

  final List<Offset?> ink;
  final List<List<Offset>> strokes;
  final double progress;
  final Color color;
  final Color border;

  @override
  void paint(Canvas canvas, Size size) {
    final grid = Paint()
      ..color = border
      ..style = PaintingStyle.stroke;
    canvas.drawRect(Offset.zero & size, grid);
    canvas.drawLine(
      Offset(size.width / 2, 0),
      Offset(size.width / 2, size.height),
      grid,
    );
    canvas.drawLine(
      Offset(0, size.height / 2),
      Offset(size.width, size.height / 2),
      grid,
    );
    final guide = Paint()
      ..color = color.withAlpha(145)
      ..strokeWidth = 5
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;
    Offset position(Offset p) => Offset(
      size.width * (0.06 + p.dx * 0.88),
      size.height * (0.06 + p.dy * 0.88),
    );
    for (final (index, stroke) in strokes.indexed) {
      final drawn = (progress * strokes.length - index).clamp(0.0, 1.0);
      if (drawn == 0) break;
      final path = Path()..addPolygon(stroke.map(position).toList(), false);
      for (final metric in path.computeMetrics()) {
        canvas.drawPath(metric.extractPath(0, metric.length * drawn), guide);
      }
      final label = TextPainter(
        text: TextSpan(
          text: (index + 1).toString(),
          style: TextStyle(color: color, fontSize: 12),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      label.paint(canvas, position(stroke.first) - const Offset(6, 12));
    }
    final pen = Paint()
      ..color = color
      ..strokeWidth = 4
      ..strokeCap = StrokeCap.round;
    for (var i = 1; i < ink.length; i++) {
      if (ink[i - 1] case final start?) {
        if (ink[i] case final end?) canvas.drawLine(start, end, pen);
      }
    }
  }

  @override
  bool shouldRepaint(_StrokeGrid oldDelegate) =>
      oldDelegate.ink != ink ||
      oldDelegate.strokes != strokes ||
      oldDelegate.progress != progress ||
      oldDelegate.color != color ||
      oldDelegate.border != border;
}
