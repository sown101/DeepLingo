import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../core/auth/session_manager.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../design_system/components/app_icon.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_radius.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';

/// Production Splash and Session Restoration Screen for DeepLingo Frontend V2.
class SplashScreen extends StatefulWidget {
  const SplashScreen({this.sessionManager, super.key});

  final SessionManager? sessionManager;

  @override
  State<SplashScreen> createState() => _SplashScreenState();
}

class _SplashScreenState extends State<SplashScreen> {
  AppFailure? _error;
  bool _isRetrying = false;

  Future<void> _restoreSession() async {
    setState(() {
      _error = null;
      _isRetrying = true;
    });

    try {
      final session = widget.sessionManager ?? context.read<SessionManager>();
      await session.restore();
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = const NetworkFailure();
          _isRetrying = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Scaffold(
      backgroundColor: theme.bg,
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: AppSpacing.screenPadding,
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                // Branded Logo Mark
                Container(
                  width: 72,
                  height: 72,
                  decoration: BoxDecoration(
                    color: theme.primary,
                    borderRadius: AppRadius.borderXl,
                    boxShadow: [
                      BoxShadow(
                        color: theme.primary.withAlpha(80),
                        blurRadius: 24,
                        offset: const Offset(0, 8),
                      ),
                    ],
                  ),
                  child: Center(
                    child: AppIcon(
                      Icons.auto_stories_rounded,
                      color: theme.onPrimary,
                      size: 36,
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.xl),

                // Product Title
                Text(
                  'DeepLingo',
                  style: AppTypography.displayLarge.copyWith(
                    color: theme.textPrimary,
                    letterSpacing: -0.5,
                  ),
                ),
                const SizedBox(height: AppSpacing.xs),
                Text(
                  'Language mastery through authentic content',
                  style: AppTypography.bodyMedium.copyWith(
                    color: theme.textSecondary,
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: AppSpacing.huge),

                // Restoration Status or Error
                if (_error != null) ...[
                  Container(
                    padding: AppSpacing.insetBase,
                    decoration: BoxDecoration(
                      color: theme.errorContainer,
                      borderRadius: AppRadius.borderMd,
                    ),
                    child: Column(
                      children: [
                        Text(
                          'Unable to restore session',
                          style: AppTypography.titleSmall.copyWith(
                            color: theme.error,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.xs),
                        Text(
                          _error!.message,
                          style: AppTypography.bodySmall.copyWith(
                            color: theme.textSecondary,
                          ),
                          textAlign: TextAlign.center,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  AppPrimaryButton(
                    label: 'Retry',
                    isLoading: _isRetrying,
                    onPressed: _restoreSession,
                    fullWidth: false,
                    icon: Icons.refresh_rounded,
                  ),
                ] else ...[
                  SizedBox(
                    width: 24,
                    height: 24,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.4,
                      valueColor: AlwaysStoppedAnimation<Color>(theme.primary),
                    ),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  Text(
                    'Restoring session',
                    style: AppTypography.bodySmall.copyWith(
                      color: theme.textSecondary,
                      letterSpacing: 0.2,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
