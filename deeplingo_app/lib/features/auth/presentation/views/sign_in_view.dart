import 'package:flutter/material.dart';

import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_password_field.dart';
import '../../../../design_system/components/app_text_field.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../application/auth_ui_state.dart';
import '../../application/auth_bloc.dart';
import '../widgets/auth_error_banner.dart';

/// Sign In form view.
class SignInView extends StatefulWidget {
  const SignInView({
    required this.bloc,
    required this.state,
    required this.onNavigateToSignUp,
    required this.onNavigateToForgotPassword,
    super.key,
  });

  final AuthBloc bloc;
  final AuthUiState state;
  final VoidCallback onNavigateToSignUp;
  final VoidCallback onNavigateToForgotPassword;

  @override
  State<SignInView> createState() => _SignInViewState();
}

class _SignInViewState extends State<SignInView> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _passwordFocusNode = FocusNode();

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _passwordFocusNode.dispose();
    super.dispose();
  }

  void _submit() {
    if (widget.state.stage == AuthUiStage.submitting) return;
    if (_formKey.currentState?.validate() ?? false) {
      widget.bloc.add(
        AuthSignInRequested(
          email: _emailController.text,
          password: _passwordController.text,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final isSubmitting = widget.state.stage == AuthUiStage.submitting;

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
            label: 'Email',
            hintText: 'name@example.com',
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            autofillHints: const [AutofillHints.email],
            enabled: !isSubmitting,
            prefixIcon: Icon(
              Icons.mail_outline_rounded,
              size: 20,
              color: theme.textSecondary,
            ),
            validator: (value) {
              final trimmed = value?.trim() ?? '';
              if (trimmed.isEmpty) return 'Please enter your email';
              if (!trimmed.contains('@') || !trimmed.contains('.')) {
                return 'Please enter a valid email address';
              }
              return null;
            },
            onSubmitted: (_) => _passwordFocusNode.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.base),
          AppPasswordField(
            controller: _passwordController,
            focusNode: _passwordFocusNode,
            label: 'Password',
            hintText: 'Enter your password',
            textInputAction: TextInputAction.done,
            enabled: !isSubmitting,
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'Please enter your password';
              }
              return null;
            },
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.xs),
          Align(
            alignment: Alignment.centerRight,
            child: AppTextButton(
              label: 'Forgot password?',
              onPressed: isSubmitting
                  ? null
                  : widget.onNavigateToForgotPassword,
            ),
          ),
          const SizedBox(height: AppSpacing.lg),
          AppPrimaryButton(
            label: 'Sign In',
            isLoading: isSubmitting,
            onPressed: _submit,
          ),
          const SizedBox(height: AppSpacing.xl),
          Wrap(
            alignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                "Don't have an account?",
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              AppTextButton(
                label: 'Create one',
                onPressed: isSubmitting ? null : widget.onNavigateToSignUp,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
