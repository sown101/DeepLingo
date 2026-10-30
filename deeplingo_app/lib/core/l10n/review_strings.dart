import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

import 'review_vi.dart';

/// English keys and the web's Vietnamese catalog, scoped to migrated screens.
class ReviewStrings {
  const ReviewStrings(this.locale);
  final Locale locale;
  static const delegate = _ReviewStringsDelegate();
  static ReviewStrings of(BuildContext context) =>
      Localizations.of<ReviewStrings>(context, ReviewStrings) ??
      const ReviewStrings(Locale('en'));
  String t(String english, [Map<String, Object> params = const {}]) {
    final text = locale.languageCode == 'vi'
        ? reviewVietnamese[english] ?? english
        : english;
    return text.replaceAllMapped(
      RegExp(r'\{(\w+)\}'),
      (m) => params[m[1]]?.toString() ?? m[0]!,
    );
  }
}

class _ReviewStringsDelegate extends LocalizationsDelegate<ReviewStrings> {
  const _ReviewStringsDelegate();
  @override
  bool isSupported(Locale locale) => true;
  @override
  Future<ReviewStrings> load(Locale locale) =>
      SynchronousFuture(ReviewStrings(locale));
  @override
  bool shouldReload(_ReviewStringsDelegate old) => false;
}
