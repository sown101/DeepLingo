// Android UI and protocol proof with synthetic content and fake services only.
import 'package:integration_test/integration_test.dart';

import '../test/features/companion/roleplay_setup_test.dart' as roleplay;
import '../test/features/companion/realtime_lifecycle_test.dart' as lifecycle;
import '../test/features/video/watch_agent_test.dart' as watch;
import '../test/features/video/parts_selector_test.dart' as parts;
import '../test/features/video/watch_parts_layout_test.dart' as layout;
import '../test/features/video/watch_agent_microphone_test.dart' as microphone;
import '../test/features/video/watch_capture_visibility_test.dart'
    as visibility;
import '../test/features/speaking/shadowing_capture_race_test.dart'
    as capture_race;
import '../test/core/speech_recorder_lifecycle_test.dart' as native_capture;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  roleplay.main();
  lifecycle.main();
  watch.main();
  parts.main();
  layout.main();
  microphone.main();
  visibility.main();
  capture_race.main();
  native_capture.main();
}
