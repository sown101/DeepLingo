import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/auth/session_manager.dart';
import '../../../core/audio/speech_recorder.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../../privacy/data/account_settings_repository.dart';
import '../data/api_notebooks_repository.dart';
import '../data/api_words_repository.dart';
import '../domain/notebook_review.dart';
import '../domain/words.dart';
import 'notebook_practice_run.dart';
import 'notebook_practice_questions.dart';
import 'notebook_stroke_guide.dart';
import '../domain/notebooks.dart';

enum NotebookStudyMode { flashcards, practice, writing }

class NotebookStudyScreen extends StatefulWidget {
  const NotebookStudyScreen({
    required this.id,
    required this.mode,
    this.reviewPlan,
    super.key,
  });

  final String id;
  final NotebookStudyMode mode;
  final NotebookReviewPlan? reviewPlan;

  @override
  State<NotebookStudyScreen> createState() => _NotebookStudyScreenState();
}

class _NotebookStudyScreenState extends State<NotebookStudyScreen> {
  late final _repo = context.read<ApiNotebooksRepository>();
  late Future<({String language, List<NotebookMember> words})> _read =
      _readScope();

  Future<({String language, List<NotebookMember> words})> _readScope() async {
    final scope = widget.id;
    if (isNotebookReviewGroup(scope)) {
      final detail = await _repo.detail(scope);
      return (language: detail.language, words: detail.members);
    }
    final repo = context.read<WordsRepository>();
    final profile = await context.read<OnboardingRepository>().loadProfile();
    final language = profile.learningLanguageCode;
    if (language == null) throw const FormatException('Missing study language');
    final level = scope.startsWith('level-')
        ? notebookReviewLevel(scope.substring(6))
        : null;
    final words = await repo.list(languageCode: language);
    return (
      language: language,
      words: [
        for (final word in words)
          if (word.saved &&
              (level == null || matchesNotebookReviewLevel(word.rung, level)))
            NotebookMember.fromWord(word),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(
          s.t(switch (widget.mode) {
            NotebookStudyMode.flashcards => 'Flashcard',
            NotebookStudyMode.practice =>
              widget.reviewPlan == null ? 'Learn' : 'Review',
            NotebookStudyMode.writing => 'Writing',
          }),
        ),
      ),
      body: FutureBuilder(
        future: _read,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return Center(
              child: AppTextButton(
                label: s.t('Retry notebook'),
                onPressed: () => setState(() => _read = _readScope()),
              ),
            );
          }
          final data = snapshot.data;
          if (data == null) {
            return Center(child: Text(s.t('Loading the notebook…')));
          }
          if (widget.reviewPlan case final plan?
              when widget.mode == NotebookStudyMode.practice) {
            return NotebookPracticeRun(
              plan: plan,
              words: data.words,
              language: data.language,
              pronounce: (word) => showDialog<bool>(
                context: context,
                builder: (_) =>
                    _WordPronunciation(word: word, language: data.language),
              ),
            );
          }
          final writing = widget.mode == NotebookStudyMode.writing;
          final words = writing
              ? data.words
                    .where(
                      (word) =>
                          data.language.startsWith('zh') &&
                          RegExp(
                            r'\p{Script=Han}',
                            unicode: true,
                          ).hasMatch(word.text),
                    )
                    .toList()
              : data.words;
          if (words.isEmpty) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  s.t(
                    writing
                        ? 'Writing practice is for Chinese words. This notebook has none yet.'
                        : 'This notebook has no words yet.',
                  ),
                ),
              ),
            );
          }
          return _NotebookStudy(
            words: words,
            language: data.language,
            mode: widget.mode,
          );
        },
      ),
    );
  }
}

class _NotebookStudy extends StatefulWidget {
  const _NotebookStudy({
    required this.words,
    required this.language,
    required this.mode,
  });

  final List<NotebookMember> words;
  final String language;
  final NotebookStudyMode mode;

  @override
  State<_NotebookStudy> createState() => _NotebookStudyState();
}

class _NotebookStudyState extends State<_NotebookStudy> {
  final _answer = TextEditingController();
  int _practice = 0;
  int _index = 0;
  bool _flipped = false;
  bool _busy = false;
  bool? _correct;
  String? _error;
  String? _usage;
  ({String id, String rating})? _pending;
  final _sent = <String>{};
  bool _undone = false;
  late final _repo = context.read<ApiNotebooksRepository>();
  late final _session = context.read<SessionManager?>();
  String? _principal;

  @override
  void initState() {
    super.initState();
    _principal = _session?.principalId;
  }

  Future<void> _sendPending() async {
    final pending = _pending;
    if (pending == null || _principal != _session?.principalId) return;
    _pending = null;
    try {
      await _repo.rateMemory(pending.id, pending.rating);
      _sent.add(pending.id);
    } catch (_) {
      _pending = pending;
      rethrow;
    }
  }

  void _back() {
    if (_index == 0 || _busy || _undone) return;
    final previous = _index - 1;
    if (_pending?.id == widget.words[previous].id) _pending = null;
    _advance(previous);
    setState(() => _undone = true);
  }

  void _advance([int? to]) => setState(() {
    _index = to ?? _index + 1;
    _flipped = false;
    _error = null;
    _usage = null;
    _correct = null;
    _answer.clear();
  });

  Future<void> _rate(
    NotebookMember word,
    String rating, {
    required bool memory,
  }) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (_principal != _session?.principalId) return;
      if (memory) {
        if (_pending?.id != word.id) await _sendPending();
        if (!mounted || _principal != _session?.principalId) return;
        if (!_sent.contains(word.id)) _pending = (id: word.id, rating: rating);
        if (_index + 1 == widget.words.length) await _sendPending();
        if (!mounted) return;
        _advance();
        _undone = false;
      } else {
        await _repo.rateUsage(word.id, rating);
        if (mounted && _principal == _session?.principalId) {
          setState(() => _usage = rating);
        }
      }
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Your rating could not be saved. Try again.');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _check(NotebookMember word) {
    final answer = notebookTypedAnswer(_answer.text, word);
    if (answer != null) setState(() => _correct = answer);
  }

  @override
  void dispose() {
    if (!_busy && _pending != null && _principal == _session?.principalId) {
      unawaited(_sendPending().catchError((Object _) {}));
    }
    _answer.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final writing = widget.mode == NotebookStudyMode.writing;
    final flashcards = widget.mode == NotebookStudyMode.flashcards;
    if (_index >= widget.words.length) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const AppMascot(state: MascotState.happy, size: 96),
            AppSecondaryButton(
              label: s.t('Study again'),
              fullWidth: false,
              onPressed: () {
                _sent.clear();
                _undone = false;
                _advance(0);
              },
            ),
          ],
        ),
      );
    }
    final word = widget.words[_index];
    final count = '${_index + 1} / ${widget.words.length}';
    final answer = word.gloss ?? '';
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 600),
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(count, textAlign: TextAlign.center),
            const SizedBox(height: 16),
            if (flashcards) ...[
              AppCard(
                variant: AppCardVariant.elevated,
                onTap: () => setState(() => _flipped = !_flipped),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 40),
                  child: Column(
                    children: [
                      Text(
                        word.text,
                        style: Theme.of(context).textTheme.displayMedium,
                      ),
                      if (_flipped) ...[
                        if (word.reading case final reading?) Text(reading),
                        Text(answer),
                      ],
                      Text(s.t(_flipped ? 'Show the word' : 'Show the answer')),
                    ],
                  ),
                ),
              ),
              if (_flipped) ...[
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final (value, label) in [
                      ('not_yet', 'Not yet'),
                      ('with_help', 'With a hint'),
                      ('on_my_own', 'On my own'),
                    ])
                      ChoiceChip(
                        label: Text(s.t(label)),
                        selected: _usage == value,
                        onSelected: _busy
                            ? null
                            : (_) => _rate(word, value, memory: false),
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                children: [
                  for (final (value, label) in [
                    ('not_yet', 'Not yet'),
                    ('unsure', 'Unsure'),
                    ('remembered', 'Remembered'),
                  ])
                    AppSecondaryButton(
                      label: s.t(label),
                      fullWidth: false,
                      compact: true,
                      onPressed: _busy
                          ? null
                          : () => _rate(word, value, memory: true),
                    ),
                ],
              ),
            ] else if (writing) ...[
              Text(
                word.text,
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.displayMedium,
              ),
              if (word.reading case final reading?)
                Text(reading, textAlign: TextAlign.center),
              Text(answer, textAlign: TextAlign.center),
              const SizedBox(height: 12),
              NotebookStrokeGuide(key: ValueKey(word.id), text: word.text),
            ] else ...[
              Wrap(
                spacing: 6,
                children: [
                  for (final (i, label) in [
                    'Type the word',
                    'Match each word with its meaning',
                    'Put the sentence in order',
                  ].indexed)
                    ChoiceChip(
                      label: Text(s.t(label)),
                      selected: i == _practice,
                      onSelected: (_) => setState(() => _practice = i),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              if (_practice == 1)
                NotebookMatchQuestion(
                  key: ValueKey(word.id),
                  words: [
                    ...widget.words.skip(_index),
                    ...widget.words.take(_index),
                  ],
                )
              else if (_practice == 2)
                NotebookOrderQuestion(
                  key: ValueKey(word.id),
                  language: widget.language,
                  load: () {
                    final repo = context.read<WordsRepository>();
                    return repo is ApiWordsRepository
                        ? repo.practiceExamples(word.id)
                        : repo.examples(word.id);
                  },
                )
              else
                AppCard(
                  child: Column(
                    children: [
                      Text(
                        answer.isEmpty ? word.text : answer,
                        style: Theme.of(context).textTheme.headlineSmall,
                      ),
                      if (answer.isNotEmpty) ...[
                        TextField(
                          controller: _answer,
                          enabled: _correct == null,
                          decoration: InputDecoration(
                            labelText: s.t('Type the word'),
                          ),
                          onSubmitted: (_) {
                            if (_correct == null) _check(word);
                          },
                        ),
                        AppSecondaryButton(
                          label: s.t('Check'),
                          onPressed: _correct == null
                              ? () => _check(word)
                              : null,
                        ),
                      ],
                      if (_correct case final correct?)
                        Text(correct ? s.t('Correct') : word.text),
                    ],
                  ),
                ),
              AppTextButton(
                label: s.t('Pronunciation practice'),
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (_) =>
                      _WordPronunciation(word: word, language: widget.language),
                ),
              ),
            ],
            if (_error case final message?) Text(s.t(message)),
            const SizedBox(height: 8),
            if (flashcards)
              AppTextButton(
                label: s.t('Back'),
                onPressed: _index == 0 || _busy || _undone ? null : _back,
              )
            else
              AppTextButton(
                label: s.t('Next word'),
                onPressed: _busy ? null : _advance,
              ),
          ],
        ),
      ),
    );
  }
}

class _WordPronunciation extends StatefulWidget {
  const _WordPronunciation({required this.word, required this.language});
  final NotebookMember word;
  final String language;

  @override
  State<_WordPronunciation> createState() => _WordPronunciationState();
}

class _WordPronunciationState extends State<_WordPronunciation> {
  SpeechRecorder? _recorder;
  Timer? _limit;
  String? _principal;
  String? _error;
  double? _score;
  bool? _passed;
  bool _busy = false;

  Future<void> _start() async {
    final consent = context.read<AccountSettingsRepository>();
    final session = context.read<SessionManager?>();
    final factory =
        context.read<SpeechRecorderFactory?>() ?? RecordSpeechRecorder.new;
    final principal = session?.principalId;
    setState(() {
      _busy = true;
      _error = null;
      _score = null;
    });
    SpeechRecorder? opening;
    try {
      if (await consent.consentStatus() != 'granted') {
        if (mounted) setState(() => _error = 'Voice processing is off.');
        return;
      }
      if (!mounted || principal != session?.principalId) return;
      opening = factory();
      await opening.start();
      if (!mounted || principal != session?.principalId) return;
      _recorder = opening;
      opening = null;
      _principal = principal;
      _limit = Timer(const Duration(seconds: 5), _stop);
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Microphone unavailable');
      }
    } finally {
      if (opening != null) await opening.dispose();
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _stop() async {
    final recorder = _recorder;
    if (recorder == null) return;
    final repository = context.read<ApiNotebooksRepository>();
    final session = context.read<SessionManager?>();
    _limit?.cancel();
    setState(() {
      _recorder = null;
      _busy = true;
    });
    try {
      final pcm = await recorder.stop();
      if (!mounted || _principal != session?.principalId) return;
      if (pcmDurationMs(pcm) < 300) {
        setState(
          () => _error =
              'That was too short. Say the whole word, then press Stop.',
        );
        return;
      }
      final result = await repository.assessWord(
        widget.language,
        widget.word.text,
        pcm,
      );
      if (mounted && _principal == session?.principalId) {
        setState(() {
          _score = result.score;
          _passed = _passed == true || result.passed;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _error =
              'The service is temporarily unavailable. Please try again.',
        );
      }
    } finally {
      await recorder.dispose();
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _limit?.cancel();
    if (_recorder case final recorder?) unawaited(recorder.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final recording = _recorder != null;
    return AlertDialog(
      title: Text(s.t('Pronunciation practice')),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(widget.word.text),
          if (_score case final score?)
            Text('${s.t('Pronunciation score')} · ${score.round()}'),
          if (_error case final error?) Text(s.t(error)),
        ],
      ),
      actions: [
        AppTextButton(
          label: s.t('Close'),
          onPressed: () => Navigator.pop(context, _passed),
        ),
        AppPrimaryButton(
          label: s.t(recording ? 'Stop' : 'Record'),
          fullWidth: false,
          isLoading: _busy,
          onPressed: recording ? _stop : _start,
        ),
      ],
    );
  }
}
