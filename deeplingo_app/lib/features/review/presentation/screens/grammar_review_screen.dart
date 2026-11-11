import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../../core/api/api_client.dart';
import '../../../../core/auth/session_manager.dart';
import '../../../../core/l10n/review_strings.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../onboarding/domain/language_selection.dart';
import '../../../onboarding/domain/onboarding_repository.dart';
import '../../data/api_grammar_review_repository.dart';
import '../../domain/grammar_review.dart';
import 'grammar_shelf.dart';

class GrammarReviewScreen extends StatefulWidget {
  const GrammarReviewScreen({
    required this.vocabularyLocation,
    this.onVocabulary,
    super.key,
  });
  final String vocabularyLocation;
  final VoidCallback? onVocabulary;
  @override
  State<GrammarReviewScreen> createState() => _GrammarReviewScreenState();
}

class _GrammarReviewScreenState extends State<GrammarReviewScreen> {
  late final SessionManager _session;
  late final ApiGrammarReviewRepository _repository;
  String? _principal;
  LearnerLanguageProfile? _profile;
  GrammarCatalog? _catalog;
  GrammarCatalog? _batch;
  GrammarAnswer? _pending;
  GrammarGrade? _grade;
  GrammarConflict? _conflict;
  String? _level;
  String? _topic;
  String? _point;
  String? _choice;
  int _index = 0;
  int _generation = 0;
  bool _loading = true;
  bool _starting = false;
  bool _busy = false;
  bool _catalogFailed = false;
  bool _startFailed = false;
  bool _answerFailed = false;
  GrammarQuestion? get _question =>
      _batch == null || _index >= _batch!.questions.length
      ? null
      : _batch!.questions[_index];
  bool _current(int generation) =>
      mounted &&
      generation == _generation &&
      _principal == _session.principalId &&
      _session.status == SessionStatus.authenticated;

  @override
  void initState() {
    super.initState();
    _session = context.read<SessionManager>();
    _principal = _session.principalId;
    _repository = ApiGrammarReviewRepository(context.read<ApiClient>());
    _session.addListener(_authChanged);
    _load();
  }

  @override
  void dispose() {
    _session.removeListener(_authChanged);
    super.dispose();
  }

  void _authChanged() {
    if (_principal == _session.principalId &&
        _session.status == SessionStatus.authenticated) {
      return;
    }
    _generation++;
    setState(() {
      _principal = _session.principalId;
      _profile = null;
      _catalog = null;
      _batch = null;
      _pending = null;
      _grade = null;
      _level = null;
      _topic = null;
      _point = null;
      _choice = null;
      _conflict = null;
      _index = 0;
      _loading = true;
      _starting = false;
      _busy = false;
      _catalogFailed = false;
      _startFailed = false;
      _answerFailed = false;
    });
    if (_session.status == SessionStatus.authenticated) _load();
  }

  void _checkProfile(GrammarCatalog catalog) {
    if (catalog.language != _profile!.learningLanguageCode ||
        catalog.supportLanguage != _profile!.supportLanguageCode) {
      throw const FormatException('Grammar profile changed');
    }
  }

  Future<void> _load() async {
    final generation = ++_generation;
    setState(() {
      _loading = true;
      _catalogFailed = false;
      _batch = null;
      _pending = null;
      _grade = null;
      _choice = null;
      _conflict = null;
      _answerFailed = false;
      _startFailed = false;
    });
    try {
      final profile =
          _profile ?? await context.read<OnboardingRepository>().loadProfile();
      if (!_current(generation)) return;
      if (!profile.isComplete ||
          profile.learningLanguageCode == null ||
          profile.supportLanguageCode == null) {
        throw const FormatException('Incomplete grammar profile');
      }
      setState(() => _profile = profile);
      final catalog = await _repository.catalog(
        level: widget.onVocabulary == null ? null : _level,
      );
      if (!_current(generation)) return;
      _checkProfile(catalog);
      setState(() {
        _catalog = catalog;
        _loading = false;
        if (!catalog.levels.contains(_level)) {
          _level = catalog.levels.firstOrNull;
        }
        if (!catalog.topics.any((t) => t.key == _topic)) {
          _topic = null;
          _point = null;
        }
        if (!catalog.points.any((p) => p.key == _point)) _point = null;
      });
    } catch (_) {
      if (_current(generation)) {
        setState(() {
          _loading = false;
          _catalogFailed = true;
        });
      }
    }
  }

  Future<void> _start() async {
    if (_starting || _busy || _catalog?.available != true || _level == null) {
      return;
    }
    final generation = ++_generation;
    setState(() {
      _starting = true;
      _startFailed = false;
    });
    try {
      final batch = await _repository.catalog(
        level: _level,
        topicKey: _topic,
        grammarKey: _point,
      );
      if (!_current(generation)) return;
      _checkProfile(batch);
      setState(() {
        _batch = batch.available ? batch : null;
        if (!batch.available) _catalog = batch;
        _index = 0;
        _choice = null;
        _pending = null;
        _grade = null;
        _conflict = null;
        _answerFailed = false;
      });
    } catch (_) {
      if (_current(generation)) setState(() => _startFailed = true);
    } finally {
      if (_current(generation)) setState(() => _starting = false);
    }
  }

  Future<void> _submit() async {
    final question = _question;
    if (_busy ||
        _grade != null ||
        _conflict != null ||
        question == null ||
        _choice == null ||
        _batch?.available != true) {
      return;
    }
    final generation = _generation;
    _pending ??= GrammarAnswer.prepare(question, _choice!, _batch!.bankHash!);
    final pending = _pending!;
    setState(() {
      _busy = true;
      _answerFailed = false;
    });
    try {
      final grade = await _repository.answer(pending, question);
      if (!_current(generation)) return;
      setState(() => _grade = grade);
      await _refreshSummary(generation);
    } on GrammarAnswerConflict catch (error) {
      if (_current(generation)) setState(() => _conflict = error.kind);
    } catch (_) {
      if (_current(generation)) setState(() => _answerFailed = true);
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  Future<void> _refreshSummary(int generation) async {
    try {
      final catalog = await _repository.catalog(
        level: widget.onVocabulary == null ? null : _level,
      );
      if (!_current(generation)) return;
      _checkProfile(catalog);
      setState(() {
        _catalog = catalog;
        _catalogFailed = false;
      });
    } catch (_) {
      if (_current(generation)) setState(() => _catalogFailed = true);
    }
  }

  void _next() {
    if (_busy || _grade == null) return;
    setState(() {
      _index++;
      _choice = null;
      _pending = null;
      _grade = null;
      _conflict = null;
      _answerFailed = false;
    });
  }

  @override
  Widget build(BuildContext context) => _build(context);
  Widget _button(String key, String text, VoidCallback? action) =>
      OutlinedButton(
        key: Key(key),
        onPressed: action,
        child: Text(text, textAlign: TextAlign.center),
      );
  Widget _primary(String key, String text, VoidCallback? action) =>
      FilledButton(
        key: Key(key),
        onPressed: action,
        style: FilledButton.styleFrom(
          backgroundColor: context.appTheme.primary,
          foregroundColor: context.appTheme.onPrimary,
        ),
        child: Text(
          text,
          textAlign: TextAlign.center,
          style: TextStyle(color: context.appTheme.onPrimary),
        ),
      );
  Widget _build(BuildContext context) {
    final s = ReviewStrings.of(context);
    final question = _question;
    final unavailable =
        _catalog != null &&
        (!_catalog!.available || _profile?.supportLanguageCode != 'vi');
    return Scaffold(
      backgroundColor: context.appTheme.bg,
      appBar: widget.onVocabulary == null
          ? AppBar(title: Text(s.t('Grammar review')))
          : null,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 120),
          child: Center(
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxWidth: widget.onVocabulary == null ? 600 : 960,
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _button(
                    'grammar-vocabulary',
                    s.t('Vocabulary review'),
                    _busy
                        ? null
                        : widget.onVocabulary ??
                              () => context.go(widget.vocabularyLocation),
                  ),
                  const SizedBox(height: 16),
                  Text(
                    s.t(
                      'Right and wrong answers are saved separately for each grammar point.',
                    ),
                  ),
                  const SizedBox(height: 16),
                  if (_loading)
                    Text(s.t('Loading…'))
                  else if (_catalogFailed && _batch == null) ...[
                    Text(s.t('The practice could not be loaded.')),
                    _button('grammar-retry', s.t('Retry'), _load),
                  ] else if (unavailable)
                    Text(s.t('Content for your language is being prepared.'))
                  else if (_batch == null &&
                      _catalog != null &&
                      widget.onVocabulary != null)
                    GrammarShelf(
                      catalog: _catalog!,
                      level: _level,
                      busy: _starting,
                      failed: _startFailed,
                      onLevel: (level) {
                        setState(() {
                          _level = level;
                          _point = null;
                          _topic = null;
                        });
                        _load();
                      },
                      onPractise: (point) {
                        setState(() {
                          _point = point?.key;
                          _topic = null;
                        });
                        _start();
                      },
                    )
                  else if (_batch == null && _catalog != null) ...[
                    DropdownButtonFormField<String>(
                      key: const Key('grammar-level'),
                      initialValue: _level,
                      isExpanded: true,
                      decoration: InputDecoration(labelText: s.t('Level')),
                      items: [
                        for (final level in _catalog!.levels)
                          DropdownMenuItem(value: level, child: Text(level)),
                      ],
                      onChanged: _starting
                          ? null
                          : (value) => setState(() => _level = value),
                    ),
                    const SizedBox(height: 16),
                    DropdownButtonFormField<String>(
                      key: const Key('grammar-topic'),
                      initialValue: _topic ?? '',
                      isExpanded: true,
                      decoration: InputDecoration(
                        labelText: s.t('Grammar group'),
                      ),
                      items: [
                        DropdownMenuItem(
                          value: '',
                          child: Text(s.t('All groups')),
                        ),
                        for (final topic in _catalog!.topics)
                          DropdownMenuItem(
                            value: topic.key,
                            child: Text(topic.title),
                          ),
                      ],
                      onChanged: _starting
                          ? null
                          : (value) => setState(() {
                              _topic = value == '' ? null : value;
                              _point = null;
                            }),
                    ),
                    const SizedBox(height: 16),
                    KeyedSubtree(
                      key: ValueKey(_topic),
                      child: DropdownButtonFormField<String>(
                        key: const Key('grammar-point'),
                        initialValue: _point ?? '',
                        isExpanded: true,
                        decoration: InputDecoration(
                          labelText: s.t('Grammar point'),
                        ),
                        items: [
                          DropdownMenuItem(
                            value: '',
                            child: Text(s.t('All points')),
                          ),
                          for (final point in _catalog!.points.where(
                            (p) => _topic == null || p.topicKey == _topic,
                          ))
                            DropdownMenuItem(
                              value: point.key,
                              child: Text(point.title),
                            ),
                        ],
                        onChanged: _starting
                            ? null
                            : (value) => setState(
                                () => _point = value == '' ? null : value,
                              ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    _primary(
                      'grammar-start',
                      s.t('Start'),
                      _starting ? null : _start,
                    ),
                    if (_startFailed)
                      Text(
                        s.t(
                          'The questions could not be loaded. Please try again.',
                        ),
                      ),
                    for (final point in _catalog!.points)
                      Padding(
                        padding: const EdgeInsets.only(top: 12),
                        child: Text(
                          s.t('{title}: {correct} correct, {wrong} wrong', {
                            'title': point.title,
                            'correct': point.correctCount,
                            'wrong': point.incorrectCount,
                          }),
                        ),
                      ),
                  ] else if (_batch != null && question == null) ...[
                    Text(s.t('Practice round complete.')),
                    _button(
                      'grammar-another-set',
                      s.t('Choose another set'),
                      _load,
                    ),
                  ] else if (question != null)
                    AppCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            s.t('Question {n}/{total}', {
                              'n': _index + 1,
                              'total': _batch!.questions.length,
                            }),
                          ),
                          const SizedBox(height: 12),
                          Text(
                            question.prompt,
                            style: Theme.of(context).textTheme.titleLarge,
                          ),
                          const SizedBox(height: 12),
                          Text(s.t('Choose an answer')),
                          for (final option in question.options)
                            Padding(
                              padding: const EdgeInsets.only(top: 8),
                              child: Semantics(
                                selected: _choice == option.id,
                                child: OutlinedButton(
                                  key: Key('grammar-option-${option.id}'),
                                  onPressed:
                                      _busy ||
                                          _pending != null ||
                                          _grade != null
                                      ? null
                                      : () =>
                                            setState(() => _choice = option.id),
                                  style: OutlinedButton.styleFrom(
                                    backgroundColor: _choice == option.id
                                        ? context.appTheme.primaryContainer
                                        : null,
                                  ),
                                  child: Text(
                                    option.text,
                                    textAlign: TextAlign.center,
                                  ),
                                ),
                              ),
                            ),
                          const SizedBox(height: 16),
                          if (_grade == null)
                            _primary(
                              'grammar-check',
                              s.t('Check'),
                              _choice == null || _busy || _conflict != null
                                  ? null
                                  : _submit,
                            ),
                          if (_busy) Text(s.t('Submitting your answer…')),
                          if (_answerFailed)
                            Text(
                              s.t(
                                'The result was not received. Press Check to send it again.',
                              ),
                            ),
                          if (_conflict == GrammarConflict.attempt)
                            Text(
                              s.t(
                                'The original submission conflicts with the stored response. It has not been replaced.',
                              ),
                            ),
                          if (_conflict == GrammarConflict.bank)
                            Text(
                              s.t(
                                'Your review selection changed. Restart to continue.',
                              ),
                            ),
                          if (_grade != null) ...[
                            Text(
                              _grade!.isCorrect
                                  ? s.t('Correct')
                                  : s.t('Not quite'),
                              style: Theme.of(context).textTheme.titleLarge,
                            ),
                            Text(
                              s.t('Answer: {answer}', {
                                'answer': question.options
                                    .firstWhere(
                                      (o) => o.id == _grade!.correctOptionId,
                                    )
                                    .text,
                              }),
                            ),
                            Text(_grade!.explanation),
                            _primary(
                              'grammar-next',
                              s.t('Next question'),
                              _busy ? null : _next,
                            ),
                          ],
                          _button(
                            'grammar-another-set',
                            s.t('Choose another set'),
                            _busy ? null : _load,
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
