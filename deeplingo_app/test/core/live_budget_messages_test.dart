import 'package:deeplingo_app/core/l10n/review_vi.dart';
import 'package:deeplingo_app/features/companion/domain/realtime_models.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('budget refusal does not promise a daily reset', () {
    final message = realtimeFailureMessage('realtime_budget_exhausted');
    expect(message, contains('budget'));
    expect(message, isNot(contains('today')));
    expect(reviewVietnamese[message], contains('Ngân sách Live'));
    expect(reviewVietnamese[realtimeEndMessage('budget')], contains('ngân sách'));
  });
}
