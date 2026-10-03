import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/onboarding/application/onboarding_bloc.dart';
import 'package:deeplingo_app/features/onboarding/presentation/screens/onboarding_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../features/onboarding/fakes.dart';

void main() {
  testWidgets('selects both backend languages and persists through Bloc', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(900, 1400);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final repository = FakeOnboardingRepository();
    final bloc = OnboardingBloc(repository: repository);
    addTearDown(bloc.close);
    await tester.pumpWidget(
      BlocProvider<OnboardingBloc>.value(
        value: bloc,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const OnboardingScreen(),
        ),
      ),
    );
    bloc.add(const OnboardingLoadRequested());
    await tester.pumpAndSettle();

    expect(find.text('Preview · Backend contract pending'), findsNothing);
    expect(find.text('Japanese'), findsOneWidget);
    expect(find.text('Thai'), findsNothing);

    await tester.tap(find.text('Japanese'));
    await tester.tap(find.text('🇻🇳 Vietnamese'));
    await tester.pump();
    final continueButton = find.text('Continue');
    await tester.ensureVisible(continueButton);
    await tester.tap(continueButton);
    await tester.pumpAndSettle();

    expect(repository.saveCalls, 1);
    expect(repository.savedSelection?.learningLanguageCode, 'ja');
    expect(repository.savedSelection?.supportLanguageCode, 'vi');
  });
}
