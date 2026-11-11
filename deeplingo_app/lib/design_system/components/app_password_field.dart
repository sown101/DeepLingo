import 'package:flutter/material.dart';

import '../../core/l10n/review_strings.dart';
import 'app_icon.dart';
import '../theme/app_theme_extension.dart';
import 'app_text_field.dart';

/// Password field with accessible show/hide toggle.
class AppPasswordField extends StatefulWidget {
  const AppPasswordField({
    this.controller,
    this.focusNode,
    this.label = 'Password',
    this.hintText = 'Enter your password',
    this.helperText,
    this.errorText,
    this.textInputAction,
    this.enabled = true,
    this.autofillHints = const [AutofillHints.password],
    this.onChanged,
    this.onSubmitted,
    this.validator,
    super.key,
  });

  final TextEditingController? controller;
  final FocusNode? focusNode;
  final String label;
  final String hintText;
  final String? helperText;
  final String? errorText;
  final TextInputAction? textInputAction;
  final bool enabled;
  final Iterable<String>? autofillHints;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;
  final FormFieldValidator<String>? validator;

  @override
  State<AppPasswordField> createState() => _AppPasswordFieldState();
}

class _AppPasswordFieldState extends State<AppPasswordField> {
  bool _obscured = true;

  void _toggleVisibility() {
    setState(() => _obscured = !_obscured);
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final tooltip = ReviewStrings.of(context)
        .t(_obscured ? 'Show password' : 'Hide password');

    return AppTextField(
      controller: widget.controller,
      focusNode: widget.focusNode,
      label: widget.label,
      hintText: widget.hintText,
      helperText: widget.helperText,
      errorText: widget.errorText,
      obscureText: _obscured,
      keyboardType: TextInputType.visiblePassword,
      textInputAction: widget.textInputAction,
      enabled: widget.enabled,
      autocorrect: false,
      autofillHints: widget.autofillHints,
      onChanged: widget.onChanged,
      onSubmitted: widget.onSubmitted,
      validator: widget.validator,
      prefixIcon: Icon(
        Icons.lock_outline_rounded,
        size: 20,
        color: widget.errorText != null ? theme.error : theme.textSecondary,
      ),
      suffixIcon: Semantics(
        label: tooltip,
        button: true,
        child: IconButton(
          icon: AppIcon(
            _obscured
                ? Icons.visibility_outlined
                : Icons.visibility_off_outlined,
            size: 20,
            color: theme.textSecondary,
          ),
          tooltip: tooltip,
          onPressed: widget.enabled ? _toggleVisibility : null,
        ),
      ),
    );
  }
}
