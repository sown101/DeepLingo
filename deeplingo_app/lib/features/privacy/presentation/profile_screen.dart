import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../design_system/components/app_buttons.dart';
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
    return ListView(
      padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
      children: [
        Text(
          'Your data',
          style: AppTypography.titleLarge.copyWith(color: theme.textPrimary),
        ),
        const SizedBox(height: AppSpacing.sm),
        Text(
          'See everything DeepLingo stores about you, manage what your companion '
          'remembers, and read how your data is used.',
          style: AppTypography.bodyMedium.copyWith(color: theme.textSecondary),
        ),
        const SizedBox(height: AppSpacing.md),
        AppSecondaryButton(
          label: 'Copy my data',
          icon: Icons.copy_rounded,
          isLoading: _copying,
          onPressed: _copyMyData,
        ),
        if (_message case final message?)
          Padding(
            padding: const EdgeInsets.only(top: AppSpacing.sm),
            child: Text(message, key: const Key('profile-data-message')),
          ),
        const SizedBox(height: AppSpacing.sm),
        AppSecondaryButton(
          label: 'Companion memory',
          icon: Icons.psychology_alt_rounded,
          onPressed: () => context.push(AppRoutes.companionMemory),
        ),
        const SizedBox(height: AppSpacing.sm),
        AppSecondaryButton(
          label: 'Privacy',
          icon: Icons.privacy_tip_outlined,
          onPressed: () => context.push(AppRoutes.privacy),
        ),
        const SizedBox(height: AppSpacing.xl),
        AppSecondaryButton(label: 'Sign out', onPressed: widget.onSignOut),
      ],
    );
  }
}
