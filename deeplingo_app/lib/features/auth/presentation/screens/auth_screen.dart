import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_motion.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../application/auth_bloc.dart';
import '../../application/auth_ui_state.dart';
import '../views/forgot_password_view.dart';
import '../views/sign_in_view.dart';
import '../views/sign_up_view.dart';
import '../widgets/auth_header.dart';

enum AuthViewMode { signIn, signUp, forgotPassword }

/// Production Auth Screen for DeepLingo Frontend V2.
class AuthScreen extends StatefulWidget {
  const AuthScreen({this.initialMode = AuthViewMode.signIn, super.key});

  final AuthViewMode initialMode;

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  late AuthViewMode _mode;

  @override
  void initState() {
    super.initState();
    _mode = widget.initialMode;
  }

  void _setMode(AuthViewMode mode) {
    context.read<AuthBloc>().add(const AuthResetRequested());
    setState(() => _mode = mode);
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Scaffold(
      backgroundColor: theme.bg,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: AppSpacing.screenPadding,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: BlocBuilder<AuthBloc, AuthUiState>(
                builder: (context, state) {
                  return Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const AuthHeader(),
                      const SizedBox(height: AppSpacing.xxl),
                      AppCard(
                        padding: const EdgeInsets.all(AppSpacing.xl),
                        child: AnimatedSwitcher(
                          duration: AppMotion.normal,
                          switchInCurve: AppMotion.standard,
                          switchOutCurve: AppMotion.standard,
                          child: switch (_mode) {
                            AuthViewMode.signIn => SignInView(
                              key: const ValueKey('sign_in'),
                              bloc: context.read<AuthBloc>(),
                              state: state,
                              onNavigateToSignUp: () =>
                                  _setMode(AuthViewMode.signUp),
                              onNavigateToForgotPassword: () =>
                                  _setMode(AuthViewMode.forgotPassword),
                            ),
                            AuthViewMode.signUp => SignUpView(
                              key: const ValueKey('sign_up'),
                              bloc: context.read<AuthBloc>(),
                              state: state,
                              onNavigateToSignIn: () =>
                                  _setMode(AuthViewMode.signIn),
                            ),
                            AuthViewMode.forgotPassword => ForgotPasswordView(
                              key: const ValueKey('forgot_password'),
                              bloc: context.read<AuthBloc>(),
                              state: state,
                              onNavigateToSignIn: () =>
                                  _setMode(AuthViewMode.signIn),
                            ),
                          },
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
        ),
      ),
    );
  }
}
