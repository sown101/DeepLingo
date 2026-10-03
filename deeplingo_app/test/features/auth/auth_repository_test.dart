import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/auth/data/session_auth_repository.dart';
import 'package:flutter_test/flutter_test.dart';

class FakeSessionManager extends SessionManager {
  Object? error;
  SessionSignUpOutcome signUpOutcome = SessionSignUpOutcome.authenticated;
  String? operation;
  String? email;
  String? password;

  @override
  String? get accessToken => null;
  @override
  SessionStatus get status => SessionStatus.unauthenticated;
  void _failIfNeeded() {
    if (error != null) throw error!;
  }

  @override
  Future<void> signIn({required String email, required String password}) async {
    operation = 'signIn';
    this.email = email;
    this.password = password;
    _failIfNeeded();
  }

  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async {
    operation = 'signUp';
    this.email = email;
    this.password = password;
    _failIfNeeded();
    return signUpOutcome;
  }

  @override
  Future<void> recoverPassword(String email) async {
    operation = 'recoverPassword';
    this.email = email;
    _failIfNeeded();
  }

  @override
  Future<void> signOut() async {
    operation = 'signOut';
    _failIfNeeded();
  }

  @override
  Future<void> restore() async {}
  @override
  Future<void> invalidate() async {}
}

void main() {
  late FakeSessionManager session;
  late SessionAuthRepository repository;

  setUp(() {
    session = FakeSessionManager();
    repository = SessionAuthRepository(session);
  });

  test('sign in delegates credentials without persisting them', () async {
    await repository.signIn(email: 'learner@example.com', password: 'secret12');
    expect(session.operation, 'signIn');
    expect(session.email, 'learner@example.com');
    expect(session.password, 'secret12');
  });

  test('invalid credentials remain a typed unauthorized failure', () async {
    session.error = const UnauthorizedFailure();
    await expectLater(
      repository.signIn(email: 'learner@example.com', password: 'wrong'),
      throwsA(isA<UnauthorizedFailure>()),
    );
  });

  test('network failures remain typed', () async {
    session.error = const NetworkFailure();
    await expectLater(
      repository.signIn(email: 'learner@example.com', password: 'secret12'),
      throwsA(isA<NetworkFailure>()),
    );
  });

  test('sign up returns actual email-confirmation outcome', () async {
    session.signUpOutcome = SessionSignUpOutcome.emailConfirmationRequired;
    expect(
      await repository.signUp(email: 'new@example.com', password: 'secret12'),
      SessionSignUpOutcome.emailConfirmationRequired,
    );
    expect(session.operation, 'signUp');
  });

  test('password recovery delegates email', () async {
    await repository.recoverPassword('learner@example.com');
    expect(session.operation, 'recoverPassword');
    expect(session.email, 'learner@example.com');
  });

  test('sign out delegates to session authority', () async {
    await repository.signOut();
    expect(session.operation, 'signOut');
  });

  test('unexpected errors are normalized', () async {
    session.error = StateError('raw SDK detail');
    await expectLater(repository.signOut(), throwsA(isA<UnknownFailure>()));
  });
}
