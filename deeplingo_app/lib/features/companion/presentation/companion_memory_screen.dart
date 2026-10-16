import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../domain/companion_models.dart';
import '../domain/companion_repository.dart';

/// What the companion remembers (ADR-018 phase 2). Learner-owned: view,
/// delete one, delete all, or turn memory off (which deletes everything).
class CompanionMemoryScreen extends StatefulWidget {
  const CompanionMemoryScreen({super.key});

  @override
  State<CompanionMemoryScreen> createState() => _CompanionMemoryScreenState();
}

const _kindLabels = {
  MemoryKind.interest: 'Bạn thích',
  MemoryKind.recurringError: 'Lỗi hay gặp',
  MemoryKind.practisedItem: 'Từ đã dùng khi nói',
  MemoryKind.preference: 'Cách bạn muốn được giúp',
  MemoryKind.sessionSummary: 'Tóm tắt buổi trò chuyện',
};

class _CompanionMemoryScreenState extends State<CompanionMemoryScreen> {
  CompanionMemory? _memory;
  bool _busy = true;
  String? _error;

  CompanionRepository get _repository => context.read<CompanionRepository>();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback(
      (_) => _run(_repository.loadMemory),
    );
  }

  Future<void> _run(Future<CompanionMemory> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final memory = await action();
      if (mounted) setState(() => _memory = memory);
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Something went wrong. Please try again.');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _edit(MemoryNote note) async {
    final text = await showDialog<String>(
      context: context,
      builder: (context) => _EditNoteDialog(initial: note.text),
    );
    if (text == null || text.isEmpty || text == note.text) return;
    await _run(
      () => _deleteThenReload(() => _repository.editMemoryNote(note.id, text)),
    );
  }

  Future<CompanionMemory> _deleteThenReload(
    Future<void> Function() delete,
  ) async {
    await delete();
    return _repository.loadMemory();
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final memory = _memory;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('What your companion remembers')),
      body: ListView(
        padding: const EdgeInsets.all(AppSpacing.lg),
        children: [
          Text(
            'Short notes only, never recordings or whole conversations. Notes '
            'are deleted after 180 days. They help the companion talk with you; '
            'they never change your scores or reviews.',
            style: AppTypography.bodySmall.copyWith(color: theme.textSecondary),
          ),
          const SizedBox(height: AppSpacing.md),
          if (_busy && memory == null) const LinearProgressIndicator(),
          if (_error case final error?)
            Text(
              error,
              style: AppTypography.bodyMedium.copyWith(color: theme.error),
            ),
          if (memory != null) ...[
            SwitchListTile(
              key: const Key('companion-memory-switch'),
              contentPadding: EdgeInsets.zero,
              title: const Text('Remember our conversations'),
              subtitle: Text(
                memory.status == MemoryStatus.ask
                    ? 'You have not decided yet. Turn on to allow memory.'
                    : 'Turning this off deletes every note.',
              ),
              value: memory.status == MemoryStatus.on,
              onChanged: _busy
                  ? null
                  : (enabled) =>
                        _run(() => _repository.setMemoryEnabled(enabled)),
            ),
            if (memory.status == MemoryStatus.on && memory.notes.isEmpty)
              const Text(
                'Nothing yet. Notes appear after you talk with your companion.',
              ),
            for (final note in memory.notes)
              Card(
                child: ListTile(
                  title: Text(
                    note.kind == MemoryKind.practisedItem
                        ? '${note.text} (×${note.usageCount})'
                        : note.text,
                  ),
                  subtitle: Text(
                    [
                      '${_kindLabels[note.kind]} · ${note.languageCode}',
                      if (note.kind != MemoryKind.practisedItem &&
                          note.usageCount > 1)
                        'Noticed ${note.usageCount} times',
                      if (note.exampleQuote case final quote?) '“$quote”',
                    ].join('\n'),
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (note.kind != MemoryKind.practisedItem)
                        IconButton(
                          tooltip: 'Edit note',
                          icon: const Icon(Icons.edit_outlined),
                          onPressed: _busy ? null : () => _edit(note),
                        ),
                      IconButton(
                        tooltip: 'Delete note',
                        icon: const Icon(Icons.delete_outline_rounded),
                        onPressed: _busy
                            ? null
                            : () => _run(
                                () => _deleteThenReload(
                                  () => _repository.deleteMemoryNote(note.id),
                                ),
                              ),
                      ),
                    ],
                  ),
                ),
              ),
            if (memory.notes.isNotEmpty)
              TextButton(
                onPressed: _busy
                    ? null
                    : () => _run(
                        () => _deleteThenReload(_repository.deleteAllMemory),
                      ),
                child: const Text('Delete all notes'),
              ),
          ],
        ],
      ),
    );
  }
}

/// Owns its text controller, so it is disposed only after the dialog is gone.
class _EditNoteDialog extends StatefulWidget {
  const _EditNoteDialog({required this.initial});
  final String initial;

  @override
  State<_EditNoteDialog> createState() => _EditNoteDialogState();
}

class _EditNoteDialogState extends State<_EditNoteDialog> {
  late final _controller = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Edit note'),
    content: TextField(
      key: const Key('memory-note-field'),
      controller: _controller,
      maxLength: 200,
      autofocus: true,
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      TextButton(
        onPressed: () => Navigator.of(context).pop(_controller.text.trim()),
        child: const Text('Save'),
      ),
    ],
  );
}
