import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/words.dart';

/// "Add to my words" and, for a prepared occurrence, "I know this" (ADR-020). Saving
/// sends selectors only; "I know this" opens a short check the server grades.
class WordActions extends StatefulWidget {
  const WordActions({required this.request, this.onKnownCheck, super.key});

  final SaveWordRequest request;
  final VoidCallback? onKnownCheck;

  @override
  State<WordActions> createState() => _WordActionsState();
}

class _WordActionsState extends State<WordActions> {
  bool _saving = false;
  MyWord? _saved;
  String? _error;

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final saved = await context.read<WordsRepository>().save(widget.request);
      if (mounted) setState(() => _saved = saved);
    } on AppFailure catch (failure) {
      if (mounted) {
        setState(
          () => _error = failure.statusCode == 422
              ? 'This word has no dictionary meaning to save yet.'
              : 'This word could not be saved. Please try again.',
        );
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _error = 'This word could not be saved. Please try again.',
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final saved = _saved;
    return Column(
      key: const Key('word-actions'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: AppSecondaryButton(
                key: const Key('save-word'),
                label: saved == null
                    ? 'Add to my words'
                    : saved.list == WordList.known
                    ? 'Already known'
                    : 'Saved to my words',
                icon: saved == null
                    ? Icons.bookmark_add_outlined
                    : Icons.bookmark_added_rounded,
                isLoading: _saving,
                onPressed: saved == null && !_saving ? _save : null,
              ),
            ),
            if (widget.onKnownCheck != null) ...[
              const SizedBox(width: AppSpacing.md),
              Expanded(
                child: AppSecondaryButton(
                  key: const Key('known-check'),
                  label: 'I know this',
                  icon: Icons.task_alt_rounded,
                  onPressed: widget.onKnownCheck,
                ),
              ),
            ],
          ],
        ),
        if (widget.onKnownCheck != null) ...[
          const SizedBox(height: AppSpacing.xs),
          Text(
            '“I know this” starts a short check. Get every answer right and '
            'the word leaves new practice.',
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
          ),
        ],
        if (_error case final error?) ...[
          const SizedBox(height: AppSpacing.xs),
          Text(
            error,
            style: AppTypography.bodySmall.copyWith(color: theme.error),
          ),
        ],
      ],
    );
  }
}
