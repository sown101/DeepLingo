import 'package:flutter/material.dart';

import '../../../../../design_system/components/app_icon.dart';
import '../../../../../design_system/components/app_card.dart';
import '../../../../../design_system/theme/app_theme_extension.dart';
import '../../../../../design_system/tokens/app_radius.dart';
import '../../../../../design_system/tokens/app_spacing.dart';
import '../../../../../design_system/tokens/app_typography.dart';
import '../../application/activity_renderer.dart';
import '../../domain/activity_execution.dart';

enum McqOptionState { defaultState, selected, correct, incorrect, disabled }

/// Renderer for Multiple Choice Question (MCQ) activities.
class McqActivityRenderer implements ActivityRenderer {
  const McqActivityRenderer({
    this.selectedIndex,
    this.correctIndex,
    this.isSubmitted = false,
    this.onSelect,
  });

  final int? selectedIndex;
  final int? correctIndex;
  final bool isSubmitted;
  final ValueChanged<int>? onSelect;

  @override
  Widget build(BuildContext context, ActivityExecution activity) {
    if (activity is! McqActivity) return const SizedBox.shrink();
    return McqActivityWidget(
      activity: activity,
      selectedIndex: selectedIndex,
      correctIndex: correctIndex,
      isSubmitted: isSubmitted,
      onSelect: onSelect,
    );
  }
}

class McqActivityWidget extends StatelessWidget {
  const McqActivityWidget({
    required this.activity,
    this.selectedIndex,
    this.correctIndex,
    this.isSubmitted = false,
    this.onSelect,
    super.key,
  });

  final McqActivity activity;
  final int? selectedIndex;
  final int? correctIndex;
  final bool isSubmitted;
  final ValueChanged<int>? onSelect;

  static const List<String> _optionLetters = ['A', 'B', 'C', 'D'];

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Question / Prompt
        Container(
          padding: AppSpacing.insetBase,
          decoration: BoxDecoration(
            color: theme.surfaceSubtle,
            borderRadius: AppRadius.borderLg,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Select the correct answer',
                style: AppTypography.labelSmall.copyWith(
                  color: theme.primary,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              Text(
                activity.question,
                style: AppTypography.targetLanguage.copyWith(
                  color: theme.textPrimary,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.xl),

        // 4 Options
        for (var i = 0; i < activity.options.length; i++) ...[
          _buildOptionCard(context, index: i, text: activity.options[i]),
          if (i < activity.options.length - 1)
            const SizedBox(height: AppSpacing.md),
        ],
      ],
    );
  }

  Widget _buildOptionCard(
    BuildContext context, {
    required int index,
    required String text,
  }) {
    final theme = context.appTheme;
    final isSelected = selectedIndex == index;
    final letter = index < _optionLetters.length
        ? _optionLetters[index]
        : '${index + 1}';

    Color bgColor = theme.surface;
    Color borderColor = theme.border;
    Color textColor = theme.textPrimary;
    Widget? trailingIcon;

    if (isSubmitted) {
      if (correctIndex != null && index == correctIndex) {
        bgColor = theme.successContainer;
        borderColor = theme.success;
        textColor = theme.success;
        trailingIcon = AppIcon(
          Icons.check_circle_rounded,
          color: theme.success,
          size: 22,
        );
      } else if (isSelected && correctIndex != null && index != correctIndex) {
        bgColor = theme.errorContainer;
        borderColor = theme.error;
        textColor = theme.error;
        trailingIcon = Icon(Icons.cancel_rounded, color: theme.error, size: 22);
      }
    } else if (isSelected) {
      bgColor = theme.primaryContainer;
      borderColor = theme.primary;
      textColor = theme.primary;
      trailingIcon = Icon(
        Icons.radio_button_checked_rounded,
        color: theme.primary,
        size: 20,
      );
    }

    return AppCard(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.base,
        vertical: AppSpacing.md,
      ),
      backgroundColor: bgColor,
      borderColor: borderColor,
      onTap: isSubmitted ? null : () => onSelect?.call(index),
      child: Row(
        children: [
          // Letter indicator badge
          Container(
            width: 32,
            height: 32,
            decoration: BoxDecoration(
              color: isSelected ? theme.primary : theme.surfaceSubtle,
              borderRadius: AppRadius.borderSm,
            ),
            child: Center(
              child: Text(
                letter,
                style: AppTypography.labelMedium.copyWith(
                  color: isSelected ? theme.onPrimary : theme.textSecondary,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
          const SizedBox(width: AppSpacing.base),
          Expanded(
            child: Text(
              text,
              style: AppTypography.bodyLarge.copyWith(
                color: textColor,
                fontWeight: isSelected ? FontWeight.w600 : FontWeight.w400,
              ),
            ),
          ),
          if (trailingIcon != null) ...[
            const SizedBox(width: AppSpacing.sm),
            trailingIcon,
          ],
        ],
      ),
    );
  }
}
