import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../design_system/components/app_icon.dart';
import '../../../../design_system/components/app_banner.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_chip.dart';
import '../../../../design_system/components/app_loading.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_radius.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../application/onboarding_bloc.dart';

/// Production visual direction for Onboarding.
class OnboardingScreen extends StatelessWidget {
  const OnboardingScreen({super.key});

  @override
  Widget build(BuildContext context) =>
      BlocBuilder<OnboardingBloc, OnboardingState>(
        builder: (context, state) {
          if (state.stage == OnboardingStage.inactive ||
              state.stage == OnboardingStage.loadingProfile) {
            return const _OnboardingLoading();
          }
          if (state.languages.isEmpty) {
            return _OnboardingLoadError(failureMessage: state.failure?.message);
          }
          return _OnboardingEditor(state: state);
        },
      );
}

class _OnboardingLoading extends StatelessWidget {
  const _OnboardingLoading();

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      body: const SafeArea(
        child: Center(
          child: AppLoading(message: 'Loading your language profile'),
        ),
      ),
    );
  }
}

class _OnboardingLoadError extends StatelessWidget {
  const _OnboardingLoadError({this.failureMessage});

  final String? failureMessage;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440),
            child: Padding(
              padding: AppSpacing.screenPadding,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AppBanner(
                    title: 'Unable to load your languages',
                    message:
                        failureMessage ?? 'Something went wrong. Please retry.',
                    severity: AppBannerSeverity.error,
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  AppPrimaryButton(
                    label: 'Retry',
                    onPressed: () => context.read<OnboardingBloc>().add(
                      const OnboardingRetryRequested(),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _OnboardingEditor extends StatelessWidget {
  const _OnboardingEditor({required this.state});

  final OnboardingState state;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final bloc = context.read<OnboardingBloc>();
    final isSaving = state.stage == OnboardingStage.saving;

    return Scaffold(
      backgroundColor: theme.bg,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: AppSpacing.screenPadding,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 560),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const SizedBox(height: AppSpacing.xl),
                  Text(
                    'What language are you learning?',
                    style: AppTypography.displayMedium.copyWith(
                      color: theme.textPrimary,
                    ),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: AppSpacing.xs),
                  Text(
                    'Choose the primary target language for your learning journey.',
                    style: AppTypography.bodyMedium.copyWith(
                      color: theme.textSecondary,
                    ),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: AppSpacing.xxl),
                  if (state.failure != null) ...[
                    AppBanner(
                      title: 'Unable to save your language profile',
                      message: state.failure!.message,
                      severity: AppBannerSeverity.error,
                    ),
                    const SizedBox(height: AppSpacing.lg),
                  ],
                  GridView.builder(
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    gridDelegate:
                        const SliverGridDelegateWithFixedCrossAxisCount(
                          crossAxisCount: 2,
                          crossAxisSpacing: AppSpacing.md,
                          mainAxisSpacing: AppSpacing.md,
                          childAspectRatio: 2.3,
                        ),
                    itemCount: state.languages.length,
                    itemBuilder: (context, index) {
                      final language = state.languages[index];
                      final isSelected =
                          language.code == state.learningLanguageCode;
                      return AppCard(
                        padding: const EdgeInsets.symmetric(
                          horizontal: AppSpacing.md,
                          vertical: AppSpacing.sm,
                        ),
                        backgroundColor: isSelected
                            ? theme.primaryContainer
                            : theme.surface,
                        borderColor: isSelected ? theme.primary : theme.border,
                        onTap: isSaving
                            ? null
                            : () => bloc.add(
                                LearningLanguageSelected(language.code),
                              ),
                        child: Row(
                          children: [
                            Text(
                              _languageIcon(language.code),
                              style: const TextStyle(fontSize: 24),
                            ),
                            const SizedBox(width: AppSpacing.sm),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  Text(
                                    language.name,
                                    style: AppTypography.titleSmall.copyWith(
                                      color: isSelected
                                          ? theme.primary
                                          : theme.textPrimary,
                                      fontWeight: isSelected
                                          ? FontWeight.w600
                                          : FontWeight.w500,
                                    ),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  Text(
                                    language.nativeName,
                                    style: AppTypography.caption.copyWith(
                                      color: theme.textSecondary,
                                    ),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ],
                              ),
                            ),
                            if (isSelected)
                              AppIcon(
                                Icons.check_circle_rounded,
                                color: theme.primary,
                                size: 20,
                              ),
                          ],
                        ),
                      );
                    },
                  ),
                  const SizedBox(height: AppSpacing.xxxl),
                  Container(
                    padding: AppSpacing.insetBase,
                    decoration: BoxDecoration(
                      color: theme.surfaceSubtle,
                      borderRadius: AppRadius.borderLg,
                      border: Border.all(
                        color: theme.border.withAlpha(120),
                        width: 1,
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Explanation Language',
                          style: AppTypography.titleSmall.copyWith(
                            color: theme.textPrimary,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.xs),
                        Text(
                          'Choose the language DeepLingo should use for explanations and semantic responses.',
                          style: AppTypography.caption.copyWith(
                            color: theme.textSecondary,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.md),
                        Wrap(
                          spacing: AppSpacing.sm,
                          runSpacing: AppSpacing.sm,
                          children: [
                            for (final language in state.languages)
                              AppChip(
                                label:
                                    '${_languageIcon(language.code)} ${language.name}',
                                isSelected:
                                    state.supportLanguageCode == language.code,
                                onTap: isSaving
                                    ? null
                                    : () => bloc.add(
                                        SupportLanguageSelected(language.code),
                                      ),
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xxxl),
                  AppPrimaryButton(
                    label: 'Continue',
                    isLoading: isSaving,
                    onPressed: state.canSave && !isSaving
                        ? () => bloc.add(const OnboardingSaveRequested())
                        : null,
                  ),
                  const SizedBox(height: AppSpacing.xl),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

String _languageIcon(String code) => switch (code) {
  'ja' => '🇯🇵',
  'en' => '🌐',
  'vi' => '🇻🇳',
  'zh' => '中文',
  'ko' => '한',
  'th' => 'ไทย',
  'ar' => 'ع',
  'hi' => 'हि',
  'ru' => 'Я',
  _ => '🌐',
};
