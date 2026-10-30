import 'dart:convert';
import 'dart:math';

import 'package:shared_preferences/shared_preferences.dart';

import '../../../../core/auth/session_manager.dart';
import '../../../../core/errors/app_failure.dart';
import '../domain/activity_feedback.dart';

const pendingAttemptStorageKey = 'deeplingo.pending-attempts.v1';

abstract interface class PendingAttemptStorage {
  Future<String?> read();
  Future<void> write(String value);
  Future<void> clear();
}

class PreferencesPendingAttemptStorage implements PendingAttemptStorage {
  PreferencesPendingAttemptStorage() : _preferences = SharedPreferencesAsync();
  final SharedPreferencesAsync _preferences;
  @override
  Future<String?> read() => _preferences.getString(pendingAttemptStorageKey);
  @override
  Future<void> write(String value) =>
      _preferences.setString(pendingAttemptStorageKey, value);
  @override
  Future<void> clear() => _preferences.remove(pendingAttemptStorageKey);
}

class MemoryPendingAttemptStorage implements PendingAttemptStorage {
  String? value;
  @override
  Future<String?> read() async => value;
  @override
  Future<void> write(String value) async {
    this.value = value;
  }

  @override
  Future<void> clear() async {
    value = null;
  }
}

class PendingAttempt {
  const PendingAttempt({
    required this.activityId,
    required this.sessionId,
    required this.submissionId,
    required this.answer,
    this.attemptId,
  });
  final String activityId;
  final String sessionId;
  final String submissionId;
  final ActivityAnswer answer;
  final String? attemptId;
  Map<String, Object?> toJson() => {
    'activity_id': activityId,
    'session_id': sessionId,
    'submission_id': submissionId,
    'raw_response': answer.toJson(),
    if (attemptId != null) 'attempt_id': attemptId,
  };
  factory PendingAttempt.fromJson(Map<String, dynamic> value) {
    final raw = value['raw_response'];
    if (raw is! Map ||
        raw.length != 1 ||
        !value.keys.every(
          {
            'activity_id',
            'session_id',
            'submission_id',
            'raw_response',
            'attempt_id',
          }.contains,
        ) ||
        value['activity_id'] is! String ||
        value['session_id'] is! String ||
        value['submission_id'] is! String ||
        !RegExp(
          r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$',
          caseSensitive: false,
        ).hasMatch(value['submission_id'] as String) ||
        (value['attempt_id'] != null && value['attempt_id'] is! String)) {
      throw const FormatException('Invalid pending transport state');
    }
    final ActivityAnswer answer;
    if (raw['text'] is String) {
      answer = TextActivityAnswer(raw['text'] as String);
    } else if (raw['selected_option'] is int) {
      answer = McqActivityAnswer(raw['selected_option'] as int);
    } else {
      throw const FormatException('Invalid pending response');
    }
    return PendingAttempt(
      activityId: value['activity_id'] as String,
      sessionId: value['session_id'] as String,
      submissionId: value['submission_id'] as String,
      answer: answer,
      attemptId: value['attempt_id'] as String?,
    );
  }
}

class PendingAttemptStore {
  PendingAttemptStore({required this.session, required this.storage}) {
    _principal = session.principalId;
    _initialized = session.status != SessionStatus.restoring;
    session.addListener(_authChanged);
    if (session.status == SessionStatus.unauthenticated) _queueClear();
  }
  final SessionManager session;
  final PendingAttemptStorage storage;
  String? _principal;
  bool _initialized = false;
  bool _clearRequired = false;
  int _generation = 0;
  Future<void> _tail = Future<void>.value();
  void _authChanged() {
    if (session.status == SessionStatus.restoring) return;
    final next = session.status == SessionStatus.authenticated
        ? session.principalId
        : null;
    if (!_initialized) {
      _initialized = true;
      _principal = next;
      _generation++;
      if (next != null) {
        return; // Same-principal restoration validates the durable envelope.
      }
    } else if (next == _principal) {
      return;
    }
    _principal = next;
    _generation++;
    _queueClear();
  }

  void _queueClear() {
    _clearRequired = true;
    _tail = _tail
        .then((_) async {
          await storage.clear();
          _clearRequired = false;
        })
        .catchError(
          (Object _) {},
        ); // Every next operation retries cleanup before reading.
  }

  Future<T> _run<T>(
    Future<T> Function(String principal, int generation) action,
  ) {
    final principal = session.principalId;
    final generation = _generation;
    final operation = _tail.then((_) async {
      if (principal == null) throw const UnauthorizedFailure();
      _check(principal, generation);
      if (_clearRequired) {
        await storage.clear();
        _check(principal, generation);
        _clearRequired = false;
      }
      return action(principal, generation);
    });
    _tail = operation.then<void>(
      (_) {},
      onError: (Object _, StackTrace stack) {},
    );
    return operation;
  }

  void _check(String principal, int generation) {
    if (_generation != generation ||
        session.principalId != principal ||
        session.status != SessionStatus.authenticated) {
      throw const UnauthorizedFailure();
    }
  }

  Future<Map<String, dynamic>> _load(String principal, int generation) async {
    final text = await storage.read();
    _check(principal, generation);
    if (text == null) return {};
    final value = jsonDecode(text);
    if (value is! Map || value['records'] is! Map) {
      throw const UnknownFailure(detail: 'Invalid pending transport state');
    }
    if (value['principal_id'] != principal) {
      await storage.clear();
      _check(principal, generation);
      return {};
    }
    final records = Map<String, dynamic>.from(value['records'] as Map);
    for (final entry in records.values) {
      PendingAttempt.fromJson(Map<String, dynamic>.from(entry as Map));
    }
    return records;
  }

  Future<void> _save(
    String principal,
    int generation,
    Map<String, dynamic> records,
  ) async {
    _check(principal, generation);
    if (records.isEmpty) {
      await storage.clear();
    } else {
      await storage.write(
        jsonEncode({'principal_id': principal, 'records': records}),
      );
    }
    _check(principal, generation);
  }

  Future<PendingAttempt?> read(String context) =>
      _run((principal, generation) async {
        final records = await _load(principal, generation);
        final value = records[context];
        return value == null
            ? null
            : PendingAttempt.fromJson(Map<String, dynamic>.from(value as Map));
      });
  Future<PendingAttempt> prepare(
    String context,
    String sessionId,
    String activityId,
    ActivityAnswer answer,
  ) => _run((principal, generation) async {
    final records = await _load(principal, generation);
    final value = records[context];
    if (value != null) {
      final old = PendingAttempt.fromJson(
        Map<String, dynamic>.from(value as Map),
      );
      if (old.activityId != activityId ||
          jsonEncode(old.answer.toJson()) != jsonEncode(answer.toJson())) {
        throw const SubmissionConflictFailure();
      }
      return old;
    }
    final pending = PendingAttempt(
      activityId: activityId,
      sessionId: sessionId,
      submissionId: _uuid(),
      answer: answer,
    );
    // Typed learner answer only; never persist execution/feedback/authority.
    records[context] = pending.toJson();
    await _save(principal, generation, records);
    return pending;
  });
  Future<void> receipt(String context, String submissionId, String attemptId) =>
      _run((principal, generation) async {
        final records = await _load(principal, generation);
        final value = records[context];
        if (value == null || (value as Map)['submission_id'] != submissionId) {
          throw const UnauthorizedFailure();
        }
        records[context] = {
          ...Map<String, dynamic>.from(value),
          'attempt_id': attemptId,
        };
        await _save(principal, generation, records);
      });
  Future<void> complete(String attemptId) =>
      _run((principal, generation) async {
        final records = await _load(principal, generation);
        records.removeWhere(
          (_, value) => (value as Map)['attempt_id'] == attemptId,
        );
        await _save(principal, generation, records);
      });
  Future<void> discard(String context, String submissionId) =>
      _run((principal, generation) async {
        final records = await _load(principal, generation);
        if ((records[context] as Map?)?['submission_id'] == submissionId) {
          records.remove(context);
          await _save(principal, generation, records);
        }
      });
  void dispose() => session.removeListener(_authChanged);
}

String _uuid() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}
