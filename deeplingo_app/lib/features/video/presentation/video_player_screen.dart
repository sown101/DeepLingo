import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:scrollable_positioned_list/scrollable_positioned_list.dart';

import '../../../core/ids/uuid.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_icon.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_mascot.dart';
import '../../../design_system/components/app_error_state.dart';
import '../../../design_system/components/app_loading.dart';
import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_radius.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../../core/audio/speech_recorder.dart';
import '../../concept/presentation/concept_sheet.dart';
import '../../speaking/application/segment_player.dart';
import '../../speaking/application/shadowing_cubit.dart';
import '../../speaking/domain/speaking_repository.dart';
import '../../speaking/presentation/shadowing_panel.dart';
import '../application/video_cubit.dart';
import '../application/watch_workspace_cubit.dart';
import '../application/video_media_controller.dart';
import '../data/youtube_video_controller.dart';
import '../domain/video_models.dart';
import '../../../app/router.dart';
import '../../words/domain/words.dart';
import '../domain/grammar_explanation.dart';
import '../domain/video_repository.dart';
import '../domain/workspace.dart';
import 'dictation_panel.dart';
import 'grammar_sheet.dart';
import 'occurrence_text.dart';
import 'region_questions_panel.dart';
import 'watch_region_bar.dart';
import 'watch_summary_card.dart';
import '../domain/session_summary.dart';
import 'word_lookup_sheet.dart';
import '../../companion/presentation/context_conversation.dart';
import '../../companion/domain/agent_context.dart';
import '../../companion/domain/companion_models.dart';

enum _TranscriptAction { grammar, analyse, translation, romanization, follow }

/// What sits under the video: the transcript or one practice mode on the same player.
enum WatchMode {
  transcript,
  dictation,
  shadowing,
  questions;

  static WatchMode parse(String? value) => WatchMode.values.firstWhere(
    (mode) => mode.name == value,
    orElse: () => WatchMode.transcript,
  );
}

class VideoPlayerScreen extends StatelessWidget {
  const VideoPlayerScreen({
    required this.libraryItemId,
    this.initialMode = WatchMode.transcript,
    this.contextMs,
    super.key,
  });
  final String libraryItemId;
  final WatchMode initialMode;

  /// "See in context" from Quick review: open at this sentence instead of the saved position.
  final int? contextMs;

  @override
  Widget build(BuildContext context) => MultiBlocProvider(
    providers: [
      BlocProvider(
        create: (context) => VideoCubit(
          repository: context.read<VideoRepository>(),
          libraryItemId: libraryItemId,
          mediaFactory: YouTubeVideoController.new,
        )..load(),
      ),
      BlocProvider(
        create: (context) {
          final video = context.read<VideoCubit>();
          return WatchWorkspaceCubit(
            repository: context.read<VideoRepository>(),
            libraryItemId: libraryItemId,
            contextMs: contextMs,
            seek: (ms) => unawaited(video.seekTo(ms)),
          )..load();
        },
      ),
    ],
    child: VideoPlayerView(initialMode: initialMode),
  );
}

class VideoPlayerView extends StatefulWidget {
  const VideoPlayerView({
    this.initialMode = WatchMode.transcript,
    this.recorders = RecordSpeechRecorder.new,
    super.key,
  });
  final WatchMode initialMode;
  final SpeechRecorderFactory recorders;
  @override
  State<VideoPlayerView> createState() => _VideoPlayerViewState();
}

class _VideoPlayerViewState extends State<VideoPlayerView>
    with WidgetsBindingObserver {
  final _items = ItemScrollController();
  VideoCubit? _video;
  bool _openingConcept = false;
  late WatchMode _mode = widget.initialMode;
  ShadowingCubit? _shadowing;
  _ClipPlayer? _clipPlayer;

  /// Where a practice tool returns the player: its clips move the player, not the resume point.
  int? _heldMs;

  /// Dictation and Shadowing drive the player; the transcript and the questions leave it alone.
  static bool _isTool(WatchMode mode) =>
      mode == WatchMode.dictation || mode == WatchMode.shadowing;

  void _setMode(WatchMode mode) {
    if (mode == _mode) return;
    if (_mode == WatchMode.shadowing) {
      unawaited(_shadowing?.cancelRecording());
    }
    final video = _video;
    unawaited(video?.stopClip());
    unawaited(video?.setRate(1));
    final workspace = context.read<WatchWorkspaceCubit>();
    if (_isTool(mode) && !_isTool(_mode)) {
      _heldMs = video?.state.media.position.inMilliseconds;
      workspace.hold(_heldMs);
    } else if (!_isTool(mode) && _isTool(_mode)) {
      final held = _heldMs;
      _heldMs = null;
      workspace.hold(null);
      if (held != null) unawaited(video?.seekTo(held));
    }
    setState(() => _mode = mode);
  }

  Future<void> _talkAboutPart() async {
    final video = _video;
    final segments = video?.state.transcript?.segments;
    if (video == null ||
        segments == null ||
        segments.isEmpty ||
        _openingConcept) {
      return;
    }
    _openingConcept = true;
    try {
      final index = video.state.activeIndex ?? _startAt(segments);
      final segment = segments[index.clamp(0, segments.length - 1)];
      await video.pause();
      await _shadowing?.cancelRecording();
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        showDragHandle: true,
        builder: (_) => SizedBox(
          height: MediaQuery.sizeOf(context).height * .8,
          child: ContextConversation(
            entry: CompanionEntry.video,
            libraryItemId: video.libraryItemId,
            context: AgentContext(segmentId: segment.id),
          ),
        ),
      );
      // The learner resumes explicitly with the player's existing Play control.
    } finally {
      _openingConcept = false;
    }
  }

  bool _summaryOpen = false;

  /// The session summary: a sheet, so it never pushes the video off the screen. Closing it in
  /// any way clears it; "Next" studies the part it points to.
  Future<void> _showSummary(SessionSummary summary) async {
    if (_summaryOpen || !mounted) return;
    _summaryOpen = true;
    final workspace = context.read<WatchWorkspaceCubit>();
    SummaryPart? next;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: context.appTheme.surface,
      showDragHandle: true,
      builder: (sheet) => WatchSummarySheet(
        summary: summary,
        onNext: (part) {
          next = part;
          Navigator.of(sheet).pop();
        },
        onClose: () => Navigator.of(sheet).pop(),
      ),
    );
    _summaryOpen = false;
    // Cleared first, so the part saved for "Next" does not show this summary again.
    workspace.closeSummary();
    if (next != null) await workspace.studyNext(next!);
  }

  /// The player's state for the saved watch position; a deep link into a tool holds the saved point.
  void _syncWorkspace(VideoState state) {
    if (!mounted) return;
    final workspace = context.read<WatchWorkspaceCubit>();
    final ready =
        state.video != null &&
        state.media.status != VideoMediaStatus.loading &&
        state.media.status != VideoMediaStatus.error;
    final position = state.media.position.inMilliseconds;
    workspace.playback(
      positionMs: position,
      playing: state.media.status == VideoMediaStatus.playing,
      ready: ready,
    );
    if (_isTool(_mode) &&
        _heldMs == null &&
        ready &&
        workspace.state.read == WorkspaceRead.loaded) {
      _heldMs = workspace.state.workspace?.positionMs ?? position;
      workspace.hold(_heldMs);
    }
  }

  /// The practice log is best effort: a failed report never interrupts practice.
  void _record(Future<void> Function(VideoRepository repository) send) {
    final repository = _video!.repository;
    unawaited(
      Future<void>.sync(() => send(repository)).catchError((Object _) {}),
    );
  }

  String? _shadowingKey;

  /// One shadowing session per study part: a different part starts a new one.
  ShadowingCubit _shadowingCubit(String key, Set<String>? only, String? start) {
    final existing = _shadowing;
    if (existing != null && _shadowingKey == key) return existing;
    if (existing != null) unawaited(existing.close());
    _shadowingKey = key;
    return _shadowing = ShadowingCubit(
      videos: context.read<VideoRepository>(),
      speaking: context.read<SpeakingRepository>(),
      recorders: widget.recorders,
      libraryItemId: _video!.libraryItemId,
    )..load(startSegmentId: start, only: only);
  }

  /// Practice starts at the sentence being watched, or the part's first one.
  int _startAt(List<TranscriptSegmentView> list) {
    final watched = _heldMs ?? _video!.state.media.position.inMilliseconds;
    final index = list.indexWhere((segment) => segment.endMs > watched);
    return index < 0 ? 0 : index;
  }

  /// What selecting words in the transcript does: look them up, or explain their grammar.
  String? _grammarSelectionSegment;

  /// Explains the grammar of the chosen words or of the whole sentence; closing the sheet never
  /// resumes the video.
  Future<void> _explainGrammar(
    TranscriptSegmentView segment,
    int start,
    int end,
    GrammarScope scope,
  ) async {
    if (_openingConcept) return;
    final video = _video;
    if (video == null) return;
    _openingConcept = true;
    try {
      await video.pause();
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: context.appTheme.surface,
        showDragHandle: true,
        builder: (_) => GrammarSheet(
          initialScope: scope,
          load: (chosen) => video.repository.explainGrammar(
            video.libraryItemId,
            segment,
            start: chosen == GrammarScope.sentence ? 0 : start,
            end: chosen == GrammarScope.sentence
                ? segment.text.runes.length
                : end,
            scope: chosen,
          ),
        ),
      );
    } finally {
      _openingConcept = false;
    }
  }

  Future<void> _pickPart(
    TranscriptSegmentView segment,
    List<TranscriptSegmentView> segments,
  ) async {
    final workspace = context.read<WatchWorkspaceCubit>();
    final video = context.read<VideoCubit>();
    final selected = await workspace.pickSegment(segment, segments);
    if (selected != null && mounted) await video.playFrom(selected.startMs);
  }

  Future<void> _lookupWord(
    TranscriptSegmentView segment,
    int start,
    int end,
  ) async {
    if (_grammarSelectionSegment == segment.id) {
      setState(() => _grammarSelectionSegment = null);
      return _explainGrammar(segment, start, end, GrammarScope.selection);
    }
    if (_openingConcept) return;
    final video = _video;
    if (video == null) return;
    _openingConcept = true;
    try {
      await video.pause();
      if (!mounted) return;
      _record(
        (repository) => repository.recordLookup(
          video.libraryItemId,
          id: newUuid(),
          segmentId: segment.id,
          start: start,
          end: end,
        ),
      );
      final repository = video.repository;
      final runes = segment.text.runes.toList();
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: context.appTheme.surface,
        showDragHandle: true,
        builder: (_) => WordLookupSheet(
          selected: String.fromCharCodes(runes.sublist(start, end)),
          segmentText: segment.text,
          notebookLanguage: video.state.transcript?.languageCode,
          load: () => repository.lookupWord(
            video.libraryItemId,
            segment,
            start: start,
            end: end,
          ),
          saveRequest: (lookup) => SaveFromLookup(
            libraryItemId: video.libraryItemId,
            segmentId: segment.id,
            start: lookup.selectionStart,
            end: lookup.selectionEnd,
            senseId: lookup.senseId,
          ),
        ),
      );
      // As with a Concept, closing the sheet never resumes audio automatically.
    } finally {
      _openingConcept = false;
    }
  }

  Future<void> _inspectOccurrence(
    TranscriptSegmentView segment,
    List<TranscriptOccurrence> covering,
  ) async {
    if (_openingConcept || covering.isEmpty) return;
    // A grammar pattern is explained, not looked up as a word.
    final grammar = covering.where((o) => o.grammarKey != null).firstOrNull;
    final vocabulary = covering.where((o) => o.grammarKey == null).toList();
    if (_grammarSelectionSegment == segment.id ||
        (grammar != null && vocabulary.isEmpty)) {
      if (_grammarSelectionSegment != null) {
        setState(() => _grammarSelectionSegment = null);
      }
      final chosen = grammar ?? covering.first;
      return _explainGrammar(
        segment,
        chosen.startCodepoint,
        chosen.endCodepoint,
        GrammarScope.selection,
      );
    }
    covering = vocabulary;
    final video = _video;
    if (video == null) return;
    _openingConcept = true;
    try {
      final wasPlaying = video.state.media.status == VideoMediaStatus.playing;
      await video.pause();
      if (!mounted) return;
      TranscriptOccurrence? selected;
      if (covering.length == 1) {
        selected = covering.single;
      } else {
        selected = await showModalBottomSheet<TranscriptOccurrence>(
          context: context,
          showDragHandle: true,
          builder: (context) => SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.md),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Padding(
                    padding: const EdgeInsets.all(AppSpacing.base),
                    child: Text(
                      ReviewStrings.of(context).t('Which expression?'),
                      style: AppTypography.titleMedium.copyWith(
                        color: context.appTheme.textPrimary,
                      ),
                    ),
                  ),
                  for (final item in covering)
                    ListTile(
                      key: ValueKey('overlap-${item.learningObjectId}'),
                      title: Text(
                        String.fromCharCodes(
                          segment.text.runes
                              .skip(item.startCodepoint)
                              .take(item.endCodepoint - item.startCodepoint),
                        ),
                      ),
                      subtitle: Text(
                        ReviewStrings.of(context).t('Starts at character {n}', {
                          'n': item.startCodepoint + 1,
                        }),
                      ),
                      onTap: () => Navigator.of(context).pop(item),
                    ),
                ],
              ),
            ),
          ),
        );
      }
      if (!mounted || selected == null) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: context.appTheme.surface,
        showDragHandle: false,
        builder: (sheetContext) => ConceptSheet(
          libraryItemId: video.libraryItemId,
          learningObjectId: selected!.learningObjectId,
          wasPlayingOnOpen: wasPlaying,
          onKnownCheck: () {
            Navigator.of(sheetContext).pop();
            context.push(
              AppRoutes.knownCheckPath(
                video.libraryItemId,
                selected!.learningObjectId,
              ),
            );
          },
        ),
      );
      // Explicit policy: closing a Concept never resumes audio automatically.
    } finally {
      _openingConcept = false;
    }
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _video = context.read<VideoCubit>();
    _clipPlayer ??= _ClipPlayer(_video!);
    final lifecycle = WidgetsBinding.instance.lifecycleState;
    _video!.setForeground(
      lifecycle == null || lifecycle == AppLifecycleState.resumed,
    );
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _video?.setForeground(state == AppLifecycleState.resumed);
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.hidden ||
        state == AppLifecycleState.detached) {
      unawaited(_shadowing?.cancelRecording());
    }
    if (state != AppLifecycleState.resumed) {
      unawaited(context.read<WatchWorkspaceCubit>().flush());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    // Pause immediately; the route's BlocProvider closes the media owner.
    _video?.setForeground(false);
    unawaited(_shadowing?.close());
    super.dispose();
  }

  void _follow(VideoState state) {
    if (!state.follow || state.activeIndex == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_items.isAttached) return;
      final latest = _video!.state;
      if (!latest.follow || latest.activeIndex != state.activeIndex) return;
      unawaited(
        _items.scrollTo(
          index: state.activeIndex!,
          alignment: .15,
          duration: const Duration(milliseconds: 240),
        ),
      );
    });
  }

  @override
  Widget build(BuildContext context) => BlocListener<VideoCubit, VideoState>(
    listener: (_, state) => _syncWorkspace(state),
    child: BlocListener<WatchWorkspaceCubit, WatchWorkspaceState>(
      listener: (_, workspace) {
        _syncWorkspace(context.read<VideoCubit>().state);
        if (workspace.summary case final summary?) {
          unawaited(_showSummary(summary));
        }
      },
      child: BlocConsumer<VideoCubit, VideoState>(
        listenWhen: (previous, current) =>
            previous.activeIndex != current.activeIndex ||
            (!previous.follow && current.follow),
        listener: (_, state) => _follow(state),
        builder: (context, state) {
          final theme = context.appTheme;
          final cubit = context.read<VideoCubit>();
          final s = ReviewStrings.of(context);
          return Scaffold(
            backgroundColor: theme.bg,
            appBar: AppBar(
              toolbarHeight: 52,
              leading:
                  Navigator.canPop(context) || GoRouter.maybeOf(context) != null
                  ? IconButton(
                      tooltip: MaterialLocalizations.of(context)
                          .backButtonTooltip,
                      style: IconButton.styleFrom(
                        backgroundColor: theme.surfaceSubtle,
                      ),
                      icon: const AppIcon.named(WebIconName.back),
                      onPressed: () => Navigator.canPop(context)
                          ? Navigator.pop(context)
                          : context.go(AppRoutes.home),
                    )
                  : null,
              actions: [
                IconButton(
                  key: const Key('watch-agent'),
                  tooltip: ReviewStrings.of(context).t('Talk about this part'),
                  onPressed: state.transcript == null ? null : _talkAboutPart,
                  icon: const AppMascot(size: 36),
                ),
              ],
              title: Text(
                state.video?.title ?? s.t('Watch'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            body: SafeArea(
              child: LayoutBuilder(
                builder: (context, constraints) => Column(
                  children: [
                    SizedBox(
                      height: math.min(
                        constraints.maxWidth * 9 / 16,
                        constraints.maxHeight *
                            (constraints.maxWidth > constraints.maxHeight
                                ? .25
                                : .43),
                      ),
                      child: Center(
                        child: AspectRatio(
                          aspectRatio: 16 / 9,
                          child: _MediaPane(state: state),
                        ),
                      ),
                    ),
                    ConstrainedBox(
                      constraints: BoxConstraints(
                        maxHeight: math.min(200, constraints.maxHeight * .27),
                      ),
                      child: SingleChildScrollView(
                        child: Column(
                          children: [
                            const _ResumeNotes(),
                            if (state.transcript != null)
                              WatchRegionBar(
                                onStartPart: (region) =>
                                    unawaited(cubit.playFrom(region.startMs)),
                                onFinish: () {
                                  unawaited(cubit.pause());
                                  unawaited(
                                    context
                                        .read<WatchWorkspaceCubit>()
                                        .finish(),
                                  );
                                },
                              ),
                          ],
                        ),
                      ),
                    ),
                    Expanded(
                      child: Column(
                        children: [
                          _modeTabs(context),
                          Expanded(
                            child:
                                BlocBuilder<
                                  WatchWorkspaceCubit,
                                  WatchWorkspaceState
                                >(
                                  builder: (context, workspace) =>
                                      _modeBody(context, state, workspace),
                                ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    ),
  );

  Widget _modeBody(
    BuildContext context,
    VideoState state,
    WatchWorkspaceState workspace,
  ) {
    final transcript = state.transcript;
    if (_mode == WatchMode.transcript || transcript == null) {
      return _transcript(context, state, workspace);
    }
    final s = ReviewStrings.of(context);
    final region = workspace.region;
    // Tools practise the study part when one is chosen, otherwise the whole transcript.
    final scoped = regionSegments(transcript.segments, region);
    final source = scoped.isNotEmpty ? scoped : transcript.segments;
    final partKey = scoped.isEmpty
        ? 'all'
        : '${region!.startSegmentId}-${region.endSegmentId}';
    if (_mode == WatchMode.questions) {
      final preparation = region?.preparation;
      return RegionQuestionsPanel(
        // Another part, or its preparation moving on, asks the questions again.
        key: ValueKey(
          'questions-$partKey-${preparation?.status.name}-${preparation?.questionsStatus}',
        ),
        libraryItemId: _video!.libraryItemId,
        repository: _video!.repository,
        segments: source,
        onPlaySentence: (segment) =>
            unawaited(_video!.playClip(segment.startMs, segment.endMs)),
      );
    }
    final Widget panel;
    if (_mode == WatchMode.dictation) {
      final practice = source.where((s) => s.text.trim().isNotEmpty).toList();
      final list = practice.isEmpty ? source : practice;
      panel = DictationPanel(
        key: ValueKey('watch-dictation-$partKey'),
        segments: list,
        unspaced: transcript.isUnspaced,
        startIndex: _startAt(list),
        player: _clipPlayer!,
        onChecked: (check) => _record(
          (repository) =>
              repository.recordDictation(_video!.libraryItemId, check),
        ),
      );
    } else {
      final only = scoped.isEmpty ? null : {for (final s in scoped) s.id};
      final startList = source
          .where(
            (s) => s.endMs - s.startMs <= 30000 && s.text.trim().isNotEmpty,
          )
          .toList();
      final start = startList.isEmpty
          ? null
          : startList[_startAt(startList)].id;
      panel = BlocProvider.value(
        value: _shadowingCubit(partKey, only, start),
        child: ShadowingPanel(
          key: ValueKey('watch-shadowing-$partKey'),
          player: _clipPlayer!,
        ),
      );
    }
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              region == null
                  ? s.t('Practising the whole video')
                  : s.t('Practising your study part'),
              key: const Key('tool-scope'),
              style: AppTypography.caption.copyWith(
                color: context.appTheme.textSecondary,
              ),
            ),
          ),
        ),
        Expanded(child: panel),
      ],
    );
  }

  Widget _modeTabs(BuildContext context) {
    final s = ReviewStrings.of(context);
    final theme = context.appTheme;
    return Container(
      margin: const EdgeInsets.fromLTRB(8, 2, 8, 8),
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: theme.surface,
        borderRadius: AppRadius.borderLg,
        border: Border.all(color: theme.border),
      ),
      child: Row(
        children: [
          for (final mode in WatchMode.values)
            Expanded(
              child: Semantics(
                selected: _mode == mode,
                button: true,
                child: Material(
                  color: _mode == mode ? theme.primaryContainer : theme.surface,
                  borderRadius: AppRadius.borderSm,
                  child: InkWell(
                    key: Key('watch-mode-${mode.name}'),
                    borderRadius: AppRadius.borderSm,
                    onTap: () => _setMode(mode),
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 52),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 2,
                          vertical: 4,
                        ),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            AppIcon.named(
                              switch (mode) {
                                WatchMode.transcript => WebIconName.subtitles,
                                WatchMode.dictation => WebIconName.dictation,
                                WatchMode.shadowing => WebIconName.mic,
                                WatchMode.questions => WebIconName.questions,
                              },
                              size: 18,
                              color: _mode == mode
                                  ? theme.primary
                                  : theme.textSecondary,
                            ),
                            Text(
                              switch (mode) {
                                WatchMode.transcript => s.t('Transcript'),
                                WatchMode.dictation => s.t('Dictation'),
                                WatchMode.shadowing => s.t('Shadowing'),
                                WatchMode.questions => s.t('Questions'),
                              },
                              textAlign: TextAlign.center,
                              style: AppTypography.caption,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Future<void> _showSentenceMenu(
    BuildContext anchor,
    VideoState state,
    TranscriptSegmentView segment,
  ) async {
    final s = ReviewStrings.of(context);
    final cubit = context.read<VideoCubit>();
    final selecting = _grammarSelectionSegment == segment.id;
    final overlay =
        Navigator.of(anchor).overlay!.context.findRenderObject()! as RenderBox;
    final box = anchor.findRenderObject()! as RenderBox;
    final rect = box.localToGlobal(Offset.zero, ancestor: overlay) & box.size;
    final action = await showMenu<_TranscriptAction>(
      context: anchor,
      position: RelativeRect.fromSize(rect, overlay.size),
      items: [
        PopupMenuItem(
          key: const Key('select-grammar'),
          value: _TranscriptAction.grammar,
          child: Text(
            s.t(selecting ? 'Look up a word' : 'Grammar explanation'),
          ),
        ),
        PopupMenuItem(
          key: const Key('analyse-sentence'),
          value: _TranscriptAction.analyse,
          child: Text(s.t('Analyse the whole sentence')),
        ),
        if (state.transcript?.hasTranslation == true)
          CheckedPopupMenuItem(
            key: const Key('transcript-translation'),
            value: _TranscriptAction.translation,
            checked: state.showTranslation,
            child: Text(s.t('Translation')),
          ),
        if (state.transcript?.hasRomanization == true)
          CheckedPopupMenuItem(
            key: const Key('transcript-romanization'),
            value: _TranscriptAction.romanization,
            checked: state.showRomanization,
            child: Text(s.t('Romanization')),
          ),
        CheckedPopupMenuItem(
          key: const Key('transcript-follow'),
          value: _TranscriptAction.follow,
          checked: state.follow,
          child: Text(s.t('Follow the video')),
        ),
      ],
    );
    if (!mounted || action == null) return;
    switch (action) {
      case _TranscriptAction.grammar:
        setState(
          () => _grammarSelectionSegment = selecting ? null : segment.id,
        );
      case _TranscriptAction.analyse:
        unawaited(
          _explainGrammar(
            segment,
            0,
            segment.text.runes.length,
            GrammarScope.sentence,
          ),
        );
      case _TranscriptAction.translation:
        cubit.toggleTranslation();
      case _TranscriptAction.romanization:
        cubit.toggleRomanization();
      case _TranscriptAction.follow:
        cubit.setFollow(!cubit.state.follow);
    }
  }

  Widget _transcript(
    BuildContext context,
    VideoState state,
    WatchWorkspaceState workspace,
  ) {
    final cubit = context.read<VideoCubit>();
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    if (state.loadingTranscript) {
      return AppLoading(message: s.t('Loading transcript…'));
    }
    if (state.transcriptFailure != null) {
      return SingleChildScrollView(
        padding: AppSpacing.screenPadding,
        child: Column(
          children: [
            Text(
              s.t('Transcript unavailable'),
              style: AppTypography.titleMedium.copyWith(
                color: theme.textPrimary,
              ),
            ),
            const SizedBox(height: AppSpacing.sm),
            AppErrorState(
              failure: state.transcriptFailure!,
              onRetry: cubit.retryTranscript,
            ),
          ],
        ),
      );
    }
    final segments = state.transcript!.segments;
    final inRegion = {
      for (final segment in regionSegments(segments, workspace.region))
        segment.id,
    };
    final picking = workspace.picking;
    return NotificationListener<ScrollStartNotification>(
      onNotification: (notification) {
        if (notification.dragDetails != null) cubit.setFollow(false);
        return false;
      },
      child: ScrollablePositionedList.builder(
        itemScrollController: _items,
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.lg,
          0,
          AppSpacing.lg,
          AppSpacing.xl,
        ),
        itemCount: segments.length,
        itemBuilder: (context, index) {
          final segment = segments[index];
          final active = state.activeIndex == index;
          final picked = workspace.pickedFirstId == segment.id;
          final partOfRegion = inRegion.contains(segment.id);
          final selecting = _grammarSelectionSegment == segment.id;
          return Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Semantics(
              selected: active || picked,
              button: true,
              child: Material(
                key: ValueKey('segment-$index'),
                color: active
                    ? theme.primary.withAlpha(24)
                    : partOfRegion
                    ? theme.primary.withAlpha(10)
                    : theme.surface,
                shape: RoundedRectangleBorder(
                  borderRadius: AppRadius.borderMd,
                  side: BorderSide(
                    color: picked
                        ? theme.primary
                        : active
                        ? theme.primary.withAlpha(120)
                        : Colors.transparent,
                    width: picked ? 2 : 1,
                  ),
                ),
                child: Builder(
                  builder: (anchor) => InkWell(
                    borderRadius: AppRadius.borderMd,
                    onTap: picking
                        ? () => unawaited(_pickPart(segment, segments))
                        : () => cubit.seekSegment(index),
                    onLongPress: picking
                        ? null
                        : () => unawaited(
                            _showSentenceMenu(anchor, state, segment),
                          ),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(10, 6, 4, 6),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Padding(
                            padding: const EdgeInsets.only(top: 4, right: 8),
                            child: Text(
                              _timestamp(segment.startMs),
                              style: AppTypography.caption.copyWith(
                                color: active
                                    ? theme.primary
                                    : theme.textTertiary,
                              ),
                            ),
                          ),
                          Expanded(
                            child: Padding(
                              padding: const EdgeInsets.only(top: 2),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  if (selecting)
                                    Text(
                                      s.t('Tap a word to explain its grammar'),
                                      style: AppTypography.caption.copyWith(
                                        color: theme.primary,
                                      ),
                                    ),
                                  OccurrenceText(
                                    text: segment.text,
                                    occurrences: segment.learningObjects,
                                    // Choosing the part: a tap is a choice, not a lookup.
                                    onOccurrenceTap: (covering) => picking
                                        ? unawaited(
                                            _pickPart(segment, segments),
                                          )
                                        : _inspectOccurrence(segment, covering),
                                    onWordTap: (start, end) => picking
                                        ? unawaited(
                                            _pickPart(segment, segments),
                                          )
                                        : _lookupWord(segment, start, end),
                                    unspaced:
                                        state.transcript?.isUnspaced ?? false,
                                    accent: theme.primary,
                                    style: AppTypography.bodyLarge.copyWith(
                                      color: theme.textPrimary,
                                      fontWeight: active
                                          ? FontWeight.w600
                                          : FontWeight.w400,
                                    ),
                                  ),
                                  if (state.showRomanization &&
                                      segment.romanization != null) ...[
                                    const SizedBox(height: AppSpacing.xs),
                                    Text(
                                      segment.romanization!,
                                      style: AppTypography.bodySmall.copyWith(
                                        color: theme.textSecondary,
                                      ),
                                    ),
                                  ],
                                  if (state.showTranslation &&
                                      segment.translation != null) ...[
                                    const SizedBox(height: AppSpacing.sm),
                                    Text(
                                      segment.translation!,
                                      style: AppTypography.bodyMedium.copyWith(
                                        color: theme.textSecondary,
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                          if (!picking)
                            Builder(
                              builder: (menuAnchor) => IconButton(
                                key: ValueKey('segment-menu-$index'),
                                tooltip: MaterialLocalizations.of(context)
                                    .moreButtonTooltip,
                                icon: const AppIcon.named(WebIconName.more),
                                onPressed: () => unawaited(
                                  _showSentenceMenu(menuAnchor, state, segment),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Where the learner was: continued automatically, or offered once they have already started.
class _ResumeNotes extends StatelessWidget {
  const _ResumeNotes();

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    final s = ReviewStrings.of(context);
    final cubit = context.read<WatchWorkspaceCubit>();
    return BlocBuilder<WatchWorkspaceCubit, WatchWorkspaceState>(
      builder: (context, state) {
        final offered = state.offeredAt;
        final resumed = state.resumedAt;
        if (offered == null && resumed == null) return const SizedBox.shrink();
        return Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.xs,
            AppSpacing.sm,
            0,
          ),
          child: Wrap(
            key: const Key('resume-note'),
            spacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                s.t(
                  offered != null ? 'You were at {v1}' : 'Continuing from {v1}',
                  {'v1': formatClock((offered ?? resumed)!)},
                ),
                style: AppTypography.bodySmall.copyWith(
                  color: theme.textSecondary,
                ),
              ),
              if (offered != null) ...[
                AppTextButton(
                  key: const Key('resume-accept'),
                  label: s.t('Continue {v1}', {'v1': formatClock(offered)}),
                  onPressed: cubit.acceptOffer,
                ),
                AppTextButton(
                  key: const Key('resume-decline'),
                  label: s.t('Stay here'),
                  onPressed: cubit.declineOffer,
                ),
              ] else
                AppTextButton(
                  key: const Key('resume-start-over'),
                  label: s.t('Start over'),
                  onPressed: cubit.startOver,
                ),
            ],
          ),
        );
      },
    );
  }
}

class _MediaPane extends StatelessWidget {
  const _MediaPane({required this.state});
  final VideoState state;

  @override
  Widget build(BuildContext context) {
    final cubit = context.read<VideoCubit>();
    final s = ReviewStrings.of(context);
    if (state.loadingVideo) return AppLoading(message: s.t('Loading video…'));
    if (state.videoFailure != null ||
        state.media.status == VideoMediaStatus.error) {
      return ColoredBox(
        color: context.appTheme.surfaceSubtle,
        child: Center(
          child: SingleChildScrollView(
            padding: AppSpacing.screenPadding,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                AppIcon(
                  Icons.ondemand_video_outlined,
                  size: 36,
                  color: context.appTheme.textSecondary,
                ),
                const SizedBox(height: AppSpacing.sm),
                Text(
                  s.t('Video is temporarily unavailable.'),
                  style: AppTypography.bodyMedium.copyWith(
                    color: context.appTheme.textSecondary,
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: AppSpacing.md),
                AppTextButton(
                  label: s.t('Retry video'),
                  icon: Icons.refresh_rounded,
                  onPressed: cubit.load,
                ),
              ],
            ),
          ),
        ),
      );
    }
    return Stack(
      fit: StackFit.expand,
      children: [
        cubit.player!.buildHost(),
        if (state.media.status == VideoMediaStatus.loading)
          IgnorePointer(child: AppLoading(message: s.t('Preparing player…'))),
      ],
    );
  }
}

String _timestamp(int milliseconds) {
  final duration = Duration(milliseconds: milliseconds);
  return '${duration.inMinutes}:${duration.inSeconds.remainder(60).toString().padLeft(2, '0')}';
}

/// The watch screen's one player as the practice panels see it: a sentence plays and pauses
/// at its end.
class _ClipPlayer implements DictationPlayer, SegmentPlayer {
  _ClipPlayer(this.video);
  final VideoCubit video;

  @override
  Future<void> playClip(int startMs, int endMs, {void Function()? onEnd}) =>
      video.playClip(startMs, endMs, onEnd: onEnd);

  @override
  Future<void> stopClip() => video.stopClip();

  @override
  Future<void> setRate(double rate) => video.setRate(rate);

  @override
  Future<void> play(int startMs, int endMs) => video.playClip(startMs, endMs);

  @override
  Future<void> pause() => video.stopClip();

  @override
  Stream<bool> get playing => video.stream
      .map((state) => state.media.status == VideoMediaStatus.playing)
      .distinct();
}
