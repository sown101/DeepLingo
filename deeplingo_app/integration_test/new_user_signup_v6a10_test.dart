import 'dart:async';

import 'package:deeplingo_app/app/bootstrap.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('V6A10_E2E_EMAIL');
const _password = String.fromEnvironment('V6A10_E2E_PASSWORD');

Future<void> _waitFor(WidgetTester tester, Finder finder) async {
  final deadline = DateTime.now().add(const Duration(seconds: 90));
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 350));
    if (finder.evaluate().isNotEmpty) return;
    await Future<void>.delayed(const Duration(milliseconds: 200));
  }
  throw TimeoutException('Timed out waiting for signup UI: $finder');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
    'new learner signs up through Android UI and is asked to confirm email',
    (tester) async {
      if (_email.isEmpty || _password.isEmpty) {
        throw StateError('V6A10 E2E build-time credentials are required.');
      }
      await bootstrap();
      await _waitFor(tester, find.text('Create one'));
      await tester.tap(find.text('Create one'));
      await _waitFor(tester, find.text('Create Account'));
      final fields = find.byType(TextFormField);
      expect(fields, findsNWidgets(3));
      await tester.enterText(fields.at(0), _email);
      await tester.enterText(fields.at(1), _password);
      await tester.enterText(fields.at(2), _password);
      await tester.ensureVisible(find.text('Create Account'));
      await tester.tap(find.text('Create Account'));
      await _waitFor(tester, find.text('Check your inbox'));
      expect(find.textContaining(_email), findsOneWidget);
      expect(find.text('Back to Sign In'), findsOneWidget);
    },
  );
}
