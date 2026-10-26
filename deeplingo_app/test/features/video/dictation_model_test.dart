import 'package:deeplingo_app/features/video/domain/dictation.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('tokens skip punctuation; Chinese is per character', () {
    expect(dictationTokens("I'm fine, thanks!", unspaced: false), [
      "I'm",
      'fine',
      'thanks',
    ]);
    expect(dictationTokens('我很好，谢谢！', unspaced: true), [
      '我',
      '很',
      '好',
      '谢',
      '谢',
    ]);
  });

  test('shuffle is deterministic and never the original order', () {
    expect(shuffledOrder(3, 7), shuffledOrder(3, 7));
    for (var seed = 1; seed < 50; seed++) {
      final order = shuffledOrder(3, seed);
      expect([...order]..sort(), [0, 1, 2]);
      expect(order, isNot([0, 1, 2]));
    }
    expect(shuffledOrder(1, 3), [0]);
  });

  test('hint shows the letters of each word', () {
    expect(lengthHint(['I', 'like', 'tea'], unspaced: false), [
      '_',
      '_ _ _ _',
      '_ _ _',
    ]);
    expect(lengthHint(['我', '好'], unspaced: true), ['□', '□']);
  });

  test('word diff ignores case and curly apostrophes', () {
    final expected = ["I'm", 'very', 'well', 'thank', 'you'];
    expect(
      isPerfect(diffAnswer(expected, ['i’m', 'very', 'well', 'thank', 'you'])),
      isTrue,
    );
    final items = diffAnswer(expected, [
      "I'm",
      'well',
      'thanks',
      'you',
      'Georgie',
    ]);
    expect(items.map((item) => item.kind), [
      DiffKind.correct,
      DiffKind.missing,
      DiffKind.correct,
      DiffKind.wrong,
      DiffKind.correct,
      DiffKind.extra,
    ]);
    expect(correctCount(items), 3);
    expect(isPerfect(diffAnswer(const [], const [])), isFalse);
  });
}
