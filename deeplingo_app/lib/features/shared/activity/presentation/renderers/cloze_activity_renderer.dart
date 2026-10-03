import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/components/app_text_field.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../domain/activity_execution.dart';

/// Renderer for Fill-in-the-Blank (CLOZE) activities.
class ClozeActivityRenderer implements ActivityRenderer {
  const ClozeActivityRenderer({
    this.controller,
    this.focusNode,
    this.isSubmitted = false,
    this.onSubmitted,
    this.onChanged,
  });

  final TextEditingController? controller;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    if (activity is! ClozeActivity) return const SizedBox.shrink();
    return ClozeActivityWidget(
      activity: activity,
      controller: controller,
      focusNode: focusNode,
      isSubmitted: isSubmitted,
      onSubmitted: onSubmitted,
      onChanged: onChanged,
    );
  }
}

class ClozeActivityWidget extends StatelessWidget {
  const ClozeActivityWidget({
    required this.activity,
    this.controller,
    this.focusNode,
    this.isSubmitted = false,
    this.onSubmitted,
    this.onChanged,
    super.key,
  });

  final ClozeActivity activity;
  final TextEditingController? controller;
  final FocusNode? focusNode;
  final bool isSubmitted;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Instruction Header
        Text(
          'Fill in the missing word',
          style: AppTypography.labelMedium.copyWith(
            color: theme.primary,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: AppSpacing.sm),

        // Hero Sentence Card
        AppCard(
          padding: const EdgeInsets.all(AppSpacing.xl),
          backgroundColor: theme.surfaceSubtle,
          child: Center(
            child: _buildClozeSentence(context, activity.clozeText),
          ),
        ),
        const SizedBox(height: AppSpacing.xl),

        // Input Field
        AppTextField(
          controller: controller,
          focusNode: focusNode,
          label: 'Your answer',
          hintText: 'Type the missing word here...',
          enabled: !isSubmitted,
          autofocus: true,
          autocorrect: false,
          textInputAction: TextInputAction.done,
          onChanged: onChanged,
          onSubmitted: onSubmitted,
        ),
      ],
    );
  }

  Widget _buildClozeSentence(BuildContext context, String clozeText) {
    final theme = context.appTheme;
    final blank = RegExp(r'_{3,}').firstMatch(clozeText);
    if (blank == null) {
      return Text(
        clozeText,
        style: AppTypography.targetLanguage.copyWith(color: theme.textPrimary),
        textAlign: TextAlign.center,
      );
    }

    return RichText(
      textAlign: TextAlign.center,
      text: TextSpan(
        style: AppTypography.targetLanguage.copyWith(color: theme.textPrimary),
        children: [
          TextSpan(text: clozeText.substring(0, blank.start)),
          WidgetSpan(
            alignment: PlaceholderAlignment.middle,
            child: Container(
              margin: const EdgeInsets.symmetric(horizontal: 4),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
              decoration: BoxDecoration(
                color: theme.primaryContainer,
                borderRadius: AppRadius.borderSm,
                border: Border.all(color: theme.primary, width: 1.5),
              ),
              child: Text(
                '  ?  ',
                style: AppTypography.labelLarge.copyWith(
                  color: theme.primary,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
          TextSpan(text: clozeText.substring(blank.end)),
        ],
      ),
    );
  }
}
