import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/errors/app_failure.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/words.dart';
import '../domain/notebooks.dart';
import '../data/api_notebooks_repository.dart';

/// "Add to my words" and, for a prepared occurrence, "I know this". Saving
/// sends selectors only; "I know this" opens a short check the server grades.
class WordActions extends StatefulWidget {
  const WordActions({
    required this.request,
    this.onKnownCheck,
    this.notebookLanguage,
    this.notebookPicker = false,
    super.key,
  });

  final SaveWordRequest request;
  final VoidCallback? onKnownCheck;
  final String? notebookLanguage;
  final bool notebookPicker;

  @override
  State<WordActions> createState() => _WordActionsState();
}

class _WordActionsState extends State<WordActions> {
  bool _saving = false;
  bool _picking = false;
  MyWord? _saved;
  String? _error;
  Future<List<NotebookSummary>>? _notebooks;
  final _chosen = <String>{};
  bool _notebookFailed = false;

  @override
  void initState() {
    super.initState();
    if (!widget.notebookPicker) _loadNotebooks();
  }

  void _loadNotebooks() {
    final language = widget.notebookLanguage;
    final repository = context.read<ApiNotebooksRepository?>();
    if (language != null && language.isNotEmpty && repository != null) {
      _notebooks = repository.list(language);
    }
  }

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    final notebooks = context.read<ApiNotebooksRepository?>();
    final session = context.read<SessionManager?>();
    final principal = session?.principalId;
    final chosen = _chosen.toList(growable: false);
    try {
      final saved = await context.read<WordsRepository>().save(widget.request);
      if (!mounted || principal != session?.principalId) return;
      var notebookFailed = false;
      for (final id in chosen) {
        if (!mounted || principal != session?.principalId) return;
        try {
          await notebooks!.addMember(id, saved.conceptId);
        } catch (_) {
          notebookFailed = true;
        }
      }
      if (mounted && principal == session?.principalId) {
        setState(() {
          _saved = saved;
          _notebookFailed = notebookFailed;
        });
      }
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
    final canPickNotebook =
        widget.notebookPicker &&
        (widget.notebookLanguage?.isNotEmpty ?? false) &&
        context.read<ApiNotebooksRepository?>() != null;
    final s = ReviewStrings.of(context);
    return Column(
      key: const Key('word-actions'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_notebooks != null &&
            saved == null &&
            (!widget.notebookPicker || _picking))
          FutureBuilder<List<NotebookSummary>>(
            future: _notebooks,
            builder: (context, snapshot) => Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(s.t('Save to')),
                Wrap(
                  spacing: AppSpacing.sm,
                  children: [
                    Chip(
                      label: Text(s.t('All words')),
                      avatar: const AppIcon(Icons.check, size: 16),
                    ),
                    for (final notebook
                        in snapshot.data ?? const <NotebookSummary>[])
                      FilterChip(
                        label: Text(notebook.name),
                        selected: _chosen.contains(notebook.id),
                        onSelected: _saving
                            ? null
                            : (selected) => setState(() {
                                if (selected) {
                                  _chosen.add(notebook.id);
                                } else {
                                  _chosen.remove(notebook.id);
                                }
                              }),
                      ),
                  ],
                ),
                if (snapshot.hasError)
                  AppTextButton(
                    label: s.t('Retry notebooks'),
                    onPressed: () => setState(_loadNotebooks),
                  ),
                const SizedBox(height: AppSpacing.sm),
              ],
            ),
          ),
        if (canPickNotebook && saved == null)
          AppPrimaryButton(
            key: const Key('lookup-notebook-picker'),
            label: s.t(_picking ? 'Done' : 'Save word to notebook'),
            icon: _picking ? Icons.check : Icons.keyboard_arrow_down,
            isLoading: _saving,
            onPressed: _saving
                ? null
                : _picking
                ? _save
                : () => setState(() {
                    _loadNotebooks();
                    _picking = true;
                  }),
          )
        else
          Row(
            children: [
              Expanded(
                child: AppSecondaryButton(
                  key: const Key('save-word'),
                  label: saved == null
                      ? (_chosen.isEmpty
                            ? s.t('Add to my words')
                            : s.t('Save to {n} places', {
                                'n': _chosen.length + 1,
                              }))
                      : saved.list == WordList.known
                      ? s.t('Already known')
                      : s.t('Saved to my words'),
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
        if (_notebookFailed)
          Text(
            s.t(
              'Saved to my words, but not to every notebook. Add it from the notebook.',
            ),
            style: AppTypography.bodySmall.copyWith(color: theme.error),
          )
        else if (saved != null && _chosen.isNotEmpty)
          Text(s.t('Also added to {n} notebooks.', {'n': _chosen.length})),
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
