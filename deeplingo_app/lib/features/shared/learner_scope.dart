import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';

import '../../core/auth/session_manager.dart';

/// Discards private results and form state when the authenticated learner changes.
mixin LearnerScope<T extends StatefulWidget> on State<T> {
  SessionManager? _scopeSession;
  String? _scopePrincipal;
  int _scopeRevision = 0;
  int get scopeRevision => _scopeRevision;
  bool currentScope(int revision) =>
      mounted &&
      revision == _scopeRevision &&
      (_scopeSession == null ||
          (_scopeSession!.status == SessionStatus.authenticated &&
              _scopePrincipal == _scopeSession!.principalId));
  void initLearnerScope() {
    _scopeSession = context.read<SessionManager?>();
    _scopePrincipal = _scopeSession?.principalId;
    _scopeSession?.addListener(_scopeChanged);
  }

  void _scopeChanged() {
    if (_scopeSession!.principalId == _scopePrincipal &&
        _scopeSession!.status == SessionStatus.authenticated) {
      return;
    }
    _scopeRevision++;
    _scopePrincipal = _scopeSession!.principalId;
    learnerScopeChanged(_scopeSession!.status == SessionStatus.authenticated);
  }

  void learnerScopeChanged(bool authenticated);
  @override
  void dispose() {
    _scopeSession?.removeListener(_scopeChanged);
    super.dispose();
  }
}
