import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:youtube_player_flutter/youtube_player_flutter.dart';
import 'package:scrollable_positioned_list/scrollable_positioned_list.dart';

import '../../domain/entities/subtitle.dart';
import '../../domain/repositories/subtitle_repository.dart';
import '../../../home/domain/entities/video.dart';
import '../../../../injection_container.dart';
import '../../../../widgets/ruby_text_widget.dart';
import '../../../../widgets/dictionary_popup.dart';
import 'practice_page.dart';

import '../../../../features/auth/presentation/pages/auth_page.dart';


class VideoPlayerPage extends StatefulWidget {
  final String videoId;
  final Video? video;

  const VideoPlayerPage({
    super.key,
    required this.videoId,
    this.video,
  });

  @override
  State<VideoPlayerPage> createState() => _VideoPlayerPageState();
}

class _VideoPlayerPageState extends State<VideoPlayerPage> {
  late YoutubePlayerController _controller;
  late SubtitleRepository _subtitleRepository;

  bool _isPlayerReady = false;
  bool _isLoadingSubtitles = true;
  List<Subtitle> _subtitles = [];
  String? _errorMessage;

  late String _selectedLanguage;
  late String _sourceLanguage;
  bool _showRomanization = true;
  bool _showTranslation = true;

  final ItemScrollController _itemScrollController = ItemScrollController();
  final ItemPositionsListener _itemPositionsListener =
  ItemPositionsListener.create();
  int _currentIndex = -1;
  bool _userIsScrolling = false;
  DateTime _lastAutoScroll = DateTime.fromMillisecondsSinceEpoch(0);

  bool _isExplaining = false;

  // TODO: thay bằng user ID thật khi có auth
  String get _userId => AuthService.userId;

  @override
  void initState() {
    super.initState();
    _subtitleRepository = sl<SubtitleRepository>();
    _sourceLanguage = widget.video?.originalLanguage ?? 'en';
    _selectedLanguage =
        widget.video?.availableTranslations.firstOrNull ?? 'vi';
    _showRomanization =
        widget.video?.languageInfo?.hasRomanization ?? false;
    _initializePlayer();
    _loadSubtitles();
  }

  void _initializePlayer() {
    _controller = YoutubePlayerController(
      initialVideoId: widget.videoId,
      flags: const YoutubePlayerFlags(
        autoPlay: true,
        mute: false,
        enableCaption: false,
      ),
    )..addListener(_listener);
  }

  Future<void> _loadSubtitles() async {
    setState(() {
      _isLoadingSubtitles = true;
      _errorMessage = null;
      _subtitles = [];
      _currentIndex = -1;
    });
    final result = await _subtitleRepository.getSubtitles(widget.videoId);
    result.fold(
          (f) => setState(() {
        _isLoadingSubtitles = false;
        _errorMessage = 'Không thể tải phụ đề';
      }),
          (subs) => setState(() {
        _isLoadingSubtitles = false;
        _subtitles = subs;
      }),
    );
  }

  void _listener() {
    if (!mounted || !_isPlayerReady || _subtitles.isEmpty) return;
    final pos = _controller.value.position.inMilliseconds / 1000.0;
    final idx = _findSubtitleIndex(pos);
    if (idx != -1 && idx != _currentIndex) {
      setState(() => _currentIndex = idx);
      _autoScrollToIndex(idx);
    }
  }

  int _findSubtitleIndex(double pos) {
    const offset = 0.2;
    final adjustedPos = pos + offset;

    for (int i = 0; i < _subtitles.length; i++) {
      if (adjustedPos >= _subtitles[i].startTime &&
          adjustedPos <= _subtitles[i].endTime) {
        return i;
      }
    }
    return -1;
  }

  void _autoScrollToIndex(int idx) {
    if (_userIsScrolling) return;
    final now = DateTime.now();
    if (now.difference(_lastAutoScroll).inMilliseconds < 400) return;
    _lastAutoScroll = now;
    if (_itemScrollController.isAttached) {
      _itemScrollController.scrollTo(
        index: idx,
        duration: const Duration(milliseconds: 320),
        curve: Curves.easeOut,
        alignment: 0.25,
      );
    }
  }

  @override
  void deactivate() {
    _controller.pause();
    super.deactivate();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  // ── BUILD ──────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    return YoutubePlayerBuilder(
      onExitFullScreen: () =>
          SystemChrome.setPreferredOrientations(DeviceOrientation.values),
      player: YoutubePlayer(
        controller: _controller,
        showVideoProgressIndicator: true,
        progressIndicatorColor: const Color(0xFF2196F3),
        progressColors: const ProgressBarColors(
          playedColor: Color(0xFF2196F3),
          handleColor: Color(0xFF64B5F6),
        ),
        onReady: () {
          setState(() => _isPlayerReady = true);
          if (!_controller.value.isPlaying) _controller.play();
        },
      ),
      builder: (context, player) => Scaffold(
        backgroundColor: const Color(0xFF0F1117),
        body: Column(
          children: [
            // Video player
            player,
            // Controls row under player
            _buildPlayerControls(),
            // Subtitle list
            Expanded(child: _buildSubtitleArea()),
          ],
        ),
      ),
    );
  }

  // ── CONTROLS ROW ───────────────────────────────────────────────────────────

  Widget _buildPlayerControls() {
    return Container(
      color: const Color(0xFF0F1117),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Row(
        children: [
          // Back
          IconButton(
            icon: const Icon(Icons.arrow_back_ios_rounded,
                color: Colors.white, size: 18),
            onPressed: () => Navigator.pop(context),
            padding: EdgeInsets.zero,
            constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
          ),
          // Title
          Expanded(
            child: Text(
              widget.video?.title ?? '',
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 13,
                  fontWeight: FontWeight.w500),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),
          // Language selector
          if (_hasMultipleLanguages())
            _ControlChip(
              icon: Icons.translate_rounded,
              label: _selectedLanguage.toUpperCase(),
              onTap: _showLanguageSheet,
            ),
          // Romanization toggle
          if (_shouldShowRomanizationToggle())
            _ControlChip(
              icon: Icons.text_fields_rounded,
              label: _showRomanization ? 'ROM' : '—',
              active: _showRomanization,
              onTap: () =>
                  setState(() => _showRomanization = !_showRomanization),
            ),
          // Practice button
          if (_subtitles.isNotEmpty)
            IconButton(
              icon: const Icon(Icons.school_rounded,
                  color: Color(0xFFFFC107), size: 20),
              tooltip: 'Luyện tập',
              onPressed: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => PracticePage(
                    videoId: widget.videoId,
                    video: widget.video,
                    subtitles: _subtitles,
                    language: _sourceLanguage,
                  ),
                ),
              ),
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
            ),
        ],
      ),
    );
  }

  // ── SUBTITLE AREA ──────────────────────────────────────────────────────────

  Widget _buildSubtitleArea() {
    if (_isLoadingSubtitles) {
      return const Center(
        child: CircularProgressIndicator(color: Color(0xFF2196F3)),
      );
    }
    if (_errorMessage != null) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.error_outline, size: 48, color: Colors.grey.shade600),
            const SizedBox(height: 12),
            Text(_errorMessage!,
                style: TextStyle(color: Colors.grey.shade400)),
            const SizedBox(height: 16),
            TextButton.icon(
              onPressed: _loadSubtitles,
              icon: const Icon(Icons.refresh),
              label: const Text('Thử lại'),
            ),
          ],
        ),
      );
    }
    if (_subtitles.isEmpty) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.subtitles_off, size: 48, color: Colors.grey.shade600),
            const SizedBox(height: 12),
            Text('Chưa có phụ đề',
                style: TextStyle(color: Colors.grey.shade500)),
          ],
        ),
      );
    }

    return NotificationListener<ScrollNotification>(
      onNotification: (n) {
        if (n is UserScrollNotification &&
            n.direction != ScrollDirection.idle) {
          _userIsScrolling = true;
          Future.delayed(const Duration(milliseconds: 1200),
                  () { if (mounted) _userIsScrolling = false; });
        }
        return false;
      },
      child: ScrollablePositionedList.builder(
        itemCount: _subtitles.length,
        itemScrollController: _itemScrollController,
        itemPositionsListener: _itemPositionsListener,
        padding: const EdgeInsets.only(top: 8, bottom: 24),
        itemBuilder: (ctx, i) => _buildSubtitleCard(
          _subtitles[i],
          index: i,
          isActive: i == _currentIndex,
        ),
      ),
    );
  }

  // ── SUBTITLE CARD ──────────────────────────────────────────────────────────

  Widget _buildSubtitleCard(
      Subtitle subtitle, {
        required int index,
        required bool isActive,
      }) {
    final translation = subtitle.getTranslation(_selectedLanguage);
    final romanization = subtitle.getRomanization(sourceLanguage: _sourceLanguage);

    return AnimatedContainer(
      duration: const Duration(milliseconds: 80),
      margin: EdgeInsets.symmetric(
          horizontal: 12, vertical: isActive ? 4 : 2),
      decoration: BoxDecoration(
        color: isActive
            ? const Color(0xFF1E2D4A)
            : const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: isActive
              ? const Color(0xFF2196F3).withOpacity(0.5)
              : Colors.white.withOpacity(0.05),
          width: isActive ? 1 : 0.5,
        ),
      ),
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          // Tap → seek to sentence
          onTap: () {
            setState(() => _currentIndex = index);
            _autoScrollToIndex(index);
            _controller.seekTo(
              Duration(milliseconds: (subtitle.startTime * 1000).round()),
            );
          },

          onDoubleTap: () {
            setState(() => _currentIndex = index);
            _autoScrollToIndex(index);
            _controller.seekTo(
              Duration(milliseconds: (subtitle.startTime * 1000).round()),
            );
            if (!_controller.value.isPlaying) _controller.play();
          },
          // Long press → AI explanation
          onLongPress: () async {
            final wasPlaying = _controller.value.isPlaying;
            if (wasPlaying) _controller.pause();
            await _showExplanation(subtitle);
            if (wasPlaying && mounted) _controller.play();
          },
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Time + badges row
                Row(
                  children: [
                    Text(
                      _formatTime(subtitle.startTime),
                      style: TextStyle(
                          fontSize: 11,
                          color: isActive
                              ? const Color(0xFF64B5F6)
                              : Colors.grey.shade600,
                          fontWeight: FontWeight.w500),
                    ),
                    const SizedBox(width: 6),
                    Text('#${subtitle.sequenceNumber}',
                        style: TextStyle(
                            fontSize: 11,
                            color: Colors.grey.shade700)),
                    const Spacer(),
                    if (subtitle.hasSlang)
                      _MicroBadge('Slang', Colors.purple),
                    if (subtitle.hasIdiom)
                      _MicroBadge('Idiom', Colors.orange),
                    if (subtitle.difficultyLevel != null)
                      _MicroBadge(subtitle.difficultyLevel!,
                          _difficultyColor(subtitle.difficultyLevel!)),
                  ],
                ),
                const SizedBox(height: 10),

                // ── Main text (tap từng từ để tra từ điển) ──────────────────
                // Nếu có romanization → SubtitleRubyText (pinyin trên đầu)
                // đồng thời wrap mỗi từ với GestureDetector để tap
                if (_showRomanization && romanization != null)
                  _TappableRubyText(
                    subtitle: subtitle,
                    romanization: romanization,
                    isActive: isActive,
                    language: _sourceLanguage,
                    userId: _userId,
                  )
                else
                  TappableSubtitleText(
                    subtitle: subtitle,
                    language: _sourceLanguage,
                    userId: _userId,
                    fontSize: 18,
                    textColor: isActive
                        ? Colors.white
                        : const Color(0xFFB0B8C8),
                  ),

                // Translation
                if (_showTranslation &&
                    translation != null &&
                    translation.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      translation,
                      style: TextStyle(
                        fontSize: 14,
                        color: isActive
                            ? Colors.grey.shade300
                            : Colors.grey.shade600,
                        height: 1.4,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  // ── EXPLANATION ────────────────────────────────────────────────────────────

  Future<void> _showExplanation(Subtitle subtitle) async {
    if (_isExplaining) return;
    setState(() => _isExplaining = true);

    SubtitleExplanation? explanation;
    String? apiError;

    try {
      final result = await _subtitleRepository.explainSegment(
        subtitle.id,
        userLanguage: _selectedLanguage,
        sourceLanguage: _sourceLanguage,
      );
      result.fold((f) => apiError = f.toString(), (e) => explanation = e);
    } catch (e) {
      apiError = e.toString();
    } finally {
      if (mounted) setState(() => _isExplaining = false);
    }

    if (!mounted) return;
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => DraggableScrollableSheet(
        initialChildSize: 0.75,
        minChildSize: 0.5,
        maxChildSize: 0.95,
        builder: (_, ctrl) => Container(
          decoration: const BoxDecoration(
            color: Color(0xFF1A1D26),
            borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
          ),
          child: _ExplanationSheet(
            subtitle: subtitle,
            explanation: explanation,
            apiError: apiError,
            selectedLanguage: _selectedLanguage,
            scrollController: ctrl,
          ),
        ),
      ),
    );
  }

  // ── LANGUAGE SHEET ─────────────────────────────────────────────────────────

  void _showLanguageSheet() {
    final langs = _getAvailableLanguages();
    showModalBottomSheet(
      context: context,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(16))),
      builder: (_) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text('Ngôn ngữ dịch',
                  style: TextStyle(
                      color: Colors.grey.shade400, fontSize: 13)),
            ),
            ...langs.map((lang) => ListTile(
              leading: Text(_languageFlag(lang),
                  style: const TextStyle(fontSize: 20)),
              title: Text(_languageName(lang),
                  style: const TextStyle(color: Colors.white)),
              trailing: lang == _selectedLanguage
                  ? const Icon(Icons.check_rounded,
                  color: Color(0xFF2196F3))
                  : null,
              onTap: () {
                setState(() => _selectedLanguage = lang);
                Navigator.pop(context);
              },
            )),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  // ── HELPERS ────────────────────────────────────────────────────────────────

  bool _hasMultipleLanguages() {
    if (_subtitles.isEmpty) return false;
    return _subtitles.first.translations.length > 1;
  }

  bool _shouldShowRomanizationToggle() {
    if (widget.video?.languageInfo?.hasRomanization == true) return true;
    return _subtitles.any((s) => s.hasRomanizationData);
  }

  List<String> _getAvailableLanguages() {
    final langs = <String>{};
    for (final s in _subtitles) langs.addAll(s.availableLanguages);
    return langs.toList();
  }

  String _languageFlag(String code) {
    const map = {
      'vi': '🇻🇳', 'en': '🇺🇸', 'zh': '🇨🇳',
      'ja': '🇯🇵', 'ko': '🇰🇷', 'fr': '🇫🇷', 'de': '🇩🇪',
    };
    return map[code] ?? '🌐';
  }

  String _languageName(String code) {
    const map = {
      'vi': 'Tiếng Việt', 'en': 'English', 'zh': '中文',
      'ja': '日本語', 'ko': '한국어', 'fr': 'Français', 'de': 'Deutsch',
    };
    return map[code] ?? code.toUpperCase();
  }

  String _formatTime(double s) {
    final m = (s ~/ 60).toString().padLeft(2, '0');
    final ss = (s % 60).floor().toString().padLeft(2, '0');
    return '$m:$ss';
  }

  Color _difficultyColor(String level) {
    final l = level.toUpperCase();
    if (['A1','A2','HSK1','HSK2','N5','N4'].contains(l)) return Colors.green;
    if (['B1','B2','HSK3','HSK4','N3','N2'].contains(l)) return Colors.blue;
    if (['C1','C2','HSK5','HSK6','N1'].contains(l)) return Colors.purple;
    return Colors.grey;
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// TAPPABLE RUBY TEXT
// Wrap mỗi ký tự CJK trong RubyText với GestureDetector để tap → dictionary
// ─────────────────────────────────────────────────────────────────────────────

class _TappableRubyText extends StatelessWidget {
  final Subtitle subtitle;
  final String romanization;
  final bool isActive;
  final String language;
  final String userId;

  const _TappableRubyText({
    required this.subtitle,
    required this.romanization,
    required this.isActive,
    required this.language,
    required this.userId,
  });

  @override
  Widget build(BuildContext context) {
    // Mỗi ký tự CJK trong RubyTextWidget có onWordTap riêng
    return RubyTextWidget(
      text: subtitle.text,
      romanization: romanization,
      charFontSize: 18,
      charColor: isActive ? Colors.white : const Color(0xFFB0B8C8),
      rubyColor: isActive
          ? const Color(0xFF64B5F6)
          : const Color(0xFF1565C0),
      // ✅ Tap từng ký tự CJK → mở dictionary popup
      onWordTap: (word) => showDictionaryPopup(
        context: context,
        word: word,
        language: language,
        userId: userId,
        subtitle: subtitle,
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL UI HELPERS
// ─────────────────────────────────────────────────────────────────────────────

class _ControlChip extends StatelessWidget {
  final IconData icon;
  final String label;
  final bool active;
  final VoidCallback onTap;

  const _ControlChip({
    required this.icon,
    required this.label,
    this.active = true,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        margin: const EdgeInsets.only(left: 4),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: active
              ? const Color(0xFF2196F3).withOpacity(0.15)
              : const Color(0xFF252836),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(
            color: active
                ? const Color(0xFF2196F3).withOpacity(0.4)
                : Colors.white.withOpacity(0.1),
            width: 0.5,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon,
                size: 13,
                color: active
                    ? const Color(0xFF64B5F6)
                    : Colors.grey.shade500),
            const SizedBox(width: 4),
            Text(label,
                style: TextStyle(
                    fontSize: 11,
                    color: active
                        ? const Color(0xFF64B5F6)
                        : Colors.grey.shade500,
                    fontWeight: FontWeight.w600)),
          ],
        ),
      ),
    );
  }
}

Widget _MicroBadge(String label, Color color) => Container(
  margin: const EdgeInsets.only(left: 4),
  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
  decoration: BoxDecoration(
    color: color.withOpacity(0.15),
    borderRadius: BorderRadius.circular(4),
  ),
  child: Text(label,
      style: TextStyle(
          fontSize: 9,
          color: color,
          fontWeight: FontWeight.w600)),
);

// ─────────────────────────────────────────────────────────────────────────────
// EXPLANATION SHEET (dark theme version)
// ─────────────────────────────────────────────────────────────────────────────

class _ExplanationSheet extends StatelessWidget {
  final Subtitle subtitle;
  final SubtitleExplanation? explanation;
  final String? apiError;
  final String selectedLanguage;
  final ScrollController scrollController;

  const _ExplanationSheet({
    required this.subtitle,
    required this.explanation,
    required this.apiError,
    required this.selectedLanguage,
    required this.scrollController,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Center(
          child: Container(
            margin: const EdgeInsets.only(top: 12),
            width: 40, height: 4,
            decoration: BoxDecoration(
              color: Colors.grey.shade700,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 16, 12),
          child: Row(
            children: [
              const Icon(Icons.auto_awesome_rounded,
                  color: Color(0xFFFFC107), size: 22),
              const SizedBox(width: 10),
              const Text('Giải thích AI',
                  style: TextStyle(
                      color: Colors.white,
                      fontSize: 18,
                      fontWeight: FontWeight.bold)),
              const Spacer(),
              if (explanation?.fromCache == true)
                Container(
                  padding:
                  const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                  decoration: BoxDecoration(
                    color: Colors.green.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: const Text('⚡ Cache',
                      style: TextStyle(
                          color: Colors.green,
                          fontSize: 11,
                          fontWeight: FontWeight.w600)),
                ),
            ],
          ),
        ),
        const Divider(height: 1, color: Color(0xFF252836)),
        Expanded(
          child: ListView(
            controller: scrollController,
            padding: const EdgeInsets.all(20),
            children: [
              // Original text
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: const Color(0xFF252836),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Text(subtitle.text,
                    style: const TextStyle(
                        color: Colors.white,
                        fontSize: 16,
                        fontWeight: FontWeight.bold)),
              ),
              const SizedBox(height: 16),

              if (apiError != null)
                _ErrorBox(apiError!),

              if (explanation != null) ...[
                if (explanation!.translations[selectedLanguage] != null)
                  _Section(
                    title: 'Bản dịch',
                    content: explanation!.translations[selectedLanguage]!,
                    color: Colors.green,
                  ),
                if (explanation!.simpleExplanation?.isNotEmpty == true)
                  _Section(
                    title: 'Giải thích',
                    content: explanation!.simpleExplanation!,
                    color: const Color(0xFF2196F3),
                  ),
                if (explanation!.keyVocabulary.isNotEmpty) ...[
                  _SectionTitle('Từ vựng', Colors.purple),
                  ...explanation!.keyVocabulary.map((v) => _VocabTile(v)),
                ],
                if (explanation!.grammarPoints.isNotEmpty) ...[
                  _SectionTitle('Ngữ pháp', Colors.orange),
                  ...explanation!.grammarPoints.map((g) => _GrammarTile(g)),
                ],
                if (explanation!.culturalContext?.isNotEmpty == true)
                  _Section(
                    title: 'Văn hoá',
                    content: explanation!.culturalContext!,
                    color: Colors.teal,
                  ),
              ],

              if (explanation == null &&
                  apiError == null &&
                  subtitle.vocabulary.isNotEmpty) ...[
                _SectionTitle('Từ vựng', Colors.purple),
                ...subtitle.vocabulary.map((v) => _LegacyVocabTile(v)),
              ],
              const SizedBox(height: 32),
            ],
          ),
        ),
      ],
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// EXPLANATION SHEET SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _Section extends StatelessWidget {
  final String title;
  final String content;
  final Color color;
  const _Section({required this.title, required this.content, required this.color});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      _SectionTitle(title, color),
      Container(
        width: double.infinity,
        padding: const EdgeInsets.all(12),
        margin: const EdgeInsets.only(bottom: 16),
        decoration: BoxDecoration(
          color: color.withOpacity(0.08),
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: color.withOpacity(0.2)),
        ),
        child: Text(content,
            style: const TextStyle(
                color: Colors.white, fontSize: 14, height: 1.6)),
      ),
    ],
  );
}

class _SectionTitle extends StatelessWidget {
  final String title;
  final Color color;
  const _SectionTitle(this.title, this.color);

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Row(
      children: [
        Container(width: 3, height: 16,
            decoration: BoxDecoration(
                color: color, borderRadius: BorderRadius.circular(2))),
        const SizedBox(width: 8),
        Text(title,
            style: TextStyle(
                color: color, fontSize: 14, fontWeight: FontWeight.w600)),
      ],
    ),
  );
}

class _ErrorBox extends StatelessWidget {
  final String message;
  const _ErrorBox(this.message);

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(12),
    margin: const EdgeInsets.only(bottom: 16),
    decoration: BoxDecoration(
      color: Colors.red.withOpacity(0.1),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: Colors.red.withOpacity(0.3)),
    ),
    child: Row(
      children: [
        const Icon(Icons.error_outline, color: Colors.red, size: 18),
        const SizedBox(width: 8),
        Expanded(
            child: Text(message,
                style: const TextStyle(color: Colors.red, fontSize: 13))),
      ],
    ),
  );
}

class _VocabTile extends StatelessWidget {
  final ExplainVocabItem v;
  const _VocabTile(this.v);

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: Colors.purple.withOpacity(0.08),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: Colors.purple.withOpacity(0.2)),
    ),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Text(v.word,
            style: const TextStyle(
                color: Colors.white,
                fontSize: 16,
                fontWeight: FontWeight.bold)),
        if (v.type != null) ...[
          const SizedBox(width: 8),
          Text(v.type!,
              style: TextStyle(color: Colors.grey.shade500, fontSize: 12)),
        ],
      ]),
      if (v.meaning != null)
        Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(v.meaning!,
                style: const TextStyle(color: Colors.white70, fontSize: 13))),
    ]),
  );
}

class _GrammarTile extends StatelessWidget {
  final ExplainGrammarPoint g;
  const _GrammarTile(this.g);

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: Colors.orange.withOpacity(0.08),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: Colors.orange.withOpacity(0.2)),
    ),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (g.point != null)
        Text(g.point!,
            style: const TextStyle(
                color: Colors.white,
                fontSize: 14,
                fontWeight: FontWeight.w600)),
      if (g.explanation != null)
        Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(g.explanation!,
                style: const TextStyle(color: Colors.white70, fontSize: 13, height: 1.5))),
    ]),
  );
}

class _LegacyVocabTile extends StatelessWidget {
  final VocabularyWord v;
  const _LegacyVocabTile(this.v);

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: Colors.purple.withOpacity(0.08),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: Colors.purple.withOpacity(0.2)),
    ),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Text(v.word,
            style: const TextStyle(
                color: Colors.white,
                fontSize: 16,
                fontWeight: FontWeight.bold)),
        if (v.romanization != null) ...[
          const SizedBox(width: 8),
          Text(v.romanization!,
              style: TextStyle(
                  color: Colors.blue.shade400,
                  fontSize: 13,
                  fontStyle: FontStyle.italic)),
        ],
      ]),
      Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Text(v.meaning,
              style: const TextStyle(color: Colors.white70, fontSize: 13))),
    ]),
  );
}