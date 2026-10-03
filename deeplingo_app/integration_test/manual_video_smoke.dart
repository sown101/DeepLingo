// Development-only entrypoint for native Android touch and lifecycle checks.
// Supply disposable learner credentials through a guarded defines file, then
// revoke and remove that learner after the smoke. Never ship this entrypoint.
import 'package:flutter/widgets.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'package:deeplingo_app/app/bootstrap.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await bootstrap();
  await Supabase.instance.client.auth.signInWithPassword(
    email: const String.fromEnvironment('SMOKE_EMAIL'),
    password: const String.fromEnvironment('SMOKE_PASSWORD'),
  );
}
