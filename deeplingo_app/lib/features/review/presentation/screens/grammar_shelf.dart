import 'package:flutter/material.dart';

import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/components/app_icon.dart';
import '../../../../design_system/components/app_card.dart';
import '../../domain/grammar_review.dart';

class GrammarShelf extends StatefulWidget {
  const GrammarShelf({
    required this.catalog,
    required this.level,
    required this.busy,
    required this.failed,
    required this.onLevel,
    required this.onPractise,
    super.key,
  });

  final GrammarCatalog catalog;
  final String? level;
  final bool busy, failed;
  final ValueChanged<String> onLevel;
  final ValueChanged<GrammarPoint?> onPractise;

  @override
  State<GrammarShelf> createState() => _GrammarShelfState();
}

class _GrammarShelfState extends State<GrammarShelf> {
  GrammarPoint? _point;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final catalog = widget.catalog;
    final correct = catalog.points.fold<int>(
      0,
      (sum, point) => sum + point.correctCount,
    );
    final wrong = catalog.points.fold<int>(
      0,
      (sum, point) => sum + point.incorrectCount,
    );
    final practised = catalog.points
        .where((p) => p.correctCount + p.incorrectCount > 0)
        .length;
    final total = catalog.points.length;
    final summary = AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(s.t('Grammar'), style: Theme.of(context).textTheme.titleLarge),
          Wrap(
            spacing: 6,
            children: [
              for (final level in catalog.levels)
                ChoiceChip(
                  label: Text(level),
                  selected: widget.level == level,
                  onSelected: widget.busy || widget.level == level
                      ? null
                      : (_) {
                          setState(() => _point = null);
                          widget.onLevel(level);
                        },
                ),
            ],
          ),
          const SizedBox(height: 12),
          LinearProgressIndicator(
            value: total == 0 ? 0 : practised / total,
            semanticsLabel: s.t('points'),
          ),
          Text(['$practised/$total', s.t('points')].join(' ')),
          Text(
            [
              '$correct',
              s.t('Correct answers'),
              '·',
              '$wrong',
              s.t('Wrong answers'),
            ].join(' '),
          ),
          FilledButton(
            key: const Key('grammar-shelf-start'),
            onPressed: widget.busy || total == 0
                ? null
                : () => widget.onPractise(null),
            child: Text(s.t('Practise now')),
          ),
          if (widget.failed)
            Text(s.t('The questions could not be loaded. Please try again.')),
        ],
      ),
    );
    final details = _point == null
        ? Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final topic in catalog.topics)
                if (catalog.points.any((point) => point.topicKey == topic.key))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: AppCard(
                      variant: AppCardVariant.elevated,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            topic.title,
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          for (final point in catalog.points.where(
                            (p) => p.topicKey == topic.key,
                          ))
                            ListTile(
                              key: ValueKey('grammar-lesson-${point.key}'),
                              title: Text(point.title),
                              subtitle: Text(
                                point.correctCount + point.incorrectCount == 0
                                    ? s.t('Not practised yet')
                                    : s.t('{correct} correct, {wrong} wrong', {
                                        'correct': point.correctCount,
                                        'wrong': point.incorrectCount,
                                      }),
                              ),
                              trailing: const AppIcon(Icons.chevron_right),
                              onTap: widget.busy
                                  ? null
                                  : () => setState(() => _point = point),
                            ),
                        ],
                      ),
                    ),
                  ),
            ],
          )
        : _buildLesson(s, _point!);
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 680) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [summary, const SizedBox(height: 12), details],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(flex: 2, child: summary),
            const SizedBox(width: 16),
            Expanded(flex: 3, child: details),
          ],
        );
      },
    );
  }

  Widget _buildLesson(ReviewStrings s, GrammarPoint point) {
    final lesson = point.lesson;
    return AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextButton(
            onPressed: widget.busy ? null : () => setState(() => _point = null),
            child: Text(s.t('Back to grammar points')),
          ),
          Text(point.title, style: Theme.of(context).textTheme.titleLarge),
          if (lesson == null)
            Text(s.t('This point has no lesson yet.'))
          else ...[
            Text(lesson.summary),
            const SizedBox(height: 12),
            Text(s.t('Rules'), style: Theme.of(context).textTheme.titleMedium),
            for (final rule in lesson.rules) Text(rule),
            const SizedBox(height: 12),
            Text(
              s.t('Examples'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            for (final example in lesson.examples) ...[
              Text(
                example.text,
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              Text(example.meaning),
            ],
            if (lesson.mistakes.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(
                s.t('Common mistakes'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              for (final mistake in lesson.mistakes)
                Text(
                  [
                    mistake.wrong,
                    '→',
                    mistake.right,
                    '·',
                    mistake.why,
                  ].join(' '),
                ),
            ],
          ],
          FilledButton(
            key: const Key('grammar-practise-point'),
            onPressed: widget.busy ? null : () => widget.onPractise(point),
            child: Text(s.t('Practise this point')),
          ),
        ],
      ),
    );
  }
}
