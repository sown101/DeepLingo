import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/auth_repository.dart';
import 'auth_ui_state.dart';

sealed class AuthEvent {
  const AuthEvent();
}

final class AuthResetRequested extends AuthEvent {
  const AuthResetRequested();
}

final class AuthSignInRequested extends AuthEvent {
  const AuthSignInRequested({required this.email, required this.password});
  final String email;
  final String password;
}

final class AuthSignUpRequested extends AuthEvent {
  const AuthSignUpRequested({
    required this.email,
    required this.password,
    required this.confirmPassword,
  });
  final String email;
  final String password;
  final String confirmPassword;
}

final class AuthPasswordRecoveryRequested extends AuthEvent {
  const AuthPasswordRecoveryRequested(this.email);
  final String email;
}

final class AuthSignOutRequested extends AuthEvent {
  const AuthSignOutRequested();
}

class AuthBloc extends Bloc<AuthEvent, AuthUiState> {
  AuthBloc({required this.repository})
    : super(const AuthUiState(AuthUiStage.idle)) {
    on<AuthResetRequested>(_onReset);
    on<AuthSignInRequested>(_onSignIn);
    on<AuthSignUpRequested>(_onSignUp);
    on<AuthPasswordRecoveryRequested>(_onRecoverPassword);
    on<AuthSignOutRequested>(_onSignOut);
  }

  final AuthRepository repository;
  bool _operationInFlight = false;

  void _onReset(AuthResetRequested event, Emitter<AuthUiState> emit) {
    if (!_operationInFlight) emit(const AuthUiState(AuthUiStage.idle));
  }

  Future<void> _onSignIn(
    AuthSignInRequested event,
    Emitter<AuthUiState> emit,
  ) async {
    final email = event.email.trim();
    final validation = _validateCredentials(email, event.password);
    if (validation != null) {
      emit(_validationState(validation));
      return;
    }
    await _run(emit, () async {
      await repository.signIn(email: email, password: event.password);
      return const AuthUiState(
        AuthUiStage.success,
        successType: AuthSuccessType.signedIn,
      );
    });
  }

  Future<void> _onSignUp(
    AuthSignUpRequested event,
    Emitter<AuthUiState> emit,
  ) async {
    final email = event.email.trim();
    final credentialsError = _validateCredentials(email, event.password);
    if (credentialsError != null) {
      emit(_validationState(credentialsError));
      return;
    }
    if (event.password.length < 6) {
      emit(_validationState('Password must be at least 6 characters long.'));
      return;
    }
    if (event.password != event.confirmPassword) {
      emit(_validationState('Passwords do not match.'));
      return;
    }
    await _run(emit, () async {
      final outcome = await repository.signUp(
        email: email,
        password: event.password,
      );
      return AuthUiState(
        AuthUiStage.success,
        successType: outcome == SessionSignUpOutcome.authenticated
            ? AuthSuccessType.signedIn
            : AuthSuccessType.emailConfirmationRequired,
        email: email,
      );
    });
  }

  Future<void> _onRecoverPassword(
    AuthPasswordRecoveryRequested event,
    Emitter<AuthUiState> emit,
  ) async {
    final email = event.email.trim();
    if (!_isValidEmail(email)) {
      emit(_validationState('Please enter a valid email address.'));
      return;
    }
    await _run(emit, () async {
      await repository.recoverPassword(email);
      return AuthUiState(
        AuthUiStage.success,
        successType: AuthSuccessType.passwordRecoverySent,
        email: email,
      );
    });
  }

  Future<void> _onSignOut(
    AuthSignOutRequested event,
    Emitter<AuthUiState> emit,
  ) async {
    await _run(emit, () async {
      await repository.signOut();
      return const AuthUiState(
        AuthUiStage.success,
        successType: AuthSuccessType.signedOut,
      );
    });
  }

  Future<void> _run(
    Emitter<AuthUiState> emit,
    Future<AuthUiState> Function() operation,
  ) async {
    if (_operationInFlight) return;
    _operationInFlight = true;
    emit(const AuthUiState(AuthUiStage.submitting));
    try {
      emit(await operation());
    } on ValidationFailure catch (failure) {
      emit(AuthUiState(AuthUiStage.validationError, failure: failure));
    } on AppFailure catch (failure) {
      emit(AuthUiState(AuthUiStage.serverError, failure: failure));
    } catch (_) {
      emit(
        const AuthUiState(AuthUiStage.serverError, failure: UnknownFailure()),
      );
    } finally {
      _operationInFlight = false;
    }
  }

  AuthUiState _validationState(String message) => AuthUiState(
    AuthUiStage.validationError,
    failure: ValidationFailure(detail: message),
  );

  String? _validateCredentials(String email, String password) {
    if (!_isValidEmail(email)) return 'Please enter a valid email address.';
    if (password.isEmpty) return 'Password cannot be empty.';
    return null;
  }

  bool _isValidEmail(String email) {
    final at = email.indexOf('@');
    final dot = email.lastIndexOf('.');
    return at > 0 && dot > at + 1 && dot < email.length - 1;
  }
}
