import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../design_system/components/app_icon.dart';
import '../../../app/router.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/l10n/review_strings.dart';
import '../domain/notebook_review.dart';
import '../domain/notebooks.dart';
import 'notebook_study_screen.dart';

Future<void> openNotebookReviewSetup(
  BuildContext context, {
  required String scope,
  required List<NotebookMember> words,
  List<String>? preselected,
}) async {
  final session = context.read<SessionManager?>();
  final principal = session?.principalId;
  final plan = await showModalBottomSheet<NotebookReviewPlan>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    builder: (_) => NotebookReviewSetup(
      scope: scope,
      words: words,
      preselected: preselected,
    ),
  );
  if (plan == null || !context.mounted || principal != session?.principalId) {
    return;
  }
  if (plan.extras.isNotEmpty) {
    await context.push<void>(
      AppRoutes.notebookStudyPath(scope, NotebookStudyMode.practice),
      extra: plan,
    );
  } else if (plan.reviewHref case final href?) {
    context.go(href.toString(), extra: true);
  }
}

class NotebookReviewSetup extends StatefulWidget {
  const NotebookReviewSetup({
    required this.scope,
    required this.words,
    this.preselected,
    super.key,
  });

  final String scope;
  final List<NotebookMember> words;
  final List<String>? preselected;

  @override
  State<NotebookReviewSetup> createState() => _NotebookReviewSetupState();
}

class _NotebookReviewSetupState extends State<NotebookReviewSetup> {
  late final Set<String> _picked =
      widget.preselected?.toSet() ??
      widget.words.take(5).map((word) => word.id).toSet();
  final _types = {NotebookReviewType.mcq};
  bool _showAnswer = true, _images = true, _reading = true;

  void _toggle<T>(Set<T> values, T item, bool selected) => setState(() {
    if (selected) {
      values.add(item);
    } else {
      values.remove(item);
    }
  });

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final chosen = [
      for (final word in widget.words)
        if (_picked.contains(word.id)) word.id,
    ];
    final wholeScope = chosen.length == widget.words.length;
    final capped =
        (_types.contains(NotebookReviewType.mcq) ||
            _types.contains(NotebookReviewType.cloze)) &&
        notebookReviewIsCapped(widget.scope, chosen.length, wholeScope);

    Widget choice(NotebookReviewType type, String label) => SwitchListTile(
      key: ValueKey('review-type-${type.name}'),
      title: Text(label),
      value: _types.contains(type),
      onChanged: (on) => _toggle(_types, type, on),
    );

    return SafeArea(
      top: false,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListTile(
            title: Text(s.t('Review settings')),
            trailing: IconButton(
              tooltip: s.t('Close'),
              onPressed: () => Navigator.pop(context),
              icon: const AppIcon(Icons.close),
            ),
          ),
          Flexible(
            child: SingleChildScrollView(
              key: const Key('review-settings-options'),
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(s.t('Words: {n}', {'n': chosen.length})),
                      TextButton(
                        onPressed: widget.words.isEmpty
                            ? null
                            : () => setState(
                                () => _picked.addAll(
                                  widget.words.map((word) => word.id),
                                ),
                              ),
                        child: Text(s.t('Select all')),
                      ),
                    ],
                  ),
                  Wrap(
                    spacing: 6,
                    children: [
                      for (final word in widget.words)
                        FilterChip(
                          key: ValueKey('review-word-${word.id}'),
                          label: Text(
                            word.traditional == null
                                ? word.text
                                : '${word.text}【${word.traditional}】',
                          ),
                          selected: _picked.contains(word.id),
                          onSelected: (on) => _toggle(_picked, word.id, on),
                        ),
                    ],
                  ),
                  SwitchListTile(
                    title: Text(s.t('Show the answer right away')),
                    value: _showAnswer,
                    onChanged: (on) => setState(() => _showAnswer = on),
                  ),
                  SwitchListTile(
                    title: Text(s.t('Images')),
                    value: _images,
                    onChanged: (on) => setState(() => _images = on),
                  ),
                  SwitchListTile(
                    title: Text(s.t('Show reading')),
                    value: _reading,
                    onChanged: (on) => setState(() => _reading = on),
                  ),
                  const Divider(),
                  Text(s.t('Counts toward your schedule')),
                  choice(NotebookReviewType.mcq, s.t('Multiple choice')),
                  choice(NotebookReviewType.cloze, s.t('Fill in the blank')),
                  const Divider(),
                  Text(s.t('Extra practice')),
                  choice(NotebookReviewType.match, s.t('Match pairs')),
                  choice(NotebookReviewType.order, s.t('Order the sentence')),
                  choice(NotebookReviewType.write, s.t('Write the word')),
                  choice(NotebookReviewType.speak, s.t('Pronunciation')),
                  if (capped)
                    Text(
                      s.t(
                        'A scheduled review takes the first {n} chosen words.',
                        {'n': maxScheduledReviewWords},
                      ),
                    ),
                ],
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: SizedBox(
              width: double.infinity,
              child: FilledButton(
                key: const Key('review-settings-start'),
                onPressed: chosen.isEmpty || _types.isEmpty
                    ? null
                    : () => Navigator.pop(
                        context,
                        NotebookReviewPlan(
                          scope: widget.scope,
                          conceptIds: chosen,
                          types: _types,
                          wholeScope: wholeScope,
                          showAnswer: _showAnswer,
                          images: _images,
                          reading: _reading,
                        ),
                      ),
                child: Text(s.t('Start')),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
