import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/features/auth/domain/auth_repository.dart';

class FakeAuthRepository implements AuthRepository {
  int signInCalls = 0;
  int signUpCalls = 0;
  int recoveryCalls = 0;
  int signOutCalls = 0;
  String? lastEmail;
  String? lastPassword;

  Future<void> Function()? onSignIn;
  Future<SessionSignUpOutcome> Function()? onSignUp;
  Future<void> Function()? onRecoverPassword;
  Future<void> Function()? onSignOut;

  @override
  Future<void> signIn({required String email, required String password}) async {
    signInCalls++;
    lastEmail = email;
    lastPassword = password;
    await onSignIn?.call();
  }

  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async {
    signUpCalls++;
    lastEmail = email;
    lastPassword = password;
    return await onSignUp?.call() ?? SessionSignUpOutcome.authenticated;
  }

  @override
  Future<void> recoverPassword(String email) async {
    recoveryCalls++;
    lastEmail = email;
    await onRecoverPassword?.call();
  }

  @override
  Future<void> signOut() async {
    signOutCalls++;
    await onSignOut?.call();
  }
}
