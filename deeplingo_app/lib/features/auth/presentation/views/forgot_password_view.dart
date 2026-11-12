import 'package:flutter/material.dart';

import '../../../../core/l10n/review_strings.dart';

import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_text_field.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_radius.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../application/auth_ui_state.dart';
import '../../application/auth_bloc.dart';
import '../widgets/auth_error_banner.dart';

/// Forgot Password view with form and success confirmation states.
class ForgotPasswordView extends StatefulWidget {
  const ForgotPasswordView({
    required this.bloc,
    required this.state,
    required this.onNavigateToSignIn,
    super.key,
  });

  final AuthBloc bloc;
  final AuthUiState state;
  final VoidCallback onNavigateToSignIn;

  @override
  State<ForgotPasswordView> createState() => _ForgotPasswordViewState();
}

class _ForgotPasswordViewState extends State<ForgotPasswordView> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();

  @override
  void dispose() {
    _emailController.dispose();
    super.dispose();
  }

  void _submit() {
    if (widget.state.stage == AuthUiStage.submitting) return;
    if (_formKey.currentState?.validate() ?? false) {
      widget.bloc.add(AuthPasswordRecoveryRequested(_emailController.text));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final isSubmitting = widget.state.stage == AuthUiStage.submitting;
    final isSuccess =
        widget.state.stage == AuthUiStage.success &&
        widget.state.successType == AuthSuccessType.passwordRecoverySent;

    if (isSuccess) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            padding: AppSpacing.insetBase,
            decoration: BoxDecoration(
              color: theme.successContainer,
              borderRadius: AppRadius.borderLg,
              border: Border.all(color: theme.success.withAlpha(100)),
            ),
            child: Column(
              children: [
                Icon(
                  Icons.mark_email_read_rounded,
                  size: 48,
                  color: theme.success,
                ),
                const SizedBox(height: AppSpacing.md),
                Text(
                  s.t('Check your inbox'),
                  style: AppTypography.titleMedium.copyWith(
                    color: theme.textPrimary,
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: AppSpacing.xs),
                Text(
                  s.t('We sent password recovery instructions to:\n{email}', {
                    'email': _emailController.text,
                  }),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                  textAlign: TextAlign.center,
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpacing.xl),
          AppPrimaryButton(
            label: s.t('Back to Sign In'),
            onPressed: () {
              widget.bloc.add(const AuthResetRequested());
              widget.onNavigateToSignIn();
            },
          ),
          const SizedBox(height: AppSpacing.md),
          AppTextButton(
            label: s.t('Resend recovery link'),
            onPressed: () => widget.bloc.add(
              AuthPasswordRecoveryRequested(_emailController.text),
            ),
          ),
        ],
      );
    }

    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            s.t('Reset Password'),
            style: AppTypography.titleLarge.copyWith(color: theme.textPrimary),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            s.t(
              'Enter your registered email address and we will send you a link to reset your password.',
            ),
            style: AppTypography.bodyMedium.copyWith(
              color: theme.textSecondary,
            ),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: AppSpacing.lg),
          if (widget.state.failure != null) ...[
            AuthErrorBanner(
              failure: widget.state.failure!,
              onDismiss: () => widget.bloc.add(const AuthResetRequested()),
            ),
            const SizedBox(height: AppSpacing.base),
          ],
          AppTextField(
            controller: _emailController,
            label: s.t('Email Address'),
            hintText: 'name@example.com',
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.done,
            autofillHints: const [AutofillHints.email],
            enabled: !isSubmitting,
            prefixIcon: Icon(
              Icons.mail_outline_rounded,
              size: 20,
              color: theme.textSecondary,
            ),
            validator: (value) {
              final trimmed = value?.trim() ?? '';
              if (trimmed.isEmpty) return s.t('Please enter your email');
              if (!trimmed.contains('@') || !trimmed.contains('.')) {
                return s.t('Please enter a valid email address');
              }
              return null;
            },
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.lg),
          AppPrimaryButton(
            label: s.t('Send Recovery Link'),
            isLoading: isSubmitting,
            onPressed: _submit,
          ),
          const SizedBox(height: AppSpacing.base),
          AppSecondaryButton(
            label: s.t('Back to Sign In'),
            onPressed: isSubmitting ? null : widget.onNavigateToSignIn,
          ),
        ],
      ),
    );
  }
}
