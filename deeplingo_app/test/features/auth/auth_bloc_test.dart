import 'dart:async';

import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/auth/application/auth_bloc.dart';
import 'package:deeplingo_app/features/auth/application/auth_ui_state.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fakes.dart';

void main() {
  late FakeAuthRepository repository;
  late AuthBloc bloc;

  setUp(() {
    repository = FakeAuthRepository();
    bloc = AuthBloc(repository: repository);
  });

  tearDown(() => bloc.close());

  test('sign in emits idle -> submitting -> success', () async {
    final states = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<AuthUiState>().having(
          (state) => state.stage,
          'stage',
          AuthUiStage.submitting,
        ),
        isA<AuthUiState>()
            .having((state) => state.stage, 'stage', AuthUiStage.success)
            .having(
              (state) => state.successType,
              'success',
              AuthSuccessType.signedIn,
            ),
      ]),
    );
    bloc.add(
      const AuthSignInRequested(
        email: ' learner@example.com ',
        password: 'secret12',
      ),
    );
    await states;
    expect(repository.signInCalls, 1);
    expect(repository.lastEmail, 'learner@example.com');
  });

  test('server failure emits submitting -> serverError', () async {
    repository.onSignIn = () async => throw const ServerFailure();
    final states = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<AuthUiState>().having(
          (state) => state.stage,
          'stage',
          AuthUiStage.submitting,
        ),
        isA<AuthUiState>()
            .having((state) => state.stage, 'stage', AuthUiStage.serverError)
            .having((state) => state.failure, 'failure', isA<ServerFailure>()),
      ]),
    );
    bloc.add(
      const AuthSignInRequested(
        email: 'learner@example.com',
        password: 'secret12',
      ),
    );
    await states;
  });

  test('validation errors do not call repository', () async {
    final state = expectLater(
      bloc.stream,
      emits(
        isA<AuthUiState>()
            .having(
              (value) => value.stage,
              'stage',
              AuthUiStage.validationError,
            )
            .having(
              (value) => value.failure,
              'failure',
              isA<ValidationFailure>(),
            ),
      ),
    );
    bloc.add(
      const AuthSignUpRequested(
        email: 'learner@example.com',
        password: 'secret12',
        confirmPassword: 'different',
      ),
    );
    await state;
    expect(repository.signUpCalls, 0);
  });

  test(
    'duplicate submissions are ignored while an operation is in flight',
    () async {
      final completion = Completer<void>();
      repository.onSignIn = () => completion.future;
      bloc.add(
        const AuthSignInRequested(
          email: 'learner@example.com',
          password: 'secret12',
        ),
      );
      await Future<void>.delayed(Duration.zero);
      bloc.add(
        const AuthSignInRequested(
          email: 'learner@example.com',
          password: 'secret12',
        ),
      );
      await Future<void>.delayed(Duration.zero);
      expect(repository.signInCalls, 1);
      final success = expectLater(
        bloc.stream,
        emits(
          isA<AuthUiState>().having(
            (state) => state.stage,
            'stage',
            AuthUiStage.success,
          ),
        ),
      );
      completion.complete();
      await success;
    },
  );

  test('sign up models confirmation-required without authenticating', () async {
    repository.onSignUp = () async =>
        SessionSignUpOutcome.emailConfirmationRequired;
    final states = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<AuthUiState>().having(
          (state) => state.stage,
          'stage',
          AuthUiStage.submitting,
        ),
        isA<AuthUiState>()
            .having(
              (state) => state.successType,
              'success',
              AuthSuccessType.emailConfirmationRequired,
            )
            .having((state) => state.email, 'email', 'new@example.com'),
      ]),
    );
    bloc.add(
      const AuthSignUpRequested(
        email: 'new@example.com',
        password: 'secret12',
        confirmPassword: 'secret12',
      ),
    );
    await states;
  });

  test('password recovery and sign out expose typed success states', () async {
    var expectation = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<AuthUiState>().having(
          (state) => state.stage,
          'stage',
          AuthUiStage.submitting,
        ),
        isA<AuthUiState>().having(
          (state) => state.successType,
          'success',
          AuthSuccessType.passwordRecoverySent,
        ),
      ]),
    );
    bloc.add(const AuthPasswordRecoveryRequested('learner@example.com'));
    await expectation;

    expectation = expectLater(
      bloc.stream,
      emitsInOrder([
        isA<AuthUiState>().having(
          (state) => state.stage,
          'stage',
          AuthUiStage.submitting,
        ),
        isA<AuthUiState>().having(
          (state) => state.successType,
          'success',
          AuthSuccessType.signedOut,
        ),
      ]),
    );
    bloc.add(const AuthSignOutRequested());
    await expectation;
    expect(repository.recoveryCalls, 1);
    expect(repository.signOutCalls, 1);
  });
}
