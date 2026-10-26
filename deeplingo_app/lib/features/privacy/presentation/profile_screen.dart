import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_entrance.dart';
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

class _ProfileScreenState extends State<ProfileScreen> {
  bool _copying = false;
  String? _message;

  Future<void> _copyMyData() async {
    setState(() {
      _copying = true;
      _message = null;
    });
    try {
      final json = await context.read<AccountDataRepository>().exportJson();
      await Clipboard.setData(ClipboardData(text: json));
      if (mounted) {
        setState(
          () => _message =
              'Copied. Paste it into a note or email to keep a copy.',
        );
      }
    } catch (_) {
      if (mounted) {
        setState(() => _message = 'Could not get your data. Please try again.');
      }
    } finally {
      if (mounted) setState(() => _copying = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return SafeArea(
      bottom: false,
      child: ListView(
        padding: tabBarScrollPadding(
          context,
          const EdgeInsets.fromLTRB(20, 16, 20, 24),
        ),
        children: [
          Semantics(
            header: true,
            child: Text(
              'Profile',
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
                    child: Icon(
                      Icons.person_rounded,
                      color: theme.primary,
                      size: 28,
                    ),
                  ),
                  const SizedBox(width: AppSpacing.md),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Your account',
                          style: AppTypography.titleMedium.copyWith(
                            color: theme.textPrimary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          'Your data, companion memory and privacy',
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
          const SizedBox(height: AppSpacing.lg),
          AppEntrance(
            index: 1,
            child: _SettingsGroup(
              title: 'Privacy and data',
              rows: [
                _SettingsRow(
                  icon: Icons.psychology_alt_rounded,
                  color: theme.accent,
                  label: 'Companion memory',
                  onTap: () => context.push(AppRoutes.companionMemory),
                ),
                _SettingsRow(
                  icon: Icons.copy_rounded,
                  color: theme.primary,
                  label: 'Copy my data',
                  loading: _copying,
                  showChevron: false,
                  onTap: _copying ? null : _copyMyData,
                ),
                _SettingsRow(
                  icon: Icons.privacy_tip_outlined,
                  color: theme.textSecondary,
                  label: 'Privacy notice',
                  onTap: () => context.push(AppRoutes.privacy),
                ),
              ],
            ),
          ),
          if (_message case final message?)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, AppSpacing.sm, 6, 0),
              child: Text(
                message,
                key: const Key('profile-data-message'),
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
            ),
          const SizedBox(height: AppSpacing.lg),
          AppEntrance(
            index: 2,
            child: AppCard(
              onTap: widget.onSignOut,
              borderRadius: BorderRadius.circular(18),
              padding: const EdgeInsets.symmetric(vertical: 16),
              child: Center(
                child: Text(
                  'Sign out',
                  style: AppTypography.labelLarge.copyWith(
                    color: theme.error,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ),
          ),
        ],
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
                  child: Icon(icon, size: 18, color: Colors.white),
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
                  Icon(Icons.chevron_right_rounded, color: theme.textTertiary),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
