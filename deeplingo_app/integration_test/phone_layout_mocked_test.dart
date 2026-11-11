import 'package:integration_test/integration_test.dart';

import '../test/features/home/phone_heatmap_test.dart' as home;
import '../test/features/progress/phone_pronunciation_plot_test.dart'
    as progress;
import '../test/features/video/watch_phone_regressions_test.dart' as watch;
import '../test/features/words/notebook_phone_layout_test.dart' as notebook;
import '../test/presentation/phone_navigation_test.dart' as navigation;
import '../test/presentation/phone_redesign_regression_test.dart' as redesign;
import 'notebook_review_icons_mocked_test.dart' as review;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  navigation.main();
  redesign.main();
  home.main();
  progress.main();
  watch.main();
  notebook.main();
  review.main();
}
