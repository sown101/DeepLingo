import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:supabase_flutter/supabase_flutter.dart';

import '../errors/app_failure.dart';

AppFailure mapSupabaseAuthFailure(Object error) {
  if (error is AppFailure) return error;
  if (error is SocketException || error is http.ClientException) {
    return const NetworkFailure();
  }
  if (error is AuthRetryableFetchException) {
    return const NetworkFailure();
  }
  if (error is AuthUnknownException &&
      (error.originalError is SocketException ||
          error.originalError is http.ClientException)) {
    return const NetworkFailure();
  }
  if (error is AuthException) {
    final code = error.code?.toLowerCase();
    final status = int.tryParse(error.statusCode ?? '');
    if (const {
      'invalid_credentials',
      'email_not_confirmed',
      'user_not_found',
    }.contains(code)) {
      return const UnauthorizedFailure();
    }
    if (const {
      'email_exists',
      'user_already_exists',
      'signup_disabled',
      'weak_password',
      'validation_failed',
    }.contains(code)) {
      return ValidationFailure(
        statusCode: status,
        detail: _safeValidationMessage(code),
      );
    }
    if (status == 401 || status == 403) {
      return const UnauthorizedFailure();
    }
    if (status != null && status >= 500) {
      return ServerFailure(statusCode: status);
    }
  }
  return const UnknownFailure();
}

String _safeValidationMessage(String? code) => switch (code) {
  'email_exists' ||
  'user_already_exists' => 'An account with this email already exists.',
  'signup_disabled' => 'Account creation is currently unavailable.',
  'weak_password' => 'Please choose a stronger password.',
  _ => 'Please check your account details and try again.',
};
