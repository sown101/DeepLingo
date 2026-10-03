import 'package:flutter/widgets.dart';

import '../domain/activity_execution.dart';

/// Antigravity implements this in presentation; F3 review orchestration
/// depends only on ActivityExecution and ReviewUiState, never on renderers.
abstract interface class ActivityRenderer {
  Widget build(BuildContext context, ActivityExecution activity);
}
