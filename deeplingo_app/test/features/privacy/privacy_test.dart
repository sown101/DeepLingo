import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/privacy/data/account_data_repository.dart';
import 'package:deeplingo_app/features/privacy/presentation/privacy_screen.dart';
import 'package:deeplingo_app/features/privacy/presentation/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

class FakeAccountData implements AccountDataRepository {
  FakeAccountData({this.fail = false});
  final bool fail;

  @override
  Future<String> exportJson() async {
    if (fail) throw const ServerFailure();
    return '{"format": "deeplingo-learner-export-v1"}';
  }
}

Future<void> pumpProfile(WidgetTester tester, AccountDataRepository data) =>
    tester.pumpWidget(
      RepositoryProvider<AccountDataRepository>.value(
        value: data,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(body: ProfileScreen(onSignOut: () {})),
        ),
      ),
    );

void main() {
  testWidgets('download my data sends export JSON to the system save picker', (
    tester,
  ) async {
    Map<Object?, Object?>? saved;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('deeplingo/export'),
      (call) async {
        expect(call.method, 'saveExport');
        saved = call.arguments as Map<Object?, Object?>;
        return true;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('deeplingo/export'),
        null,
      ),
    );
    await pumpProfile(tester, FakeAccountData());
    await tester.tap(find.text('Download my data'));
    await tester.pumpAndSettle();
    expect(saved?['json'], contains('deeplingo-learner-export-v1'));
    expect(saved?['filename'], 'deeplingo-my-data.json');
    expect(find.byKey(const Key('download-data')), findsOneWidget);
    expect(find.text('Sign out'), findsOneWidget);
  });

  testWidgets('a failed export is reported', (tester) async {
    await pumpProfile(tester, FakeAccountData(fail: true));
    await tester.tap(find.text('Download my data'));
    await tester.pumpAndSettle();
    expect(find.text('The download failed. Please try again.'), findsOneWidget);
  });

  testWidgets('privacy notice states that voice recordings are not stored', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(theme: AppTheme.lightTheme, home: const PrivacyScreen()),
    );
    // The notice is a lazy list: bring each item into view before looking for it.
    await tester.scrollUntilVisible(
      find.text('2. Chúng tôi không lưu gì'),
      200,
    );
    expect(find.text('2. Chúng tôi không lưu gì'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.textContaining('Không lưu ghi âm giọng nói.'),
      200,
    );
    expect(find.textContaining('Không lưu ghi âm giọng nói.'), findsOneWidget);
  });
}
