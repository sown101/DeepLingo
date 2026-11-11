import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../../app/router.dart';
import '../../../../core/api/api_client.dart';
import '../../../../core/auth/session_manager.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../learning_session/domain/learning_session_models.dart';
import '../../../onboarding/domain/language_selection.dart';
import '../../../onboarding/domain/onboarding_repository.dart';
import '../../../shared/activity/data/pending_attempt_store.dart';
import '../../../shared/activity/domain/activity_execution.dart';
import '../../../shared/activity/domain/activity_feedback.dart';
import '../../../words/domain/words.dart';
import '../../data/api_quick_review_repository.dart';

class QuickReviewScreen extends StatefulWidget {
  const QuickReviewScreen({
    this.mode = 'review',
    this.groupId,
    this.questionType = 'mcq',
    this.conceptIds = const [],
    this.thenCloze = false,
    this.scheduled = false,
    super.key,
  });
  final String mode;
  final String? groupId;
  final String questionType;
  final List<String> conceptIds;
  final bool thenCloze;
  final bool scheduled;
  @override
  State<QuickReviewScreen> createState() => _QuickReviewScreenState();
}

class _QuickReviewScreenState extends State<QuickReviewScreen> {
  late final ApiQuickReviewRepository _repo;
  late final PendingAttemptStore _pending;
  late final SessionManager _session;
  late String _mode;
  late String _type;
  String? _group;
  String? _principal;
  LearnerLanguageProfile? _profile;
  List<ReviewNotebook> _notebooks = [];
  List<MyWord> _cards = [];
  List<ExampleSentence> _examples = [];
  ReviewSkips? _skips;
  LearningSessionNext? _next;
  Map<String, Object?>? _context;
  PendingAttempt? _submission;
  ActivityAssessmentFeedback? _feedback;
  String? _sessionId;
  String? _lastCompleted;
  int _completed = 0;
  int _index = 0;
  int _generation = 0;
  int _exampleGeneration = 0;
  bool _meaningFirst = false;
  bool _flipped = false;
  bool _loading = true;
  bool _busy = false;
  bool _failed = false;
  bool _profileFailed = false;
  bool _notebooksFailed = false;
  bool _examplesFailed = false;
  bool _examplesLoading = false;
  bool _wrongNotebook = false;
  bool _empty = false;
  bool _showSkips = false;
  bool _skipsFailed = false;
  final _answer = TextEditingController();
  int? _selected;

  bool get _configured =>
      widget.scheduled || widget.thenCloze || widget.conceptIds.isNotEmpty;
  String get _scope => ApiQuickReviewRepository.scope(
    _group,
    _type,
    conceptIds: widget.conceptIds,
  );

  void _continueWithCloze() => context.go(
    Uri(
      path: AppRoutes.review,
      queryParameters: {
        'mode': 'review',
        'group_id': ?_group,
        'question_type': 'cloze',
        if (widget.conceptIds.isNotEmpty) 'concept_ids': widget.conceptIds,
      },
    ).toString(),
    extra: true,
  );
  bool _current(int generation) =>
      mounted &&
      generation == _generation &&
      _principal == _session.principalId;
  @override
  void initState() {
    super.initState();
    _mode = widget.mode == 'familiarize' ? 'familiarize' : 'review';
    _type = widget.questionType == 'cloze' ? 'cloze' : 'mcq';
    _group = widget.groupId;
    _session = context.read<SessionManager>();
    _principal = _session.principalId;
    _pending = context.read<PendingAttemptStore>();
    _repo = ApiQuickReviewRepository(
      context.read<ApiClient>(),
      pending: _pending,
    );
    _session.addListener(_authChanged);
    _loadProfile();
  }

  @override
  void dispose() {
    _session.removeListener(_authChanged);
    _answer.dispose();
    super.dispose();
  }

  void _authChanged() {
    if (_principal == _session.principalId &&
        _session.status == SessionStatus.authenticated) {
      return;
    }
    _generation++;
    _exampleGeneration++;
    setState(() {
      _principal = _session.principalId;
      _profile = null;
      _cards = [];
      _examples = [];
      _skips = null;
      _notebooks = [];
      _next = null;
      _context = null;
      _submission = null;
      _feedback = null;
      _sessionId = null;
      _lastCompleted = null;
      _completed = 0;
      _selected = null;
      _answer.clear();
      _busy = false;
      _failed = false;
      _loading = true;
    });
    if (_session.status == SessionStatus.authenticated) _loadProfile();
  }

  Future<void> _loadProfile() async {
    final generation = ++_generation;
    setState(() => _profileFailed = false);
    try {
      final profile = await context.read<OnboardingRepository>().loadProfile();
      if (!_current(generation)) return;
      if (!profile.isComplete || profile.learningLanguageCode == null) {
        throw const FormatException('Incomplete language profile');
      }
      setState(() => _profile = profile);
      await _loadNotebooks();
      if (_current(generation)) _reload();
    } catch (_) {
      if (_current(generation)) setState(() => _profileFailed = true);
    }
  }

  Future<void> _loadNotebooks() async {
    final generation = _generation;
    try {
      final notebooks = await _repo.notebooks(_profile!.learningLanguageCode!);
      if (_current(generation)) {
        setState(() {
          _notebooks = notebooks;
          _notebooksFailed = false;
        });
      }
    } catch (_) {
      if (_current(generation)) setState(() => _notebooksFailed = true);
    }
  }

  void _reload() {
    final generation = ++_generation;
    _exampleGeneration++;
    setState(() {
      _loading = true;
      _failed = false;
      _empty = false;
      _wrongNotebook = false;
      _index = 0;
      _flipped = false;
      _cards = [];
      _examples = [];
      _next = null;
      _context = null;
      _feedback = null;
      _submission = null;
      _sessionId = null;
      _lastCompleted = null;
      _completed = 0;
      _busy = false;
      _selected = null;
      _answer.clear();
    });
    if (_mode == 'familiarize') {
      _loadCards(generation);
    } else {
      _start(generation);
    }
  }

  Future<void> _loadCards(int generation) async {
    try {
      final cards = await _repo.cards(_profile!.learningLanguageCode!, _group);
      if (!_current(generation)) return;
      setState(() {
        _cards = cards;
        _loading = false;
      });
      _loadExample();
    } catch (error) {
      if (_current(generation)) {
        setState(() {
          _failed = true;
          _loading = false;
          _wrongNotebook = error is NotebookLanguageMismatch;
        });
      }
    }
  }

  Future<void> _loadExample() async {
    if (_cards.isEmpty) return;
    final generation = _generation;
    final exampleGeneration = ++_exampleGeneration;
    final word = _cards[_index % _cards.length];
    setState(() {
      _examples = [];
      _examplesFailed = false;
      _examplesLoading = true;
    });
    try {
      final examples = await _repo.examples(word.conceptId);
      if (_current(generation) && exampleGeneration == _exampleGeneration) {
        setState(() {
          _examples = examples;
          _examplesLoading = false;
        });
      }
    } catch (_) {
      if (_current(generation) && exampleGeneration == _exampleGeneration) {
        setState(() {
          _examplesFailed = true;
          _examplesLoading = false;
        });
      }
    }
  }

  Future<void> _start(int generation) async {
    final scope = _scope;
    try {
      final pending = await _pending.read(scope);
      if (!_current(generation)) return;
      if (pending != null) {
        setState(() {
          _submission = pending;
          _sessionId = pending.sessionId;
          _loading = false;
        });
        await _submitPending();
        return;
      }
      await _repo.preview(_group, _type);
      if (!_current(generation)) return;
      final start = await _repo.start(
        _group,
        _type,
        conceptIds: widget.conceptIds,
      );
      if (!_current(generation)) return;
      if (start.sessionId == _lastCompleted) {
        throw const FormatException('Repeated completed review batch');
      }
      _sessionId = start.sessionId;
      await _advance(generation);
    } catch (error) {
      if (_current(generation)) {
        setState(() {
          _loading = false;
          _empty =
              error is AppFailure &&
              learningSessionErrorCode(error) == 'quick_review_empty';
          _failed = !_empty;
        });
      }
    }
  }

  Future<void> _advance(int generation) async {
    try {
      final result = await _repo.next(_sessionId!);
      if (!_current(generation)) return;
      if (result.state.status == LearningSessionStatus.completed) {
        if (_lastCompleted == result.state.sessionId) {
          throw const FormatException('Repeated completed review batch');
        }
        _lastCompleted = result.state.sessionId;
        _completed += result.state.completedCount;
        if (_configured) {
          setState(() {
            _loading = false;
            _empty = true;
            _feedback = null;
            _submission = null;
          });
        } else {
          await _start(generation);
        }
        return;
      }
      if (result.state.status != LearningSessionStatus.active) {
        throw const FormatException('Review not ready');
      }
      setState(() {
        _next = result.state;
        _context = result.context;
        _feedback = null;
        _submission = null;
        _selected = null;
        _answer.clear();
        _loading = false;
        _failed = false;
      });
    } catch (_) {
      if (_current(generation)) {
        setState(() {
          _loading = false;
          _failed = true;
        });
      }
    }
  }

  Future<void> _submit() async {
    if (_busy || _submission != null || _next?.currentActivity == null) return;
    final activity = _next!.currentActivity!;
    final ActivityAnswer answer;
    if (activity is McqActivity && _selected != null) {
      answer = McqActivityAnswer(_selected!);
    } else if (activity is ClozeActivity && _answer.text.trim().isNotEmpty) {
      answer = TextActivityAnswer(_answer.text.trim());
    } else {
      return;
    }
    final generation = _generation;
    setState(() => _busy = true);
    try {
      final pending = await _pending.prepare(
        _scope,
        _sessionId!,
        activity.sessionActivityId,
        answer,
      );
      if (!_current(generation)) return;
      _submission = pending;
      await _submitPending();
    } catch (_) {
      if (_current(generation)) setState(() => _failed = true);
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  Future<void> _submitPending() async {
    if (_submission == null) return;
    final generation = _generation;
    final pending = _submission!;
    final scope = _scope;
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      final feedback = await _repo.submit(scope, pending);
      if (_current(generation)) {
        setState(() {
          _feedback = feedback;
          _submission = null;
        });
      }
    } on AppFailure catch (error) {
      if (!_current(generation)) return;
      if (ApiQuickReviewRepository.isFinished(error)) {
        _submission = null;
        await _advance(generation);
      } else {
        setState(() => _failed = true);
      }
    } catch (_) {
      if (_current(generation)) setState(() => _failed = true);
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  Future<void> _skip() async {
    if (_busy || _submission != null) return;
    final generation = _generation;
    setState(() => _busy = true);
    try {
      await _repo.skip(_sessionId!, _next!.currentActivity!.sessionActivityId);
      if (!_current(generation)) return;
      await _advance(generation);
      if (_showSkips) await _loadSkips();
    } catch (_) {
      if (_current(generation)) setState(() => _failed = true);
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  Future<void> _loadSkips() async {
    final generation = _generation;
    try {
      final skips = await _repo.skips();
      if (_current(generation)) {
        setState(() {
          _skips = skips;
          _skipsFailed = false;
        });
      }
    } catch (_) {
      if (_current(generation)) setState(() => _skipsFailed = true);
    }
  }

  Future<void> _restore(String id) async {
    if (_busy) return;
    final generation = _generation;
    setState(() => _busy = true);
    try {
      await _repo.restore(id);
      if (!_current(generation)) return;
      await _loadSkips();
      if (_mode == 'familiarize') await _loadCards(generation);
    } catch (_) {
      if (_current(generation)) setState(() => _skipsFailed = true);
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => _build(context);
  Widget _button(String key, String label, VoidCallback? action) =>
      OutlinedButton(
        key: Key(key),
        onPressed: action,
        child: Text(label, textAlign: TextAlign.center),
      );
  Widget _build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return Scaffold(
      backgroundColor: context.appTheme.bg,
      appBar: AppBar(title: Text(s.t('Quick review'))),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 120),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 600),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_profileFailed) ...[
                    Text(s.t('Notebooks could not be loaded.')),
                    _button('profile-retry', s.t('Retry'), _loadProfile),
                  ] else if (_profile == null)
                    Text(s.t('Loading your cards…'))
                  else ...[
                    _button(
                      'grammar-review-open',
                      s.t('Grammar review'),
                      _busy
                          ? null
                          : () => context.go(
                              Uri(
                                path: AppRoutes.review,
                                queryParameters: {
                                  'mode': 'grammar',
                                  'group_id': ?_group,
                                  'question_type': _type,
                                },
                              ).toString(),
                            ),
                    ),
                    const SizedBox(height: 16),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        ChoiceChip(
                          key: const Key('mode-familiarize'),
                          label: Text(s.t('Familiarize')),
                          selected: _mode == 'familiarize',
                          onSelected: _busy || _configured
                              ? null
                              : (_) {
                                  _mode = 'familiarize';
                                  _reload();
                                },
                        ),
                        ChoiceChip(
                          key: const Key('mode-review'),
                          label: Text(s.t('Review')),
                          selected: _mode == 'review',
                          onSelected: _busy || _configured
                              ? null
                              : (_) {
                                  _mode = 'review';
                                  _reload();
                                },
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    DropdownButtonFormField<String>(
                      key: Key('notebook-filter'),
                      initialValue: _group ?? '',
                      isExpanded: true,
                      decoration: InputDecoration(labelText: s.t('Notebook')),
                      items: [
                        DropdownMenuItem(
                          value: '',
                          child: Text(s.t('All words')),
                        ),
                        for (final n in _notebooks)
                          DropdownMenuItem(value: n.id, child: Text(n.name)),
                        if (_group != null &&
                            !_notebooks.any((n) => n.id == _group))
                          DropdownMenuItem(
                            value: _group,
                            child: Text(s.t('Notebook')),
                          ),
                      ],
                      onChanged: _busy || _configured
                          ? null
                          : (value) {
                              _group = value == '' ? null : value;
                              _reload();
                            },
                    ),
                    if (_notebooksFailed) ...[
                      Text(s.t('Notebooks could not be loaded.')),
                      _button(
                        'notebooks-retry',
                        s.t('Retry notebooks'),
                        _loadNotebooks,
                      ),
                    ],
                    if (_mode == 'review') ...[
                      const SizedBox(height: 16),
                      DropdownButtonFormField<String>(
                        key: const Key('question-type'),
                        initialValue: _type,
                        isExpanded: true,
                        decoration: InputDecoration(
                          labelText: s.t('Question type'),
                        ),
                        items: [
                          DropdownMenuItem(
                            value: 'mcq',
                            child: Text(s.t('Choose an answer')),
                          ),
                          DropdownMenuItem(
                            value: 'cloze',
                            child: Text(s.t('Fill in the blank')),
                          ),
                        ],
                        onChanged: _busy || _configured
                            ? null
                            : (value) {
                                _type = value!;
                                _reload();
                              },
                      ),
                      if (_type == 'cloze' &&
                          _profile!.learningLanguageCode!.startsWith('zh'))
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 12),
                          child: Text(
                            s.t(
                              'Chinese: type Chinese characters, not pinyin.',
                            ),
                          ),
                        ),
                    ],
                    const SizedBox(height: 20),
                    if (_loading)
                      const Center(child: CircularProgressIndicator())
                    else if (_mode == 'familiarize')
                      _familiarize(s)
                    else
                      _review(s),
                    const SizedBox(height: 20),
                    _button(
                      'skips-toggle',
                      s.t('Out of Quick review'),
                      _busy
                          ? null
                          : () {
                              setState(() => _showSkips = !_showSkips);
                              if (_showSkips) _loadSkips();
                            },
                    ),
                    if (_showSkips) ...[
                      if (_skipsFailed) ...[
                        Text(s.t('Your review words could not be loaded.')),
                        _button('skips-retry', s.t('Retry'), _loadSkips),
                      ],
                      for (final entry
                          in _skips?.words.entries ??
                              <MapEntry<String, String>>[])
                        _button(
                          'restore-${entry.key}',
                          s.t('Add {word} back to Quick review', {
                            'word': entry.value,
                          }),
                          _busy ? null : () => _restore(entry.key),
                        ),
                    ],
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _familiarize(ReviewStrings s) {
    if (_failed) {
      return Column(
        children: [
          Text(
            _wrongNotebook
                ? s.t('Notebook could not be loaded for this language.')
                : s.t('Your review words could not be loaded.'),
          ),
          _button('cards-retry', s.t('Retry'), _reload),
        ],
      );
    }
    if (_cards.isEmpty) {
      return Text(
        s.t('No due or new words to browse. Save words to see them here.'),
      );
    }
    final position = _index % _cards.length;
    final word = _cards[position];
    final showWord = _flipped == _meaningFirst;
    final example = _examples.isEmpty ? null : _examples.first;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          s.t(
            'Flip to explore. This does not change your review schedule or word stages.',
          ),
        ),
        const SizedBox(height: 12),
        Text(
          '${position + 1} / ${_cards.length}',
          semanticsLabel:
              '${s.t('Card')} ${position + 1} ${s.t('of')} ${_cards.length}',
        ),
        _button(
          'card-direction',
          _meaningFirst ? s.t('Word first') : s.t('Meaning first'),
          () {
            setState(() {
              _meaningFirst = !_meaningFirst;
              _flipped = false;
            });
          },
        ),
        Semantics(
          label: s.t('Flip card'),
          button: true,
          toggled: _flipped,
          child: TextButton(
            key: const Key('flip-card'),
            onPressed: () => setState(() => _flipped = !_flipped),
            child: AppCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(showWord ? s.t('Word') : s.t('Meaning')),
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 24),
                    child: Text(
                      showWord
                          ? word.text
                          : word.gloss ?? s.t('Meaning not available.'),
                      style: Theme.of(context).textTheme.headlineMedium,
                      textAlign: TextAlign.center,
                    ),
                  ),
                  if (!showWord) ...[
                    Text(
                      example?.text ??
                          (_examplesLoading
                              ? s.t('Loading example…')
                              : _examplesFailed
                              ? s.t('Example could not be loaded.')
                              : s.t('No saved example available.')),
                    ),
                    if (example?.translation != null)
                      Text(example!.translation!),
                  ],
                  const SizedBox(height: 12),
                  Text(s.t('Click or press Space to flip')),
                ],
              ),
            ),
          ),
        ),
        if (!showWord && _examplesFailed)
          _button('example-retry', s.t('Retry example'), _loadExample),
        if (!showWord && example != null)
          Text(
            example.aiGenerated
                ? s.t('Example written by AI')
                : '${s.t('Source:')} ${example.sourceName ?? example.sourceKind}${example.licenseName == null ? '' : ', ${example.licenseName}'}${example.author == null ? '' : ', ${example.author}'}',
          ),
        const SizedBox(height: 12),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          alignment: WrapAlignment.spaceBetween,
          children: [
            _button(
              'card-previous',
              s.t('Previous card'),
              _index == 0
                  ? null
                  : () {
                      setState(() {
                        _index--;
                        _flipped = false;
                      });
                      _loadExample();
                    },
            ),
            _button('card-next', s.t('Next card'), () {
              setState(() {
                _index++;
                _flipped = false;
              });
              _loadExample();
            }),
          ],
        ),
      ],
    );
  }

  Widget _review(ReviewStrings s) {
    if (_empty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            _completed > 0
                ? s.t('Quick review done')
                : s.t(
                    'Nothing to review right now. Save words while you watch to practise them here.',
                  ),
          ),
          Text(
            s.t(
              'Your answers set when each word comes back. Practice only: they do not change any score.',
            ),
          ),
          if (widget.thenCloze && _type == 'mcq')
            _button(
              'review-continue-cloze',
              s.t('Continue with Fill in the blank'),
              _busy ? null : _continueWithCloze,
            ),
        ],
      );
    }
    if (_feedback != null) {
      return AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              _feedback!.correct == true ? s.t('Correct') : s.t('Not quite'),
              style: Theme.of(context).textTheme.titleLarge,
            ),
            if (_feedback!.feedbackText != null)
              Text(
                _feedback!.feedbackText == 'Correct.'
                    ? s.t('Correct.')
                    : _feedback!.feedbackText == 'Not quite.'
                    ? s.t('Not quite.')
                    : _feedback!.feedbackText!,
              ),
            _button(
              'review-continue',
              s.t('Continue'),
              _busy
                  ? null
                  : () {
                      setState(() => _loading = true);
                      _advance(_generation);
                    },
            ),
          ],
        ),
      );
    }
    if (_submission != null) {
      return Column(
        children: [
          Text(
            s.t(
              'We could not confirm your answer was received. Your original submission is saved locally. Retry submission to reconcile it safely; do not enter a replacement answer.',
            ),
          ),
          _button(
            'answer-retry',
            _busy ? s.t('Submitting your answer…') : s.t('Retry submission'),
            _busy ? null : _submitPending,
          ),
        ],
      );
    }
    if (_failed) {
      return Column(
        children: [
          Text(s.t('Loading the next activity failed. You can safely retry.')),
          _button(
            'review-retry',
            s.t('Retry'),
            _sessionId == null
                ? _reload
                : () {
                    setState(() => _loading = true);
                    _advance(_generation);
                  },
          ),
        ],
      );
    }
    final activity = _next?.currentActivity;
    if (activity is! McqActivity && activity is! ClozeActivity) {
      return Column(
        children: [
          Text(s.t('This activity could not be prepared. You can retry.')),
          _button('review-retry', s.t('Continue'), () {
            setState(() => _loading = true);
            _advance(_generation);
          }),
        ],
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          '${_completed + (_next?.completedCount ?? 0)} ${s.t('cards completed')}',
        ),
        const SizedBox(height: 12),
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (activity is McqActivity) ...[
                Text(
                  activity.question,
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                for (var i = 0; i < activity.options.length; i++)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: OutlinedButton(
                      key: Key('option-$i'),
                      onPressed: _busy
                          ? null
                          : () => setState(() => _selected = i),
                      style: OutlinedButton.styleFrom(
                        backgroundColor: _selected == i
                            ? context.appTheme.primaryContainer
                            : null,
                      ),
                      child: Text(
                        activity.options[i],
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ),
              ],
              if (activity is ClozeActivity) ...[
                Text(
                  activity.clozeText,
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 16),
                TextField(
                  key: const Key('cloze-answer'),
                  controller: _answer,
                  enabled: !_busy,
                  decoration: InputDecoration(
                    labelText: s.t('Your answer for the blank'),
                  ),
                  onChanged: (_) => setState(() {}),
                  onSubmitted: (_) => _submit(),
                ),
              ],
              const SizedBox(height: 16),
              FilledButton(
                key: const Key('answer-submit'),
                style: FilledButton.styleFrom(
                  backgroundColor: context.appTheme.primaryHover,
                  foregroundColor: context.appTheme.onPrimary,
                ),
                onPressed:
                    _busy ||
                        (activity is McqActivity
                            ? _selected == null
                            : _answer.text.trim().isEmpty)
                    ? null
                    : _submit,
                child: Text(
                  _busy ? s.t('Submitting your answer…') : s.t('Check'),
                  style: TextStyle(color: context.appTheme.onPrimary),
                ),
              ),
              if (_context?['kind'] == 'video')
                _button(
                  'review-context',
                  s.t('See context'),
                  () => context.push(
                    '${AppRoutes.libraryWatchPath(_context!['library_item_id'] as String)}?at=${_context!['start_ms']}',
                  ),
                ),
              if (_context?['kind'] == 'example')
                Text(
                  _context?['source_kind'] == 'dictionary'
                      ? s.t('a dictionary example')
                      : _context?['source_kind'] == 'corpus'
                      ? s.t('an example from a sentence collection')
                      : _context?['source_kind'] == 'generated'
                      ? s.t('an example written by AI and checked')
                      : s.t('an example sentence'),
                ),
              _button(
                'review-skip',
                s.t('Remove this word from Quick review'),
                _busy ? null : _skip,
              ),
            ],
          ),
        ),
      ],
    );
  }
}
