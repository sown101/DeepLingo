import '../../../core/errors/app_failure.dart';

enum AuthUiStage { idle, submitting, success, validationError, serverError }

enum AuthSuccessType {
  signedIn,
  emailConfirmationRequired,
  passwordRecoverySent,
  signedOut,
}

/// Application-owned auth state consumed by the production presentation.
class AuthUiState {
  const AuthUiState(this.stage, {this.failure, this.successType, this.email});
  final AuthUiStage stage;
  final AppFailure? failure;
  final AuthSuccessType? successType;
  final String? email;
}
