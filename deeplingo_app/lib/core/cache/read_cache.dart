import 'package:flutter/foundation.dart';

import '../auth/session_manager.dart';

/// Principal-scoped, in-memory cache of learner read projections.
///
/// Screens show the last known value immediately and revalidate in the
/// background. Values are display hints only: every fetch still goes to the
/// backend, and any write marks everything stale because the server, not the
/// client, decides which projections a write changed.
class ReadCache extends ChangeNotifier {
  ReadCache(this._session) : _principal = _session.principalId {
    _session.addListener(_onSessionChanged);
  }

  final SessionManager _session;
  String? _principal;
  int _epoch = 0;
  final Map<String, Object?> _values = {};
  final Set<String> _stale = {};
  final Map<String, Future<Object?>> _inFlight = {};

  T? peek<T>(String key) {
    final value = _values[key];
    return value is T ? value : null;
  }

  bool isStale(String key) => !_values.containsKey(key) || _stale.contains(key);

  /// Always loads from the backend; concurrent callers share one request.
  Future<T> fetch<T>(String key, Future<T> Function() load) {
    final pending = _inFlight[key];
    if (pending != null) return pending.then((value) => value as T);
    final epoch = _epoch;
    final future = load();
    _inFlight[key] = future;
    future.then(
      (value) {
        if (epoch != _epoch) return;
        _inFlight.remove(key);
        _values[key] = value;
        _stale.remove(key);
      },
      onError: (Object _) {
        if (epoch == _epoch) _inFlight.remove(key);
      },
    );
    return future;
  }

  /// Called after every write; kept-alive screens revalidate when visible.
  void markAllStale() {
    _stale.addAll(_values.keys);
    _inFlight.clear();
    _epoch++;
    notifyListeners();
  }

  /// Drops everything without notifying: a principal change tears down the
  /// signed-in shell, so there is nothing to revalidate.
  void clear() {
    _values.clear();
    _stale.clear();
    _inFlight.clear();
    _epoch++;
  }

  void _onSessionChanged() {
    final principal = _session.status == SessionStatus.authenticated
        ? _session.principalId
        : null;
    if (principal == _principal) return;
    _principal = principal;
    clear();
  }

  @override
  void dispose() {
    _session.removeListener(_onSessionChanged);
    super.dispose();
  }
}
