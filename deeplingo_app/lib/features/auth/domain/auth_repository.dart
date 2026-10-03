import '../../../core/auth/session_manager.dart';

abstract interface class AuthRepository {
  Future<void> signIn({required String email, required String password});
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  });
  Future<void> recoverPassword(String email);
  Future<void> signOut();
}
