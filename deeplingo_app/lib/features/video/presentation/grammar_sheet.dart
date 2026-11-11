import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/grammar_explanation.dart';

/// The grammar of the chosen words, or of the whole sentence. The explanation is read from the
/// server once per choice; the sheet says whether a model wrote it.
class GrammarSheet extends StatefulWidget {
  const GrammarSheet({
    required this.load,
    required this.initialScope,
    super.key,
  });

  /// Reads the explanation for a scope from the server.
  final Future<GrammarExplanation> Function(GrammarScope scope) load;
  final GrammarScope initialScope;

  @override
  State<GrammarSheet> createState() => _GrammarSheetState();
}

class _GrammarSheetState extends State<GrammarSheet> {
  late GrammarScope _scope = widget.initialScope;
  GrammarExplanation? _data;
  bool _failed = false, _loading = true;
  int _version = 0;

  ReviewStrings get s => ReviewStrings.of(context);

  @override
  void initState() {
    super.initState();
    _run();
  }

  Future<void> _run() async {
    final version = ++_version;
    setState(() {
      _loading = true;
      _failed = false;
      _data = null;
    });
    try {
      final data = await widget.load(_scope);
      if (mounted && version == _version) {
        setState(() {
          _data = data;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted && version == _version) {
        setState(() {
          _failed = true;
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final data = _data;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.lg,
          0,
          AppSpacing.lg,
          AppSpacing.lg,
        ),
        child: SingleChildScrollView(
          child: Column(
            key: const Key('grammar-sheet'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      s.t('Grammar explanation'),
                      style: AppTypography.titleMedium.copyWith(
                        color: theme.textPrimary,
                      ),
                    ),
                  ),
                  IconButton(
                    key: const Key('grammar-close'),
                    tooltip: s.t('Close grammar explanation'),
                    icon: const AppIcon(Icons.close_rounded),
                    onPressed: () => Navigator.of(context).pop(),
                  ),
                ],
              ),
              if (_loading)
                Text(
                  s.t('Analysing the selected part…'),
                  key: const Key('grammar-loading'),
                ),
              if (_failed)
                Column(
                  key: const Key('grammar-failed'),
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      s.t(
                        'This part could not be explained. Choose a shorter part or try again.',
                      ),
                      style: AppTypography.bodyMedium.copyWith(
                        color: theme.error,
                      ),
                    ),
                    AppTextButton(
                      key: const Key('grammar-retry'),
                      label: s.t('Retry'),
                      onPressed: _run,
                    ),
                  ],
                ),
              if (data != null) ...[
                Container(
                  padding: const EdgeInsets.all(AppSpacing.md),
                  decoration: BoxDecoration(
                    color: theme.surfaceSubtle,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    data.sourceText,
                    key: const Key('grammar-source'),
                    style: AppTypography.bodyLarge.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.xs),
                Text(
                  data.aiUnverified
                      ? s.t('AI explanation, unverified')
                      : s.t('Prepared content, not yet approved'),
                  key: const Key('grammar-origin'),
                  style: AppTypography.caption.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
                for (final section in [
                  data.sentenceStructure,
                  data.grammar,
                  data.importantWords,
                ]) ...[
                  const SizedBox(height: AppSpacing.md),
                  Text(
                    section.title,
                    style: AppTypography.titleSmall.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                  Text(
                    section.text,
                    style: AppTypography.bodyMedium.copyWith(
                      color: theme.textPrimary,
                    ),
                  ),
                ],
              ],
              if (_scope == GrammarScope.selection) ...[
                const SizedBox(height: AppSpacing.md),
                AppSecondaryButton(
                  key: const Key('grammar-whole-sentence'),
                  label: s.t('Analyse the whole sentence'),
                  onPressed: _loading
                      ? null
                      : () {
                          _scope = GrammarScope.sentence;
                          _run();
                        },
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
