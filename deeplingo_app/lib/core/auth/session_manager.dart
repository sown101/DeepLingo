import 'package:flutter/foundation.dart';

enum SessionStatus { restoring, authenticated, unauthenticated }

enum SessionSignUpOutcome { authenticated, emailConfirmationRequired }

/// The only JWT source used by the learner API client.
abstract class SessionManager extends ChangeNotifier {
  SessionStatus get status;
  String? get accessToken;

  /// Local persistence namespace only; the backend still verifies JWT ownership.
  String? get principalId => null;
  Future<void> restore();
  Future<void> signIn({required String email, required String password});
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  });
  Future<void> recoverPassword(String email);
  Future<void> signOut();

  /// Clears local auth authority after the learner API rejects the JWT.
  Future<void> invalidate();
}
