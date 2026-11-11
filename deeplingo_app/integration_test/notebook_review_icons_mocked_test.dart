import 'package:integration_test/integration_test.dart';

import '../test/features/review/scheduled_notebook_review_test.dart' as review;
import 'flutter_cleanup_mocked_test.dart' as navigation;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  review.main();
  navigation.main();
}
