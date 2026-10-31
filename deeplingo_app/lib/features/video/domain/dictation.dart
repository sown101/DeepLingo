/// Sentence-by-sentence dictation on the watch screen (legacy mobile UX).
///
/// Pure helpers: tokens, shuffled chips, the length hint and a word diff. The comparison is
/// presentation only: nothing is submitted, graded by the server or recorded as Evidence,
/// so it never changes mastery or review. Mirrors the web `dictationModel.ts`.
library;

final _word = RegExp(r"[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*", unicode: true);
final _letter = RegExp(r'[\p{L}\p{N}]', unicode: true);

enum DictationLevel { easy, hard }

/// One checked answer, for the practice log: selectors and the raw answer only. The server
/// re-checks it against its transcript; this is never a score. [id] makes a retry safe.
class DictationCheck {
  const DictationCheck({
    required this.id,
    required this.segmentId,
    required this.level,
    required this.answer,
    required this.hintShown,
  });
  final String id;
  final String segmentId;
  final DictationLevel level;
  final String answer;
  final bool hintShown;
}

/// Words to write: whole words, or single characters in unspaced languages.
List<String> dictationTokens(String text, {required bool unspaced}) {
  if (unspaced) {
    return text.runes
        .map(String.fromCharCode)
        .where(_letter.hasMatch)
        .toList(growable: false);
  }
  return _word
      .allMatches(text)
      .map((match) => match.group(0)!)
      .toList(growable: false);
}

/// Indexes 0..count-1 in a different order (deterministic for a seed; never the original
/// order when there are two or more).
List<int> shuffledOrder(int count, int seed) {
  final result = List<int>.generate(count, (i) => i);
  var state = seed == 0 ? 1 : seed & 0xFFFFFFFF;
  double next() {
    state ^= (state << 13) & 0xFFFFFFFF;
    state ^= state >> 17;
    state ^= (state << 5) & 0xFFFFFFFF;
    return (state & 0xFFFFFFFF) / 0x100000000;
  }

  for (var i = result.length - 1; i > 0; i--) {
    final j = (next() * (i + 1)).floor();
    final swap = result[i];
    result[i] = result[j];
    result[j] = swap;
  }
  if (result.length > 1 &&
      List.generate(count, (i) => result[i] == i).every((same) => same)) {
    result.add(result.removeAt(0));
  }
  return result;
}

/// Length hint: one group of underscores per word ("_ _ _ _"), or one box per character.
List<String> lengthHint(List<String> tokens, {required bool unspaced}) => [
  for (final token in tokens)
    unspaced ? '□' : List.filled(token.runes.length, '_').join(' '),
];

String normalizeToken(String token) => token.toLowerCase().replaceAll('’', "'");

enum DiffKind { correct, wrong, missing, extra }

class DiffItem {
  const DiffItem(this.kind, {this.expected, this.answered});
  final DiffKind kind;
  final String? expected;
  final String? answered;
}

/// Word-level alignment of the answer to the sentence (case ignored), from a longest
/// common subsequence; a wrong word next to a missing one is one "wrong" item.
List<DiffItem> diffAnswer(List<String> expected, List<String> answered) {
  final a = expected.map(normalizeToken).toList();
  final b = answered.map(normalizeToken).toList();
  final table = List.generate(
    a.length + 1,
    (_) => List<int>.filled(b.length + 1, 0),
  );
  for (var i = a.length - 1; i >= 0; i--) {
    for (var j = b.length - 1; j >= 0; j--) {
      table[i][j] = a[i] == b[j]
          ? table[i + 1][j + 1] + 1
          : (table[i + 1][j] > table[i][j + 1]
                ? table[i + 1][j]
                : table[i][j + 1]);
    }
  }
  final items = <DiffItem>[];
  var i = 0;
  var j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] == b[j]) {
      items.add(
        DiffItem(
          DiffKind.correct,
          expected: expected[i],
          answered: answered[j],
        ),
      );
      i++;
      j++;
    } else if (i < a.length &&
        j < b.length &&
        table[i + 1][j + 1] == table[i][j]) {
      items.add(
        DiffItem(DiffKind.wrong, expected: expected[i], answered: answered[j]),
      );
      i++;
      j++;
    } else if (j < b.length &&
        (i >= a.length || table[i][j + 1] >= table[i + 1][j])) {
      items.add(DiffItem(DiffKind.extra, answered: answered[j]));
      j++;
    } else {
      items.add(DiffItem(DiffKind.missing, expected: expected[i]));
      i++;
    }
  }
  return items;
}

bool isPerfect(List<DiffItem> items) =>
    items.isNotEmpty && items.every((item) => item.kind == DiffKind.correct);

int correctCount(List<DiffItem> items) =>
    items.where((item) => item.kind == DiffKind.correct).length;
