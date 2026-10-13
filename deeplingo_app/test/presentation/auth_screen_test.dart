import 'dart:async';

import 'package:deeplingo_app/features/auth/presentation/widgets/auth_header.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/auth/application/auth_bloc.dart';
import 'package:deeplingo_app/features/auth/application/auth_ui_state.dart';
import 'package:deeplingo_app/features/auth/presentation/screens/auth_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../features/auth/fakes.dart';

void main() {
  group('Auth production UI integration', () {
    late FakeAuthRepository repository;
    late AuthBloc bloc;

    setUp(() {
      repository = FakeAuthRepository();
      bloc = AuthBloc(repository: repository);
    });
    tearDown(() => bloc.close());

    Future<void> pumpAuth(
      WidgetTester tester, {
      AuthViewMode mode = AuthViewMode.signIn,
    }) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(800, 1000);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      await tester.pumpWidget(
        BlocProvider<AuthBloc>.value(
          value: bloc,
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: AuthScreen(initialMode: mode),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    Future<void> pumpUntil(
      WidgetTester tester,
      bool Function() condition,
    ) async {
      for (var attempt = 0; attempt < 20; attempt++) {
        await tester.pump(const Duration(milliseconds: 10));
        await tester.runAsync(() => Future<void>.delayed(Duration.zero));
        if (condition()) {
          await tester.pump();
          return;
        }
      }
      fail(
        'Timed out waiting for the expected AuthBloc state. '
        'Current stage: ${bloc.state.stage}; '
        'success: ${bloc.state.successType}; '
        'failure: ${bloc.state.failure.runtimeType}.',
      );
    }

    testWidgets('renders existing Sign In production view', (tester) async {
      await pumpAuth(tester);
      expect(find.text('DeepLingo'), findsOneWidget);
      expect(find.byType(AuthHeader), findsOneWidget);
      expect(find.text('Email'), findsOneWidget);
      expect(find.text('Password'), findsOneWidget);
      expect(find.text('Sign In'), findsOneWidget);
    });

    testWidgets('Sign In button dispatches through AuthBloc to repository', (
      tester,
    ) async {
      await pumpAuth(tester);
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), 'learner@example.com');
      await tester.enterText(fields.at(1), 'secret12');
      final submit = find.text('Sign In');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(repository.signInCalls, 1);
      expect(repository.lastEmail, 'learner@example.com');
    });

    testWidgets(
      'submitting disables inputs, shows loading, and blocks duplicate taps',
      (tester) async {
        final completion = Completer<void>();
        addTearDown(() {
          if (!completion.isCompleted) completion.complete();
        });
        repository.onSignIn = () => completion.future;
        await pumpAuth(tester);
        final fields = find.byType(TextFormField);
        await tester.enterText(fields.at(0), 'learner@example.com');
        await tester.enterText(fields.at(1), 'secret12');
        final submit = find.text('Sign In');
        await tester.ensureVisible(submit);
        await tester.tap(submit);
        await pumpUntil(
          tester,
          () => bloc.state.stage == AuthUiStage.submitting,
        );

        expect(find.byType(CircularProgressIndicator), findsOneWidget);
        expect(tester.widget<TextFormField>(fields.at(0)).enabled, isFalse);
        expect(
          tester.widget<ElevatedButton>(find.byType(ElevatedButton)).onPressed,
          isNull,
        );
        expect(repository.signInCalls, 1);

        completion.complete();
        await pumpUntil(tester, () => bloc.state.stage == AuthUiStage.success);
        await tester.pump(const Duration(milliseconds: 400));
      },
    );

    testWidgets('renders clean product error banner for invalid credentials', (
      tester,
    ) async {
      repository.onSignIn = () async => throw const UnauthorizedFailure();
      await pumpAuth(tester);
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), 'learner@example.com');
      await tester.enterText(fields.at(1), 'wrongpass');
      final submit = find.text('Sign In');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await pumpUntil(
        tester,
        () => bloc.state.stage == AuthUiStage.serverError,
      );
      expect(find.text('Sign-in Failed'), findsOneWidget);
      expect(
        find.text('Invalid email or password. Please try again.'),
        findsOneWidget,
      );
      expect(find.textContaining('UnauthorizedFailure'), findsNothing);
    });

    testWidgets('sign-up confirmation mismatch remains frontend validation', (
      tester,
    ) async {
      await pumpAuth(tester, mode: AuthViewMode.signUp);
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), 'new@example.com');
      await tester.enterText(fields.at(1), 'secret12');
      await tester.enterText(fields.at(2), 'different');
      final submit = find.text('Create Account');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(find.text('Passwords do not match'), findsOneWidget);
      expect(repository.signUpCalls, 0);
    });

    testWidgets('confirmation-required sign-up shows inbox success state', (
      tester,
    ) async {
      repository.onSignUp = () async =>
          SessionSignUpOutcome.emailConfirmationRequired;
      await pumpAuth(tester, mode: AuthViewMode.signUp);
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), 'new@example.com');
      await tester.enterText(fields.at(1), 'secret12');
      await tester.enterText(fields.at(2), 'secret12');
      final submit = find.text('Create Account');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await pumpUntil(
        tester,
        () =>
            bloc.state.successType == AuthSuccessType.emailConfirmationRequired,
      );
      await tester.pumpAndSettle();
      expect(find.text('Check your inbox'), findsOneWidget);
      expect(find.textContaining('new@example.com'), findsOneWidget);
    });

    testWidgets('password recovery uses Bloc and existing confirmation view', (
      tester,
    ) async {
      await pumpAuth(tester, mode: AuthViewMode.forgotPassword);
      await tester.enterText(find.byType(TextFormField), 'learner@example.com');
      final submit = find.text('Send Recovery Link');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await pumpUntil(
        tester,
        () => bloc.state.successType == AuthSuccessType.passwordRecoverySent,
      );
      await tester.pumpAndSettle();
      expect(repository.recoveryCalls, 1);
      expect(find.text('Check your inbox'), findsOneWidget);
      expect(find.textContaining('learner@example.com'), findsOneWidget);
    });

    testWidgets('preserves local password visibility behavior', (tester) async {
      await pumpAuth(tester);
      expect(find.byTooltip('Show password'), findsOneWidget);
      await tester.tap(find.byTooltip('Show password'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Hide password'), findsOneWidget);
    });
  });
}
