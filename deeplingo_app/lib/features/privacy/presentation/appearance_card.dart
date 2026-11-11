import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/theme/theme_preference.dart';

class AppearanceCard extends StatelessWidget {
  const AppearanceCard({super.key});

  @override
  Widget build(BuildContext context) {
    final preference = context.watch<ThemePreference?>();
    if (preference == null) return const SizedBox.shrink();
    final s = ReviewStrings.of(context);
    return AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            s.t('Appearance'),
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: [
              for (final (mode, label) in [
                (ThemeMode.system, 'Match device'),
                (ThemeMode.light, 'Light'),
                (ThemeMode.dark, 'Dark'),
              ])
                ChoiceChip(
                  label: Text(s.t(label)),
                  selected: preference.mode == mode,
                  onSelected: (_) => preference.select(mode),
                ),
            ],
          ),
        ],
      ),
    );
  }
}
