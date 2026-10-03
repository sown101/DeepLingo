// Development-only Android entrypoint; imports unchanged production adapters.
// Build-time disposable credentials must come from a private temporary file.
import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/supabase_session_manager.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/config/app_config.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/learning_session/data/api_learning_session_repository.dart';
import 'package:deeplingo_app/features/shared/activity/data/pending_attempt_store.dart';
import 'package:deeplingo_app/features/shared/activity/domain/activity_feedback.dart';

const _emailA = String.fromEnvironment('V6B1C_EMAIL_A');
const _passwordA = String.fromEnvironment('V6B1C_PASSWORD_A');
const _idA = String.fromEnvironment('V6B1C_ID_A');
const _itemA = String.fromEnvironment('V6B1C_ITEM_A');
const _emailB = String.fromEnvironment('V6B1C_EMAIL_B');
const _passwordB = String.fromEnvironment('V6B1C_PASSWORD_B');
const _idB = String.fromEnvironment('V6B1C_ID_B');
const _itemB = String.fromEnvironment('V6B1C_ITEM_B');
const _marker = 'deeplingo.v6b1c.native-harness-phase';

Future<Map<String, dynamic>> control(Map<String, Object?> value) async {
  final response = await http.post(Uri.parse('http://127.0.0.1:18103/__proof'), body: jsonEncode(value));
  if (response.statusCode != 200) throw StateError('Harness controller unavailable');
  return jsonDecode(response.body) as Map<String, dynamic>;
}

void ensure(bool condition, String safeMessage) {
  if (!condition) throw StateError(safeMessage);
}

Future<void> waitPrincipal(SessionManager session, String? id) async {
  for (var i = 0; i < 100; i++) {
    if (session.principalId == id && session.status != SessionStatus.restoring) return;
    await Future<void>.delayed(const Duration(milliseconds: 50));
  }
  throw StateError('Auth principal did not settle');
}

Future<void> proof() async {
  final config = AppConfig.fromEnvironment();
  ensure(config.supabaseUrl == 'https://sqlcckgdfxyrepqawahn.supabase.co' && _idA.isNotEmpty && _idB.isNotEmpty, 'Wrong harness project/config');
  await Supabase.initialize(url: config.supabaseUrl, publishableKey: config.supabasePublishableKey);
  final session = SupabaseSessionManager(Supabase.instance.client);
  final storage = PreferencesPendingAttemptStorage();
  final pending = PendingAttemptStore(session: session, storage: storage);
  final apiReads = <String>[];
  final api = ApiClient(baseUrl: config.apiBaseUrl, session: session, httpClient: http.Client(), onRequest: (method, path, status) {
    if (method == 'GET' && path.endsWith('/execute') && status == 200) apiReads.add(path);
  });
  final repo = ApiLearningSessionRepository(api, pending: pending);
  final preferences = SharedPreferencesAsync();
  final phase = await preferences.getString(_marker);
  await session.restore();
  if (phase == null) {
    if (session.principalId != _idA) {
      await session.signOut();
      await waitPrincipal(session, null);
      await session.signIn(email: _emailA, password: _passwordA);
      await waitPrincipal(session, _idA);
    }
    final summary = await repo.startOrResumeVideoSession(_itemA);
    final next = await repo.loadNext(summary.sessionId);
    final activity = next.currentActivity!;
    const answer = TextActivityAnswer('v6b1c native Android learner input');
    final item = await pending.prepare('practice:$_itemA', summary.sessionId, activity.sessionActivityId, answer);
    ensure(item.attemptId == null, 'Phase one must have unknown receipt');
    await preferences.setString(_marker, jsonEncode({'submission_id': item.submissionId, 'activity_id': item.activityId}));
    await control({'arm_loss': 1});
    var lost = false;
    try { await repo.submitAttempt(activity.sessionActivityId, answer); }
    on AppFailure { lost = true; }
    ensure(lost, 'Gateway did not discard the committed receipt');
    final saved = await pending.read('practice:$_itemA');
    ensure(saved?.submissionId == item.submissionId && saved?.attemptId == null, 'Pending was not retained');
    await control({'evidence': {'android_native_phase1_ready': {'principal_id': session.principalId, 'submission_id': item.submissionId, 'activity_id': item.activityId, 'pending_plugin_acknowledged': true, 'receipt_unknown': true}}});
    return; // Controller now force-stops THIS process, leaving native storage.
  }
  final marker = jsonDecode(phase) as Map<String, dynamic>;
  ensure(session.principalId == _idA, 'Same authenticated learner did not restore');
  final restored = await pending.read('practice:$_itemA');
  ensure(restored?.submissionId == marker['submission_id'] && restored?.attemptId == null, 'Native durable pending did not survive process death');
  await control({'evidence': {'android_native_phase1_ready': {'principal_id': session.principalId, 'submission_id': restored!.submissionId, 'activity_id': restored.activityId, 'pending_plugin_acknowledged': true, 'receipt_unknown': true, 'restored_existing_command': true}}});
  // Controller may restart the process again before permitting reconciliation.
  // This gate stores no receipt or learner authority, and never creates a key.
  while ((await control({}))['gates']['android_native_resume_allowed'] == null) {
    await Future<void>.delayed(const Duration(milliseconds: 300));
  }
  await repo.startOrResumeVideoSession(_itemA);
  final recovered = await repo.recoverPending();
  ensure(recovered != null && recovered.activity.sessionActivityId == marker['activity_id'], 'Authoritative recovery unavailable');
  final feedback = await repo.assessAttempt(recovered!.receipt.attemptId);
  ensure(feedback.outcome != ActivityAssessmentOutcome.uncertain, 'Assessment did not complete');
  ensure(await pending.read('practice:$_itemA') == null, 'Parsed feedback did not clear pending');
  ensure(apiReads.isNotEmpty, 'Recovery must read authoritative execution');
  await control({'evidence': {'android_native_reconciliation': {'same_user_auth_restored_without_signin': true, 'submission_id': marker['submission_id'], 'attempt_id': recovered.receipt.attemptId, 'authoritative_execution_gets': apiReads, 'production_adapter_assessment_parsed': true, 'pending_cleared_after_feedback': true}}});
  final next = await repo.loadNext(recovered.sessionId);
  final isolated = await pending.prepare('practice:$_itemA', recovered.sessionId, next.currentActivity!.sessionActivityId, const TextActivityAnswer('v6b1c native Android isolated pending'));
  await control({'arm_loss': 1});
  try { await repo.submitAttempt(isolated.activityId, isolated.answer); }
  on AppFailure { /* Retain the original pending record. */ }
  ensure((await pending.read('practice:$_itemA'))?.submissionId == isolated.submissionId, 'Isolation fixture missing');
  await session.signOut();
  await waitPrincipal(session, null);
  await session.signIn(email: _emailB, password: _passwordB);
  await waitPrincipal(session, _idB);
  ensure(await pending.read('practice:$_itemA') == null, 'B restored A pending');
  ensure(await storage.read() == null, 'Logout did not clear native storage');
  await repo.startOrResumeVideoSession(_itemB);
  ensure(await repo.recoverPending() == null, 'B reconciled A pending');
  await control({'evidence': {'android_principal_isolation': {'pending_user_a': _idA, 'user_b': _idB, 'submission_id': isolated.submissionId, 'logout_cleared': true, 'b_did_not_restore_or_reconcile': true, 'real_native_plugin_and_hosted_auth': true}, 'android_native_harness_finished': {'passed': true}}});
  await preferences.remove(_marker);
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const MaterialApp(home: Scaffold(body: Center(child: Text('6B-1C native process-death proof')))));
  try { await proof(); }
  catch (error) {
    await control({'evidence': {'android_native_harness_failure': {'error_type': error.runtimeType.toString(), 'safe_detail': error is StateError ? error.message.toString() : 'redacted'}}});
  }
}
