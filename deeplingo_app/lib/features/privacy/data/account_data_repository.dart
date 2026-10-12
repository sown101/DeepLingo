import 'dart:convert';

import '../../../core/api/api_client.dart';
import '../../../core/errors/app_failure.dart';

/// Everything stored about the signed-in learner (privacy notice: right to access).
abstract interface class AccountDataRepository {
  /// The learner export as pretty-printed JSON text.
  Future<String> exportJson();
}

class ApiAccountDataRepository implements AccountDataRepository {
  const ApiAccountDataRepository(this.api);
  final ApiClient api;

  @override
  Future<String> exportJson() async {
    final value = await api.get('/learner/me/export');
    if (value is! Map || value['format'] != 'deeplingo-learner-export-v1') {
      throw const UnknownFailure(detail: 'Invalid data export');
    }
    return const JsonEncoder.withIndent('  ').convert(value);
  }
}
