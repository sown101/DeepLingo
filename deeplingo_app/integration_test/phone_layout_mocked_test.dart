import 'package:integration_test/integration_test.dart';

import '../test/features/home/phone_heatmap_test.dart' as home;
import '../test/features/progress/phone_pronunciation_plot_test.dart'
    as progress;
import '../test/features/video/watch_phone_regressions_test.dart' as watch;
import '../test/features/words/notebook_phone_layout_test.dart' as notebook;
import 'notebook_review_icons_mocked_test.dart' as review;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  home.main();
  progress.main();
  watch.main();
  notebook.main();
  review.main();
}
