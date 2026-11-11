import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/l10n/review_strings.dart';
import '../../shared/learner_scope.dart';
import '../data/account_settings_repository.dart';
import '../data/data_export_saver.dart';
import 'profile_settings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_entrance.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../data/account_data_repository.dart';
import '../../../design_system/components/app_tab_bar.dart';

/// Profile tab: the learner's data and privacy, and sign out.
class ProfileScreen extends StatefulWidget {
  const ProfileScreen({required this.onSignOut, super.key});
  final VoidCallback onSignOut;

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen>
    with LearnerScope<ProfileScreen> {
  ReviewStrings get s => ReviewStrings.of(context);
  @override
  void initState() {
    super.initState();
    initLearnerScope();
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    setState(() {
      _downloading = false;
      _message = null;
    });
  }

  bool _downloading = false;
  String? _message;

  Future<void> _downloadMyData() async {
    if (_downloading) return;
    final scope = scopeRevision;
    setState(() {
      _downloading = true;
      _message = null;
    });
    try {
      final json = await context.read<AccountDataRepository>().exportJson();
      if (!currentScope(scope)) return;
      await const DataExportSaver().save(json);
    } catch (_) {
      if (currentScope(scope)) {
        setState(() => _message = 'The download failed. Please try again.');
      }
    } finally {
      if (currentScope(scope)) setState(() => _downloading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final settings = context.read<AccountSettingsRepository?>();
    return SafeArea(
      bottom: false,
      child: SingleChildScrollView(
        padding: tabBarScrollPadding(
          context,
          const EdgeInsets.fromLTRB(20, 16, 20, 24),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text(
                s.t('Profile'),
                style: AppTypography.displayMedium.copyWith(
                  color: theme.textPrimary,
                  fontWeight: FontWeight.w800,
                  letterSpacing: -0.6,
                ),
              ),
            ),
            const SizedBox(height: AppSpacing.lg),
            AppEntrance(
              child: AppCard(
                borderRadius: BorderRadius.circular(20),
                child: Row(
                  children: [
                    Container(
                      width: 56,
                      height: 56,
                      decoration: BoxDecoration(
                        color: theme.primaryContainer,
                        shape: BoxShape.circle,
                      ),
                      child: const AppMascot(
                        state: MascotState.happy,
                        size: 40,
                      ),
                    ),
                    const SizedBox(width: AppSpacing.md),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            s.t('Your account'),
                            style: AppTypography.titleMedium.copyWith(
                              color: theme.textPrimary,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            s.t('Data and account'),
                            style: AppTypography.caption.copyWith(
                              color: theme.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
            AppEntrance(
              index: 2,
              child: AppCard(
                onTap: widget.onSignOut,
                borderRadius: BorderRadius.circular(18),
                padding: const EdgeInsets.symmetric(vertical: 16),
                child: Center(
                  child: Text(
                    s.t('Sign out'),
                    style: AppTypography.labelLarge.copyWith(
                      color: theme.error,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ),
            ),
            if (settings != null) ProfileSettings(repository: settings),
            const SizedBox(height: AppSpacing.lg),
            AppEntrance(
              index: 1,
              child: _SettingsGroup(
                title: s.t('Data and account'),
                rows: [
                  _SettingsRow(
                    icon: Icons.menu_book_outlined,
                    color: theme.accent,
                    label: s.t('Notebooks'),
                    onTap: () => context.push(AppRoutes.notebooks),
                  ),
                  _SettingsRow(
                    icon: Icons.download_rounded,
                    color: theme.primary,
                    label: s.t('Download my data'),
                    key: const Key('download-data'),
                    loading: _downloading,
                    showChevron: false,
                    onTap: _downloading ? null : _downloadMyData,
                  ),
                  _SettingsRow(
                    icon: Icons.privacy_tip_outlined,
                    color: theme.textSecondary,
                    label: s.t('Privacy notice'),
                    onTap: () => context.push(AppRoutes.privacy),
                  ),
                ],
              ),
            ),
            if (_message case final message?)
              Padding(
                padding: const EdgeInsets.fromLTRB(6, AppSpacing.sm, 6, 0),
                child: Text(
                  s.t(message),
                  key: const Key('profile-data-message'),
                  style: AppTypography.bodySmall.copyWith(
                    color: theme.textSecondary,
                  ),
                ),
              ),
            const SizedBox(height: AppSpacing.lg),
          ],
        ),
      ),
    );
  }
}

/// iOS-style grouped list: a small caps title over rows in one card.
class _SettingsGroup extends StatelessWidget {
  const _SettingsGroup({required this.title, required this.rows});

  final String title;
  final List<Widget> rows;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(6, 0, 6, 6),
          child: Text(
            title.toUpperCase(),
            style: AppTypography.labelSmall.copyWith(
              color: theme.textSecondary,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.8,
            ),
          ),
        ),
        AppCard(
          padding: EdgeInsets.zero,
          borderRadius: BorderRadius.circular(18),
          child: Column(
            children: [
              for (final (index, row) in rows.indexed) ...[
                if (index > 0)
                  Divider(height: 1, indent: 58, color: theme.surfaceSubtle),
                row,
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _SettingsRow extends StatelessWidget {
  const _SettingsRow({
    super.key,
    required this.icon,
    required this.color,
    required this.label,
    required this.onTap,
    this.loading = false,
    this.showChevron = true,
  });

  final IconData icon;
  final Color color;
  final String label;
  final VoidCallback? onTap;
  final bool loading;
  final bool showChevron;

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Semantics(
      button: true,
      enabled: onTap != null,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 54),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: Row(
              children: [
                Container(
                  width: 32,
                  height: 32,
                  decoration: BoxDecoration(
                    color: color,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: AppIcon(icon, size: 18, color: Colors.white),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    label,
                    style: AppTypography.bodyMedium.copyWith(
                      color: theme.textPrimary,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
                if (loading)
                  const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                else if (showChevron)
                  AppIcon(Icons.chevron_right_rounded, color: theme.textTertiary),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
