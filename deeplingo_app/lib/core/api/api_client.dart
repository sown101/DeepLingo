import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../auth/session_manager.dart';
import '../errors/app_failure.dart';

typedef ApiLogHook = void Function(String method, String path, int? statusCode);

/// One in-memory file part for multipart uploads (e.g. a speaking WAV clip).
class MultipartBytes {
  const MultipartBytes({
    required this.field,
    required this.filename,
    required this.bytes,
  });
  final String field;
  final String filename;
  final List<int> bytes;
}

/// Paths are relative to /api/v1/v3; feature repositories never attach JWTs.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required this.session,
    required http.Client httpClient,
    this.timeout = const Duration(seconds: 15),
    this.onRequest,
    this.onWrite,
  }) : _baseUrl = Uri.parse(baseUrl.replaceFirst(RegExp(r'/$'), '')),
       _http = httpClient;
  final Uri _baseUrl;

  /// Base URL of the V3 API, for clients that are not HTTP (realtime WebSocket).
  Uri get baseUrl => _baseUrl;
  final SessionManager session;
  final http.Client _http;
  final Duration timeout;
  final ApiLogHook? onRequest;

  /// Runs after every non-GET request, even a failed or timed-out one, because
  /// its server-side effect is unknown to the client (read caches go stale).
  final VoidCallback? onWrite;

  Future<Object?> get(String path, {Map<String, Object>? query}) =>
      request('GET', path, query: query);
  Future<Object?> post(String path, {Object? body}) =>
      request('POST', path, body: body);
  Future<Object?> put(String path, {Object? body}) =>
      request('PUT', path, body: body);

  Future<Object?> request(
    String method,
    String path, {
    Map<String, Object>? query,
    Object? body,
  }) => _send(
    method,
    path,
    query: query,
    build: (uri, token) {
      final request = http.Request(method, uri);
      request.headers.addAll({
        'Accept': 'application/json',
        'Content-Type': 'application/json',
        'Authorization': 'Bearer $token',
      });
      if (body != null) request.body = jsonEncode(body);
      return request;
    },
  );

  Future<Uint8List> getBytes(
    String path, {
    required String contentType,
    Map<String, Object>? query,
  }) async => (await _send(
    'GET',
    path,
    query: query,
    acceptBytes: contentType,
    build: (uri, token) => http.Request('GET', uri)
      ..headers.addAll({
        'Accept': contentType,
        'Authorization': 'Bearer $token',
      }),
  )) as Uint8List;

  /// Multipart POST; the JSON response contract and failures match [request].
  Future<Object?> postMultipart(
    String path, {
    Map<String, String> fields = const {},
    required List<MultipartBytes> files,
    Duration? timeout,
  }) => _send(
    'POST',
    path,
    timeoutOverride: timeout,
    build: (uri, token) {
      final request = http.MultipartRequest('POST', uri)
        ..headers.addAll({
          'Accept': 'application/json',
          'Authorization': 'Bearer $token',
        })
        ..fields.addAll(fields);
      for (final file in files) {
        request.files.add(
          http.MultipartFile.fromBytes(
            file.field,
            file.bytes,
            filename: file.filename,
          ),
        );
      }
      return request;
    },
  );

  Future<Object?> _send(
    String method,
    String path, {
    Map<String, Object>? query,
    Duration? timeoutOverride,
    String? acceptBytes,
    required http.BaseRequest Function(Uri uri, String token) build,
  }) async {
    try {
      return await _sendOnce(
        method,
        path,
        query: query,
        timeoutOverride: timeoutOverride,
        acceptBytes: acceptBytes,
        build: build,
      );
    } finally {
      if (method != 'GET') onWrite?.call();
    }
  }

  Future<Object?> _sendOnce(
    String method,
    String path, {
    Map<String, Object>? query,
    Duration? timeoutOverride,
    String? acceptBytes,
    required http.BaseRequest Function(Uri uri, String token) build,
    bool retriedAfterRefresh = false,
  }) async {
    final limit = timeoutOverride ?? timeout;
    if (!path.startsWith('/') || path.startsWith('//')) {
      throw ArgumentError.value(path, 'path', 'Expected a relative API path');
    }
    if (session.status != SessionStatus.authenticated) {
      throw const UnauthorizedFailure();
    }
    final token = await session.freshAccessToken();
    final principal = session.principalId;
    if (session.status != SessionStatus.authenticated || token == null) {
      throw const UnauthorizedFailure();
    }
    final uri = _baseUrl.replace(
      path: '${_baseUrl.path.replaceFirst(RegExp(r'/$'), '')}$path',
      queryParameters: query,
    );
    try {
      if (kDebugMode) debugPrint('API $method ${uri.path}');
      final streamed = await _http.send(build(uri, token)).timeout(limit);
      final response = await http.Response.fromStream(streamed).timeout(limit);
      if (session.principalId != principal ||
          session.status != SessionStatus.authenticated) {
        throw const UnauthorizedFailure();
      }
      if (kDebugMode) debugPrint('API $method $path -> ${response.statusCode}');
      onRequest?.call(method, path, response.statusCode); // No JWTs or bodies.
      if (acceptBytes != null &&
          response.statusCode >= 200 &&
          response.statusCode < 300) {
        final type = response.headers['content-type']?.split(';').first.trim();
        if (type != acceptBytes || response.bodyBytes.isEmpty) {
          throw const UnknownFailure(detail: 'Unexpected binary API response');
        }
        return response.bodyBytes;
      }
      Object? decoded;
      if (response.body.isNotEmpty) {
        try {
          decoded = jsonDecode(response.body);
        } on FormatException {
          decoded = response.body;
        }
      }
      if (response.statusCode == 401) {
        // An expired token is renewed once and the request retried; only a
        // second rejection or a failed renewal signs the learner out.
        if (!retriedAfterRefresh && await session.refreshAfterRejection()) {
          return await _sendOnce(
            method,
            path,
            query: query,
            timeoutOverride: timeoutOverride,
            acceptBytes: acceptBytes,
            build: build,
            retriedAfterRefresh: true,
          );
        }
        await session.invalidate();
        throw UnauthorizedFailure(detail: decoded);
      }
      if (response.statusCode == 400 || response.statusCode == 422) {
        throw ValidationFailure(
          statusCode: response.statusCode,
          detail: decoded,
        );
      }
      if (response.statusCode == 409) {
        // The same submission id with a different answer: the first one stands.
        if (path.startsWith('/learner/me/session-activities/') &&
            path.endsWith('/answer') &&
            decoded is Map &&
            decoded['detail'] == 'submission_conflict') {
          throw const SubmissionConflictFailure();
        }
        throw ServerFailure(statusCode: 409, detail: decoded);
      }
      if (response.statusCode >= 500) {
        throw ServerFailure(statusCode: response.statusCode, detail: decoded);
      }
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw UnknownFailure(detail: decoded);
      }
      if (response.body.isNotEmpty &&
          decoded is String &&
          !response.body.trimLeft().startsWith('"')) {
        throw UnknownFailure(detail: 'Non-JSON learner API response');
      }
      return decoded;
    } on AppFailure {
      rethrow;
    } on SocketException catch (error) {
      if (kDebugMode) debugPrint('API $method $path socket error: $error');
      throw const NetworkFailure();
    } on TimeoutException catch (error) {
      if (kDebugMode) debugPrint('API $method $path timeout: $error');
      throw const NetworkFailure();
    } on http.ClientException catch (error) {
      if (kDebugMode) debugPrint('API $method $path client error: $error');
      throw const NetworkFailure();
    }
  }

  void close() => _http.close();
}
