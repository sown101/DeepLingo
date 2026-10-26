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
  testWidgets('copy my data puts the export on the clipboard', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String;
        }
        return null;
      },
    );
    await pumpProfile(tester, FakeAccountData());
    await tester.tap(find.text('Copy my data'));
    await tester.pumpAndSettle();
    expect(copied, contains('deeplingo-learner-export-v1'));
    expect(find.textContaining('Copied.'), findsOneWidget);
    expect(find.text('Sign out'), findsOneWidget);
  });

  testWidgets('a failed export is reported', (tester) async {
    await pumpProfile(tester, FakeAccountData(fail: true));
    await tester.tap(find.text('Copy my data'));
    await tester.pumpAndSettle();
    expect(
      find.text('Could not get your data. Please try again.'),
      findsOneWidget,
    );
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
