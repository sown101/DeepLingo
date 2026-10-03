import '../../../core/auth/session_manager.dart';
import '../../../core/errors/app_failure.dart';
import '../domain/auth_repository.dart';

class SessionAuthRepository implements AuthRepository {
  const SessionAuthRepository(this._session);

  final SessionManager _session;

  @override
  Future<void> signIn({required String email, required String password}) =>
      _guard(() => _session.signIn(email: email, password: password));

  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) => _guard(() => _session.signUp(email: email, password: password));

  @override
  Future<void> recoverPassword(String email) =>
      _guard(() => _session.recoverPassword(email));

  @override
  Future<void> signOut() => _guard(_session.signOut);

  Future<T> _guard<T>(Future<T> Function() operation) async {
    try {
      return await operation();
    } on AppFailure {
      rethrow;
    } catch (_) {
      throw const UnknownFailure();
    }
  }
}
