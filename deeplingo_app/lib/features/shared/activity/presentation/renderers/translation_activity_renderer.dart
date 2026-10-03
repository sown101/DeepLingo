import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/components/app_text_field.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../domain/activity_execution.dart';

/// Target-focused free-text translation inside the shared review experience.
class TranslationActivityRenderer implements ActivityRenderer {
  const TranslationActivityRenderer({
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
    if (activity is! TranslationActivity) return const SizedBox.shrink();
    return TranslationActivityWidget(
      activity: activity,
      controller: controller,
      focusNode: focusNode,
      isSubmitted: isSubmitted,
      onChanged: onChanged,
    );
  }
}

class TranslationActivityWidget extends StatelessWidget {
  const TranslationActivityWidget({
    required this.activity,
    this.controller,
    this.focusNode,
    this.isSubmitted = false,
    this.onChanged,
    super.key,
  });

  final TranslationActivity activity;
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
          child: _HighlightedSource(activity: activity),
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
              Icon(Icons.translate_rounded, color: theme.primary, size: 20),
              const SizedBox(width: AppSpacing.sm),
              Text(
                'Answer in ${_languageName(activity.responseLanguage)}',
                style: AppTypography.labelMedium.copyWith(
                  color: theme.onPrimaryContainer,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        AppTextField(
          controller: controller,
          focusNode: focusNode,
          label: 'Your translation',
          hintText: 'Type the meaning of the highlighted expression...',
          helperText:
              'Write a natural meaning in context. Up to 1,000 characters.',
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

class _HighlightedSource extends StatelessWidget {
  const _HighlightedSource({required this.activity});

  final TranslationActivity activity;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final start = activity.sourceText.indexOf(activity.targetText);
    final sourceStyle = AppTypography.targetLanguage.copyWith(
      color: theme.textPrimary,
      height: 1.6,
    );
    if (start == -1) {
      return Semantics(
        label: activity.sourceText,
        child: Text(
          activity.sourceText,
          style: sourceStyle,
          textAlign: TextAlign.center,
        ),
      );
    }
    final end = start + activity.targetText.length;
    final targetStyle = sourceStyle.copyWith(
      color: theme.primary,
      fontWeight: FontWeight.w700,
      backgroundColor: theme.primaryContainer,
    );
    return Semantics(
      label: activity.sourceText,
      child: RichText(
        textAlign: TextAlign.center,
        text: TextSpan(
          style: sourceStyle,
          children: [
            TextSpan(text: activity.sourceText.substring(0, start)),
            TextSpan(
              text: activity.sourceText.substring(start, end),
              style: targetStyle,
            ),
            TextSpan(text: activity.sourceText.substring(end)),
          ],
        ),
      ),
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
