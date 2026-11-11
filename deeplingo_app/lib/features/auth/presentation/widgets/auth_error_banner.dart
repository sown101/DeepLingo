import 'package:flutter/material.dart';

import '../../../../core/errors/app_failure.dart';
import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/components/app_banner.dart';

/// Renders a typed AppFailure as an accessible error banner.
class AuthErrorBanner extends StatelessWidget {
  const AuthErrorBanner({required this.failure, this.onDismiss, super.key});

  final AppFailure failure;
  final VoidCallback? onDismiss;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final (title, message) = _resolveMessage(failure);

    return AppBanner(
      title: s.t(title),
      message: s.t(message),
      severity: AppBannerSeverity.error,
      onDismiss: onDismiss,
    );
  }

  (String title, String message) _resolveMessage(AppFailure failure) {
    return switch (failure) {
      NetworkFailure() => (
        'Connection Error',
        'Unable to connect to DeepLingo. Please check your network.',
      ),
      UnauthorizedFailure() => (
        'Sign-in Failed',
        'Invalid email or password. Please try again.',
      ),
      ValidationFailure() => (
        'Validation Error',
        failure.detail is String ? failure.detail as String : failure.message,
      ),
      ServerFailure() => (
        'Service Error',
        'DeepLingo servers are temporarily unavailable. Please retry shortly.',
      ),
      _ => (
        'Authentication Error',
        'An unexpected error occurred. Please try again.',
      ),
    };
  }
}
