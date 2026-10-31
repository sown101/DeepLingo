import '../../companion/domain/companion_models.dart';

import 'dart:async';

import 'package:flutter/material.dart';

import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/auth/session_manager.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_card.dart';
import '../../../design_system/components/app_tab_bar.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../library/domain/library_models.dart';
import '../../library/domain/library_repository.dart';
import '../../onboarding/domain/onboarding_repository.dart';
import '../domain/learning_progress.dart';

class ProgressScreen extends StatefulWidget {
  const ProgressScreen({super.key, this.languageCode, this.libraryItemId});
  final String? languageCode;
  final String? libraryItemId;

  @override
  State<ProgressScreen> createState() => _ProgressScreenState();
}

class _ProgressScreenState extends State<ProgressScreen>
    with RevalidateWhenVisible {
  SessionManager? _session;
  String? _principal;
  String? _profileLanguage;
  String? _language;
  String? _video;
  List<ProgressWord>? _words;
  List<LibraryVideoSummary>? _videos;
  List<SpeakingHistoryItem>? _history;
  String? _nextCursor;
  bool _profileLoading = true;
  bool _profileError = false;
  bool _wordsLoading = false;
  bool _wordsError = false;
  bool _historyLoading = false;
  bool _historyError = false;
  bool _olderLoading = false;
  bool _olderError = false;
  bool _videosError = false;
  bool _visible = true;
  int _shownWords = 8;
  int _generation = 0;
  int _wordRequest = 0;
  int _historyRequest = 0;
  int _videoRequest = 0;
  int _pageCount = 0;
  int _pollCount = 0;
  DateTime _started = DateTime.now();
  Timer? _poll;

  ReviewStrings get s => ReviewStrings.of(context);

  LearningProgressRepository get _repository =>
      context.read<LearningProgressRepository>();
  bool get _validVideo => _video == null || progressUuid.hasMatch(_video!);

  @override
  void initState() {
    super.initState();
    _session = context.read<SessionManager?>();
    _principal = _session?.principalId;
    _session?.addListener(_authChanged);
    _loadProfile();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _visible = TickerMode.valuesOf(context).enabled;
    if (!_visible) {
      _poll?.cancel();
    } else {
      _schedulePoll();
    }
  }

  @override
  void didUpdateWidget(ProgressScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_profileLoading &&
        !_profileError &&
        (widget.languageCode != oldWidget.languageCode ||
            widget.libraryItemId != oldWidget.libraryItemId)) {
      _select(
        _supported(widget.languageCode)
            ? widget.languageCode
            : _profileLanguage,
        widget.libraryItemId,
      );
    }
  }

  void _authChanged() {
    final session = _session;
    if (session == null || session.status == SessionStatus.restoring) return;
    if (session.principalId == _principal &&
        session.status != SessionStatus.unauthenticated) {
      return;
    }
    _principal = session.principalId;
    _generation++;
    _wordRequest++;
    _videoRequest++;
    _poll?.cancel();
    setState(() {
      _language = null;
      _profileLanguage = null;
      _words = null;
      _videos = null;
      _history = null;
      _nextCursor = null;
      _profileLoading = session.status == SessionStatus.authenticated;
      _profileError = false;
    });
    if (session.status == SessionStatus.authenticated) _loadProfile();
  }

  Future<void> _loadProfile() async {
    final generation = _generation;
    setState(() {
      _profileLoading = true;
      _profileError = false;
    });
    try {
      final profile = await context.read<OnboardingRepository>().loadProfile();
      if (!mounted || generation != _generation) return;
      _profileLanguage = _supported(profile.learningLanguageCode)
          ? profile.learningLanguageCode
          : null;
      setState(() => _profileLoading = false);
      _select(
        _supported(widget.languageCode)
            ? widget.languageCode
            : _profileLanguage,
        widget.libraryItemId,
      );
      _loadVideos();
    } catch (_) {
      if (!mounted || generation != _generation) return;
      setState(() {
        _profileLoading = false;
        _profileError = true;
      });
    }
  }

  void _select(String? language, String? video) {
    if (language == _language && video == _video && _words != null) return;
    final changedLanguage = language != _language;
    _generation++;
    _poll?.cancel();
    setState(() {
      _language = language;
      _video = video;
      if (changedLanguage) {
        _words = null;
        _wordsError = false;
        _wordsLoading = false;
      }
      _history = null;
      _nextCursor = null;
      _historyError = false;
      _historyLoading = false;
      _olderError = false;
      _olderLoading = false;
      _pageCount = 0;
      _pollCount = 0;
      _shownWords = 8;
      _started = DateTime.now();
    });
    if (language != null) {
      if (changedLanguage || (_words == null && !_wordsLoading)) _loadWords();
      if (_validVideo) _loadHistory();
    }
  }

  void _writeSelection(String language, String? video) {
    context.go(
      Uri(
        path: AppRoutes.progress,
        queryParameters: {'language': language, 'video': ?video},
      ).toString(),
    );
  }

  Future<void> _loadWords() async {
    final language = _language;
    if (language == null) return;
    final request = ++_wordRequest;
    setState(() => _wordsLoading = true);
    try {
      final words = await _repository.loadWords(language);
      if (!mounted || language != _language || request != _wordRequest) return;
      setState(() {
        _words = words;
        _wordsLoading = false;
        _wordsError = false;
      });
    } catch (_) {
      if (!mounted || language != _language || request != _wordRequest) return;
      setState(() {
        _wordsLoading = false;
        _wordsError = true;
      });
    }
  }

  Future<void> _loadVideos() async {
    final principal = _principal;
    final request = ++_videoRequest;
    try {
      final videos = await context.read<LibraryRepository>().loadLibrary();
      if (!mounted || principal != _principal || request != _videoRequest) {
        return;
      }
      setState(() {
        _videos = videos;
        _videosError = false;
      });
    } catch (_) {
      if (!mounted || principal != _principal || request != _videoRequest) {
        return;
      }
      setState(() => _videosError = true);
    }
  }

  Future<void> _loadHistory({bool older = false}) async {
    final language = _language;
    if (language == null ||
        !_validVideo ||
        _historyLoading ||
        _olderLoading ||
        (older && _nextCursor == null)) {
      return;
    }
    final generation = _generation;
    final request = ++_historyRequest;
    final previousPending = (_history ?? <SpeakingHistoryItem>[])
        .where((item) => item.pending)
        .map((item) => item.sessionId)
        .toSet();
    final cursor = older ? _nextCursor : null;
    _poll?.cancel();
    setState(() {
      if (older) {
        _olderLoading = true;
        _olderError = false;
      } else {
        _historyLoading = true;
      }
    });
    try {
      final page = await _repository.loadSpeakingHistory(
        language,
        libraryItemId: _video,
        cursor: cursor,
      );
      if (!mounted || generation != _generation || request != _historyRequest) {
        return;
      }
      final seen = <String>{};
      final sessions = <SpeakingHistoryItem>[
        if (older) ...?_history,
        ...page.sessions,
      ].where((item) => seen.add(item.sessionId)).toList();
      setState(() {
        _history = sessions;
        _nextCursor = page.nextCursor;
        _historyLoading = false;
        _olderLoading = false;
        if (!older) _historyError = false;
        _olderError = false;
        _pageCount = older ? _pageCount + 1 : 1;
      });
      if (page.sessions.any(
        (item) =>
            item.status == 'completed' &&
            previousPending.contains(item.sessionId),
      )) {
        // The server owns every rung. Completed analysis only causes a fresh read.
        _loadWords();
      }
    } catch (_) {
      if (!mounted || generation != _generation || request != _historyRequest) {
        return;
      }
      setState(() {
        if (older) {
          _olderLoading = false;
          _olderError = true;
        } else {
          _historyLoading = false;
          _historyError = true;
        }
      });
    }
    _schedulePoll();
  }

  void _schedulePoll() {
    _poll?.cancel();
    if (!mounted ||
        !_visible ||
        _historyLoading ||
        _olderLoading ||
        _pageCount != 1 ||
        _pollCount >= 300 ||
        DateTime.now().difference(_started) >= const Duration(minutes: 15) ||
        !(_history?.any((item) => item.pending) ?? false)) {
      return;
    }
    _poll = Timer(const Duration(seconds: 3), () {
      _pollCount++;
      _loadHistory();
    });
  }

  @override
  void revalidate() {
    if (_language != null) _refresh();
  }

  Future<void> _refresh() async {
    await Future.wait([_loadWords(), if (_validVideo) _loadHistory()]);
  }

  @override
  void dispose() {
    _generation++;
    _poll?.cancel();
    _session?.removeListener(_authChanged);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    if (_profileLoading) {
      return Scaffold(
        body: Center(
          child: CircularProgressIndicator(
            semanticsLabel: s.t('Loading learning progress'),
          ),
        ),
      );
    }
    if (_profileError) {
      return Scaffold(
        appBar: AppBar(title: Text(s.t('Learning progress'))),
        body: _notice(
          s.t('Your learning language could not be loaded.'),
          s.t('Retry learning language'),
          _loadProfile,
        ),
      );
    }
    if (_language == null) {
      return Scaffold(
        appBar: AppBar(title: Text(s.t('Learning progress'))),
        body: TextButton(
          onPressed: () => context.go(AppRoutes.onboarding),
          child: Text(s.t('Choose your learning language first')),
        ),
      );
    }
    final progress = _words == null ? null : WordProgress(_words!);
    final videos = (_videos ?? <LibraryVideoSummary>[])
        .where((video) => video.languageCode == _language)
        .toList();
    final byId = {
      for (final video in _videos ?? <LibraryVideoSummary>[])
        video.libraryItemId: video,
    };
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: Text(s.t('Learning progress'))),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: SingleChildScrollView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(s.t('Your word-use stages and speaking updates.')),
              TextButton(
                onPressed: _wordsLoading || _historyLoading || _olderLoading
                    ? null
                    : _refresh,
                child: Text(s.t('Refresh progress')),
              ),
              Text(s.t('Learning language')),
              DropdownButton<String>(
                key: const Key('progress-language'),
                value: _language,
                isExpanded: true,
                items: [
                  DropdownMenuItem(value: 'en', child: Text(s.t('English'))),
                  DropdownMenuItem(value: 'zh', child: Text(s.t('中文'))),
                ],
                onChanged: (value) {
                  if (value != null) _writeSelection(value, null);
                },
              ),
              _card(s.t('Your word stages'), [
                Text(
                  s.t(
                    'A stage records evidence for a word, not an overall language score.',
                  ),
                ),
                if (_wordsError)
                  _notice(
                    _words == null
                        ? s.t('Your word stages could not be loaded.')
                        : s.t(
                            'Word stages could not be refreshed. Loaded stages may be out of date.',
                          ),
                    s.t('Retry word stages'),
                    _loadWords,
                  ),
                if (_wordsLoading && _words == null)
                  Text(s.t('Loading word stages…')),
                if (progress != null) ...[
                  Wrap(
                    spacing: AppSpacing.md,
                    runSpacing: AppSpacing.md,
                    children: [
                      for (var rung = 0; rung < 6; rung++)
                        SizedBox(
                          width: 145,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('R$rung · ${_stage(rung)}'),
                              Text(
                                '${progress.stages[rung]}',
                                key: Key('word-stage-$rung'),
                                style: AppTypography.headlineSmall,
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
                  if (_words!.isEmpty) Text(s.t('No tracked words yet.')),
                  Text(
                    s.t(
                      'Used with a hint records supported use. Used on your own records independent use. These stages do not mark a word known.',
                    ),
                  ),
                ],
              ]),
              _card(s.t('What to practise next'), [
                if (progress == null)
                  Text(
                    s.t(
                      'Practice suggestions appear when your word stages are available.',
                    ),
                  )
                else ...[
                  Text(
                    progress.due.isEmpty
                        ? s.t(
                            'No words are currently due on your review schedule.',
                          )
                        : (progress.due.length == 1
                              ? s.t(
                                  '{n} word is due on your existing review schedule.',
                                  {'n': progress.due.length},
                                )
                              : s.t(
                                  '{n} words are due on your existing review schedule.',
                                  {'n': progress.due.length},
                                )),
                  ),
                  if (progress.due.isNotEmpty)
                    TextButton(
                      onPressed: () => context.go(AppRoutes.review),
                      child: Text(s.t('Start Quick review')),
                    ),
                  Text(
                    s.t(
                      'Saved words below the independent-use stage. Viewing this list keeps your word plan as it is.',
                    ),
                  ),
                  if (progress.toPractise.isEmpty)
                    Text(
                      s.t('No saved active or waiting words below that stage.'),
                    ),
                  for (final word in progress.toPractise.take(_shownWords))
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(word.text),
                      subtitle: Text(
                        [
                          if (word.gloss != null) word.gloss!,
                          'R${word.rung} · ${_stage(word.rung)}',
                        ].join(' · '),
                      ),
                    ),
                  if (progress.toPractise.length > _shownWords)
                    TextButton(
                      onPressed: () => setState(() => _shownWords += 8),
                      child: Text(s.t('Show more practice words')),
                    ),
                  if (progress.toPractise.isNotEmpty)
                    TextButton(
                      onPressed: () => context.push(
                        AppRoutes.agentPath(CompanionEntry.home),
                      ),
                      child: Text(s.t('Speak with the agent')),
                    ),
                ],
                TextButton(
                  onPressed: () => context.push(AppRoutes.myWords),
                  child: Text(s.t('Manage my words')),
                ),
              ]),
              _card(s.t('Speaking history'), [
                Text(
                  s.t(
                    'Confirmed word use from your speaking updates. An empty result does not mean your whole conversation was incorrect.',
                  ),
                ),
                Text(s.t('History for video')),
                DropdownButton<String>(
                  key: const Key('progress-video'),
                  value: _video ?? '',
                  isExpanded: true,
                  items: [
                    DropdownMenuItem(
                      value: '',
                      child: Text(s.t('All conversations')),
                    ),
                    for (final video in videos)
                      DropdownMenuItem(
                        value: video.libraryItemId,
                        child: Text(
                          video.title,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    if (_video != null &&
                        !videos.any((video) => video.libraryItemId == _video))
                      DropdownMenuItem(
                        value: _video,
                        child: Text(s.t('Video unavailable')),
                      ),
                  ],
                  onChanged: (value) {
                    if (value != null) {
                      _writeSelection(_language!, value.isEmpty ? null : value);
                    }
                  },
                ),
                if (_video != null)
                  TextButton(
                    onPressed: () => _writeSelection(_language!, null),
                    child: Text(s.t('Clear video filter')),
                  ),
                Text(
                  s.t(
                    'The video filter applies to history. Word stages above include all your practice in this language.',
                  ),
                ),
                if (_videosError)
                  _notice(
                    s.t(
                      'Video names could not be loaded. Your history is still available.',
                    ),
                    s.t('Retry video names'),
                    _loadVideos,
                  ),
                if (!_validVideo)
                  Text(
                    s.t(
                      'This video filter is not valid. Clear it to see your history.',
                    ),
                  )
                else ...[
                  if (_historyLoading && _history == null)
                    Text(s.t('Loading speaking history…')),
                  if (_historyError)
                    _notice(
                      _history == null
                          ? s.t('Your speaking history could not be loaded.')
                          : s.t(
                              'Speaking updates could not be refreshed. Loaded history may be out of date.',
                            ),
                      s.t('Retry speaking history'),
                      () => _loadHistory(),
                    ),
                  if (_history != null && _history!.isEmpty)
                    Text(s.t('No speaking updates yet for this selection.')),
                  for (final item in _history ?? <SpeakingHistoryItem>[])
                    _historyCard(item, byId[item.libraryItemId]),
                  if (_olderError)
                    Text(
                      s.t(
                        'Older updates could not be loaded. Please try again.',
                      ),
                    ),
                  if (_nextCursor != null)
                    TextButton(
                      onPressed: _historyLoading || _olderLoading
                          ? null
                          : () => _loadHistory(older: true),
                      child: Text(s.t('Load older sessions')),
                    ),
                ],
              ]),
            ],
          ),
        ),
      ),
    );
  }

  String _stage(int rung) => switch (rung) {
    0 => s.t('Seen'),
    1 => s.t('Recognised'),
    2 => s.t('Recalled'),
    3 => s.t('Used with a hint'),
    4 => s.t('Used on your own'),
    5 => s.t('Durable'),
    _ => '',
  };

  Widget _card(String title, List<Widget> children) => Padding(
    padding: const EdgeInsets.only(bottom: AppSpacing.md),
    child: AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: AppTypography.titleMedium),
          const SizedBox(height: AppSpacing.md),
          for (final child in children)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: child,
            ),
        ],
      ),
    ),
  );

  Widget _notice(String message, String retry, VoidCallback action) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Semantics(liveRegion: true, child: Text(message)),
      TextButton(onPressed: action, child: Text(retry)),
    ],
  );

  Widget _historyCard(
    SpeakingHistoryItem item,
    LibraryVideoSummary? video,
  ) => AppCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          video?.title ??
              (item.libraryItemId == null
                  ? s.t('Speaking practice')
                  : s.t('Video unavailable')),
          style: AppTypography.titleSmall,
        ),
        Text(item.occurredAt.toLocal().toString()),
        if (item.pending)
          Text(s.t('Reviewing word use…'))
        else if (item.status == 'completed') ...[
          if (item.events.isEmpty)
            Text(s.t('No reliable word use was confirmed in this session.')),
          for (final event in item.events)
            Text(
              '${event.text} · ${event.kind == 'framed_use' ? s.t('Used with support') : s.t('Used independently')}',
            ),
        ] else
          Text(
            item.status == 'expired'
                ? s.t(
                    'This speaking update expired. You can continue practising.',
                  )
                : s.t(
                    'This speaking update could not be completed. You can continue practising.',
                  ),
          ),
        if (video != null)
          TextButton(
            onPressed: () =>
                context.push(AppRoutes.libraryWatchPath(video.libraryItemId)),
            child: Text(s.t('Watch this video')),
          ),
      ],
    ),
  );
}

bool _supported(String? language) => language == 'en' || language == 'zh';
