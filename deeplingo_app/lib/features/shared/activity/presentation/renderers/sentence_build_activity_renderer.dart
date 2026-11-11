import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_icon.dart';
import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/components/app_text_field.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../domain/activity_execution.dart';

/// Independent concept production inside the shared adaptive review flow.
class SentenceBuildActivityRenderer implements ActivityRenderer {
  const SentenceBuildActivityRenderer({
    this.controller,
    this.focusNode,
    this.isSubmitted = false,
    this.onChanged,
  });

  final TextEditingController? controller;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    if (activity is! SentenceBuildActivity) return const SizedBox.shrink();
    return SentenceBuildActivityWidget(
      activity: activity,
      controller: controller,
      focusNode: focusNode,
      isSubmitted: isSubmitted,
      onChanged: onChanged,
    );
  }
}

class SentenceBuildActivityWidget extends StatelessWidget {
  const SentenceBuildActivityWidget({
    required this.activity,
    this.controller,
    this.focusNode,
    this.isSubmitted = false,
    this.onChanged,
    super.key,
  });

  final SentenceBuildActivity activity;
  final TextEditingController? controller;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          activity.instruction,
          style: AppTypography.labelMedium.copyWith(
            color: theme.primary,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: AppSpacing.sm),
        AppCard(
          padding: const EdgeInsets.all(AppSpacing.xl),
          backgroundColor: theme.surfaceSubtle,
          child: Column(
            children: [
              Text(
                activity.targetExpression,
                textAlign: TextAlign.center,
                style: AppTypography.targetLanguage.copyWith(
                  color: theme.primary,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: AppSpacing.md),
              Text(
                activity.meaningHint,
                textAlign: TextAlign.center,
                style: AppTypography.bodyMedium.copyWith(
                  color: theme.textSecondary,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        Container(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.md,
            vertical: AppSpacing.sm,
          ),
          decoration: BoxDecoration(
            color: theme.primaryContainer,
            borderRadius: AppRadius.borderMd,
          ),
          child: Row(
            children: [
              AppIcon(Icons.edit_note_rounded, color: theme.primary, size: 20),
              const SizedBox(width: AppSpacing.sm),
              Expanded(
                child: Text(
                  'Write your sentence in ${_languageName(activity.responseLanguage)}',
                  style: AppTypography.labelMedium.copyWith(
                    color: theme.onPrimaryContainer,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        AppTextField(
          controller: controller,
          focusNode: focusNode,
          label: 'Your sentence',
          hintText: 'Write an original sentence using the expression...',
          helperText: 'Focus on the intended meaning. Up to 1,000 characters.',
          enabled: !isSubmitted,
          autofocus: true,
          keyboardType: TextInputType.multiline,
          textInputAction: TextInputAction.newline,
          minLines: 3,
          maxLines: 6,
          onChanged: onChanged,
        ),
      ],
    );
  }
}

String _languageName(String code) => switch (code.toLowerCase()) {
  'en' => 'English',
  'vi' => 'Vietnamese',
  'ja' => 'Japanese',
  'ko' => 'Korean',
  'zh' => 'Chinese',
  _ => code.toUpperCase(),
};
