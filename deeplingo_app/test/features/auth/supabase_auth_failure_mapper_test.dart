import 'package:deeplingo_app/core/auth/supabase_auth_failure_mapper.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

void main() {
  test('maps Supabase invalid credentials without leaking SDK text', () {
    final failure = mapSupabaseAuthFailure(
      const AuthApiException(
        'raw invalid login credentials detail',
        statusCode: '400',
        code: 'invalid_credentials',
      ),
    );
    expect(failure, isA<UnauthorizedFailure>());
    expect(failure.message, isNot(contains('raw')));
  });

  test('maps retryable fetch failures to network failure', () {
    expect(
      mapSupabaseAuthFailure(AuthRetryableFetchException()),
      isA<NetworkFailure>(),
    );
  });

  test('maps known sign-up and server failures to product failures', () {
    final duplicate = mapSupabaseAuthFailure(
      const AuthApiException(
        'User already registered',
        statusCode: '422',
        code: 'user_already_exists',
      ),
    );
    expect(duplicate, isA<ValidationFailure>());
    expect(duplicate.detail, 'An account with this email already exists.');

    expect(
      mapSupabaseAuthFailure(
        const AuthApiException('private server text', statusCode: '503'),
      ),
      isA<ServerFailure>(),
    );
  });
}
