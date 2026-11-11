import 'package:flutter/material.dart';

import '../../../../core/l10n/review_strings.dart';

import '../../../../design_system/components/app_banner.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_password_field.dart';
import '../../../../design_system/components/app_text_field.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../application/auth_ui_state.dart';
import '../../application/auth_bloc.dart';
import '../widgets/auth_error_banner.dart';

/// Sign Up form view.
///
/// Collects only application-supported fields (email & password).
/// Learning goals and preferences belong in onboarding, not account creation.
class SignUpView extends StatefulWidget {
  const SignUpView({
    required this.bloc,
    required this.state,
    required this.onNavigateToSignIn,
    super.key,
  });

  final AuthBloc bloc;
  final AuthUiState state;
  final VoidCallback onNavigateToSignIn;

  @override
  State<SignUpView> createState() => _SignUpViewState();
}

class _SignUpViewState extends State<SignUpView> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _confirmPasswordController = TextEditingController();
  final _passwordFocusNode = FocusNode();
  final _confirmPasswordFocusNode = FocusNode();

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _confirmPasswordController.dispose();
    _passwordFocusNode.dispose();
    _confirmPasswordFocusNode.dispose();
    super.dispose();
  }

  void _submit() {
    if (widget.state.stage == AuthUiStage.submitting) return;
    if (_formKey.currentState?.validate() ?? false) {
      widget.bloc.add(
        AuthSignUpRequested(
          email: _emailController.text,
          password: _passwordController.text,
          confirmPassword: _confirmPasswordController.text,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final isSubmitting = widget.state.stage == AuthUiStage.submitting;
    final requiresConfirmation =
        widget.state.stage == AuthUiStage.success &&
        widget.state.successType == AuthSuccessType.emailConfirmationRequired;

    if (requiresConfirmation) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          AppBanner(
            title: s.t('Check your inbox'),
            message: s.t(
              'Confirm the email sent to {email} before signing in.',
              {'email': widget.state.email ?? _emailController.text},
            ),
            severity: AppBannerSeverity.success,
          ),
          const SizedBox(height: AppSpacing.xl),
          AppPrimaryButton(
            label: s.t('Back to Sign In'),
            onPressed: () {
              widget.bloc.add(const AuthResetRequested());
              widget.onNavigateToSignIn();
            },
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
          if (widget.state.failure != null) ...[
            AuthErrorBanner(
              failure: widget.state.failure!,
              onDismiss: () => widget.bloc.add(const AuthResetRequested()),
            ),
            const SizedBox(height: AppSpacing.base),
          ],
          AppTextField(
            controller: _emailController,
            label: s.t('Email'),
            hintText: 'name@example.com',
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            autofillHints: const [AutofillHints.newUsername],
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
            onSubmitted: (_) => _passwordFocusNode.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.base),
          AppPasswordField(
            controller: _passwordController,
            focusNode: _passwordFocusNode,
            label: s.t('Password'),
            hintText: s.t('Create a password (min 6 characters)'),
            textInputAction: TextInputAction.next,
            autofillHints: const [AutofillHints.newPassword],
            enabled: !isSubmitting,
            validator: (value) {
              if (value == null || value.isEmpty) {
                return s.t('Please enter a password');
              }
              if (value.length < 6) {
                return s.t('Password must be at least 6 characters');
              }
              return null;
            },
            onSubmitted: (_) => _confirmPasswordFocusNode.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.base),
          AppPasswordField(
            controller: _confirmPasswordController,
            focusNode: _confirmPasswordFocusNode,
            label: s.t('Confirm Password'),
            hintText: s.t('Re-enter your password'),
            textInputAction: TextInputAction.done,
            autofillHints: const [AutofillHints.newPassword],
            enabled: !isSubmitting,
            validator: (value) {
              if (value == null || value.isEmpty) {
                return s.t('Please confirm your password');
              }
              if (value != _passwordController.text) {
                return s.t('Passwords do not match');
              }
              return null;
            },
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.lg),
          Text(
            s.t(
              'By creating an account, you agree to DeepLingo\'s terms of service and privacy policy.',
            ),
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: AppSpacing.lg),
          AppPrimaryButton(
            label: s.t('Create Account'),
            isLoading: isSubmitting,
            onPressed: _submit,
          ),
          const SizedBox(height: AppSpacing.xl),
          Wrap(
            alignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                s.t('Already have an account?'),
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              AppTextButton(
                label: s.t('Sign in'),
                onPressed: isSubmitting ? null : widget.onNavigateToSignIn,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
