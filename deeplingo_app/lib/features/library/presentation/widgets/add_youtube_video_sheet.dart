import 'package:flutter/material.dart';

import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_text_field.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';

class AddYouTubeVideoSheet extends StatefulWidget {
  const AddYouTubeVideoSheet({required this.onSubmit, super.key});

  final ValueChanged<String> onSubmit;

  @override
  State<AddYouTubeVideoSheet> createState() => _AddYouTubeVideoSheetState();
}

class _AddYouTubeVideoSheetState extends State<AddYouTubeVideoSheet> {
  final _controller = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final value = _controller.text.trim();
    final uri = Uri.tryParse(value);
    if (value.isEmpty) {
      setState(() => _error = 'Paste a YouTube link.');
      return;
    }
    if (uri == null ||
        !uri.hasAuthority ||
        (uri.scheme != 'https' && uri.scheme != 'http')) {
      setState(() => _error = 'Enter a valid web link.');
      return;
    }
    Navigator.of(context).pop();
    widget.onSubmit(value);
  }

  @override
  Widget build(BuildContext context) => AnimatedPadding(
    duration: const Duration(milliseconds: 180),
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Paste a YouTube link and we’ll prepare it for learning.',
          style: AppTypography.bodyMedium,
        ),
        const SizedBox(height: AppSpacing.base),
        AppTextField(
          key: const Key('library-import-url'),
          controller: _controller,
          label: 'YouTube URL',
          hintText: 'https://youtube.com/watch?v=…',
          errorText: _error,
          keyboardType: TextInputType.url,
          textInputAction: TextInputAction.done,
          autofocus: true,
          autocorrect: false,
          onChanged: (_) {
            if (_error != null) setState(() => _error = null);
          },
          onSubmitted: (_) => _submit(),
        ),
        const SizedBox(height: AppSpacing.lg),
        AppPrimaryButton(
          label: 'Add to Library',
          icon: Icons.add_link_rounded,
          onPressed: _submit,
        ),
      ],
    ),
  );
}
