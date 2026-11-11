import 'package:flutter/material.dart';

import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../shared/learner_scope.dart';
import '../data/account_settings_repository.dart';

class TranscriptsCard extends StatefulWidget {
  const TranscriptsCard({
    required this.repository,
    this.voiceStatus,
    super.key,
  });

  final AccountSettingsRepository repository;
  final String? voiceStatus;

  @override
  State<TranscriptsCard> createState() => _TranscriptsCardState();
}

class _TranscriptsCardState extends State<TranscriptsCard>
    with LearnerScope<TranscriptsCard> {
  ({String status, bool active})? _consent;
  final _turns = <KeptTranscript>[];
  String? _next;
  bool _busy = false;
  bool _loaded = false;
  bool _readFailed = false;
  bool _writeFailed = false;

  @override
  void initState() {
    super.initState();
    initLearnerScope();
    _load();
  }

  @override
  void didUpdateWidget(TranscriptsCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.voiceStatus != null &&
        oldWidget.voiceStatus != widget.voiceStatus) {
      _load();
    }
  }

  @override
  void learnerScopeChanged(bool authenticated) {
    setState(() {
      _turns.clear();
      _consent = null;
      _next = null;
      _busy = false;
      _loaded = false;
      _readFailed = false;
      _writeFailed = false;
    });
    if (authenticated) _load();
  }

  Future<void> _load([String? before]) async {
    if (_busy) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _readFailed = false;
    });
    try {
      if (before == null) {
        final consent = await widget.repository.transcriptConsent();
        if (!currentScope(scope)) return;
        setState(() => _consent = consent);
      }
      final page = await widget.repository.transcripts(before);
      if (!currentScope(scope)) return;
      setState(() {
        if (before == null) _turns.clear();
        final seen = _turns.map((turn) => turn.id).toSet();
        _turns.addAll(page.turns.where((turn) => seen.add(turn.id)));
        _next = page.next == before ? null : page.next;
        _loaded = true;
      });
    } catch (_) {
      if (currentScope(scope)) setState(() => _readFailed = true);
    } finally {
      if (currentScope(scope)) setState(() => _busy = false);
    }
  }

  Future<void> _change(Future<void> Function() write) async {
    if (_busy) return;
    final scope = scopeRevision;
    setState(() {
      _busy = true;
      _writeFailed = false;
    });
    try {
      await write();
    } catch (_) {
      if (currentScope(scope)) setState(() => _writeFailed = true);
    } finally {
      if (currentScope(scope)) {
        setState(() => _busy = false);
        await _load();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final consent = _consent;
    return AppCard(
      variant: AppCardVariant.elevated,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(s.t('Keep transcripts')),
            value: consent?.status == 'granted',
            onChanged: _busy || consent == null
                ? null
                : (value) => _change(
                    () => widget.repository.setTranscriptConsent(value),
                  ),
          ),
          Text(
            s.t(
              'Keeps the text for 12 months so you can review mistakes. Audio is not kept.',
            ),
          ),
          if (consent != null)
            Text(
              s.t(switch (consent.status) {
                'granted' when consent.active => 'Transcripts are being kept.',
                'granted' => 'Transcripts are allowed but not kept while voice processing is off.',
                'revoked' => 'Transcripts are not kept.',
                _ => 'Transcripts are off until you allow them.',
              }),
            ),
          if (_readFailed) ...[
            Text(s.t('Your transcripts could not be loaded.')),
            AppTextButton(
              label: s.t('Retry transcripts'),
              onPressed: _busy ? null : _load,
            ),
          ],
          if (_writeFailed)
            Text(s.t('That change could not be saved. Please try again.')),
          if (_loaded)
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: Text(s.t('Kept transcripts')),
              subtitle: Text(
                _turns.isEmpty
                    ? s.t('No transcripts are kept.')
                    : s.t('{n} turns kept', {'n': _turns.length}),
              ),
              children: [
                for (final turn in _turns)
                  _TranscriptRow(
                    turn: turn,
                    onDelete: _busy
                        ? null
                        : () => _change(
                            () => widget.repository.deleteTranscript(turn.id),
                          ),
                  ),
                if (_next case final before?)
                  AppTextButton(
                    label: s.t('Show older transcripts'),
                    onPressed: _busy ? null : () => _load(before),
                  ),
                if (_turns.isNotEmpty)
                  AppTextButton(
                    label: s.t('Delete all transcripts'),
                    onPressed: _busy
                        ? null
                        : () => _change(widget.repository.deleteTranscript),
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

class _TranscriptRow extends StatelessWidget {
  const _TranscriptRow({required this.turn, required this.onDelete});
  final KeptTranscript turn;
  final VoidCallback? onDelete;

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final local = MaterialLocalizations.of(context);
    final when =
        '${local.formatMediumDate(turn.when)} · ${local.formatTimeOfDay(TimeOfDay.fromDateTime(turn.when))}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Divider(),
        Text([when, ?turn.topic].join(' · ')),
        if (turn.agentText case final agent?) Text(agent),
        Text(turn.learnerText, style: Theme.of(context).textTheme.titleMedium),
        for (final correction in turn.corrections)
          Text(
            '${correction.quote} → ${correction.suggestion}${correction.note == null ? '' : ' · ${correction.note}'}',
          ),
        if (turn.weakWords.isNotEmpty)
          Text('${s.t('Words to practise:')} ${turn.weakWords.join(', ')}'),
        AppTextButton(label: s.t('Delete'), onPressed: onDelete),
      ],
    );
  }
}
