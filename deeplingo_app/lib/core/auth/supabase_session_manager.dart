import 'dart:async';

import 'package:supabase_flutter/supabase_flutter.dart';

import 'session_manager.dart';
import 'supabase_auth_failure_mapper.dart';

class SupabaseSessionManager extends SessionManager {
  SupabaseSessionManager(this._client) {
    _subscription = _client.auth.onAuthStateChange.listen(
      (event) => _update(event.session),
      onError: (Object error, StackTrace stackTrace) {
        // Offline refresh is recoverable; retain the last session.
      },
    );
  }
  final SupabaseClient _client;
  late final StreamSubscription<AuthState> _subscription;
  SessionStatus _status = SessionStatus.restoring;
  @override
  SessionStatus get status => _status;
  @override
  String? get accessToken => _client.auth.currentSession?.accessToken;
  @override
  String? get principalId => _status == SessionStatus.authenticated
      ? _client.auth.currentUser?.id
      : null;
  void _update(Session? session) {
    _status = session == null
        ? SessionStatus.unauthenticated
        : SessionStatus.authenticated;
    notifyListeners();
  }

  @override
  Future<void> restore() async => _update(_client.auth.currentSession);

  /// Access tokens live about an hour. After the app was in the background or
  /// closed, the stored token may already be expired before Supabase's own
  /// refresh runs, so refresh before use instead of letting the API reject it.
  static const _refreshMargin = Duration(seconds: 60);
  Future<bool>? _refreshing;

  @override
  Future<String?> freshAccessToken() async {
    final session = _client.auth.currentSession;
    if (session == null) return null;
    final expiresAt = session.expiresAt;
    final expiresSoon =
        expiresAt == null ||
        DateTime.fromMillisecondsSinceEpoch(expiresAt * 1000)
            .isBefore(DateTime.now().add(_refreshMargin));
    if (expiresSoon) await _refresh();
    return _client.auth.currentSession?.accessToken;
  }

  @override
  Future<bool> refreshAfterRejection() => _refresh();

  // One refresh at a time; concurrent requests share it.
  Future<bool> _refresh() => _refreshing ??= () async {
    try {
      final response = await _client.auth.refreshSession();
      return response.session != null;
    } catch (_) {
      // Offline or revoked: callers keep the old token or sign out on 401.
      return false;
    } finally {
      _refreshing = null;
    }
  }();
  @override
  Future<void> signIn({required String email, required String password}) async {
    try {
      final response = await _client.auth.signInWithPassword(
        email: email,
        password: password,
      );
      if (response.session == null) {
        throw const AuthException('Session was not established');
      }
    } catch (error) {
      throw mapSupabaseAuthFailure(error);
    }
  }

  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async {
    try {
      final response = await _client.auth.signUp(
        email: email,
        password: password,
      );
      return response.session == null
          ? SessionSignUpOutcome.emailConfirmationRequired
          : SessionSignUpOutcome.authenticated;
    } catch (error) {
      throw mapSupabaseAuthFailure(error);
    }
  }

  @override
  Future<void> recoverPassword(String email) async {
    try {
      // No redirect is supplied until platform deep links and a reset-complete
      // route exist. Supabase therefore uses the project's configured SITE_URL.
      await _client.auth.resetPasswordForEmail(email);
    } catch (error) {
      throw mapSupabaseAuthFailure(error);
    }
  }

  @override
  Future<void> signOut() async {
    try {
      await _client.auth.signOut();
    } catch (error) {
      // Supabase clears local persistence before its remote revoke request.
      if (_client.auth.currentSession == null) {
        _update(null);
        return;
      }
      throw mapSupabaseAuthFailure(error);
    }
  }

  @override
  Future<void> invalidate() async {
    try {
      await _client.auth.signOut(scope: SignOutScope.local);
    } catch (_) {
      // A rejected/expired JWT must not retain local authenticated authority.
    } finally {
      _update(null);
    }
  }

  @override
  void dispose() {
    _subscription.cancel();
    super.dispose();
  }
}
