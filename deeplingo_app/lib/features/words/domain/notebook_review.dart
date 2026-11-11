const maxScheduledReviewWords = 50;
const maxNotebookPracticeQuestions = 20;

enum NotebookReviewType { mcq, cloze, match, order, write, speak }

const notebookReviewLevels = [
  'Seen',
  'Recognised',
  'Recalled',
  'Used with a hint',
  'Used on your own',
];

int? notebookReviewLevel(String? value) =>
    const ['0', '1', '2', '3', '4'].contains(value) ? int.parse(value!) : null;

bool matchesNotebookReviewLevel(int rung, int level) =>
    level == 4 ? rung >= 4 : rung == level;

bool isNotebookReviewGroup(String scope) =>
    scope != 'all' && !scope.startsWith('level-');

bool notebookReviewIsCapped(String scope, int count, bool wholeScope) =>
    count > maxScheduledReviewWords &&
    (!wholeScope || scope.startsWith('level-'));

class NotebookReviewPlan {
  NotebookReviewPlan({
    required this.scope,
    required Iterable<String> conceptIds,
    required Iterable<NotebookReviewType> types,
    required this.wholeScope,
    required this.showAnswer,
    required this.images,
    required this.reading,
  }) : conceptIds = List.unmodifiable(conceptIds),
       types = Set.unmodifiable(types);

  final String scope;
  final List<String> conceptIds;
  final Set<NotebookReviewType> types;
  final bool wholeScope;
  final bool showAnswer, images, reading;

  List<NotebookReviewType> get extras => [
    for (final type in NotebookReviewType.values.skip(2))
      if (types.contains(type)) type,
  ];

  Uri? get reviewHref {
    final mcq = types.contains(NotebookReviewType.mcq);
    final cloze = types.contains(NotebookReviewType.cloze);
    if ((!mcq && !cloze) || conceptIds.isEmpty) return null;
    final unfiltered =
        conceptIds.length > maxScheduledReviewWords &&
        !notebookReviewIsCapped(scope, conceptIds.length, wholeScope);
    return Uri(
      path: '/review/quick',
      queryParameters: {
        'mode': 'review',
        if (!mcq) 'question_type': 'cloze',
        if (mcq && cloze) 'then': 'cloze',
        if (isNotebookReviewGroup(scope)) 'group_id': scope,
        if (!unfiltered)
          'concept_ids': conceptIds.take(maxScheduledReviewWords).toList(),
      },
    );
  }
}
