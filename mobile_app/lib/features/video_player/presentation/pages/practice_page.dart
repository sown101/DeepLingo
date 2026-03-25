import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'package:youtube_player_flutter/youtube_player_flutter.dart';

import '../../domain/entities/subtitle.dart';
import '../../../home/domain/entities/video.dart';
import '../../../../widgets/ruby_text_widget.dart';
import '../../../../core/constants/api_constants.dart';

enum PracticeMode { dictationEasy, dictationHard, shadowing }

enum ShadowingStep { idle, listening, recording, processing, result }

// ─────────────────────────────────────────────────────────────────────────────
// SHADOWING MODELS
// ─────────────────────────────────────────────────────────────────────────────

class PhonemeResult {
  final String phoneme;
  final double accuracyScore;
  PhonemeResult({required this.phoneme, required this.accuracyScore});
  factory PhonemeResult.fromJson(Map<String, dynamic> j) => PhonemeResult(
    phoneme: j['phoneme'] as String,
    accuracyScore: (j['accuracy_score'] as num).toDouble(),
  );
}

class WordResult {
  final String word;
  final double accuracyScore;
  final String errorType;
  final List<PhonemeResult> phonemes;
  WordResult({
    required this.word,
    required this.accuracyScore,
    required this.errorType,
    required this.phonemes,
  });
  factory WordResult.fromJson(Map<String, dynamic> j) => WordResult(
    word: j['word'] as String,
    accuracyScore: (j['accuracy_score'] as num).toDouble(),
    errorType: j['error_type'] as String,
    phonemes: (j['phonemes'] as List)
        .map((p) => PhonemeResult.fromJson(p as Map<String, dynamic>))
        .toList(),
  );

  Color get color {
    if (errorType == 'Omission') return const Color(0xFF9E9E9E);
    if (errorType == 'Insertion') return const Color(0xFFFF9800);
    if (accuracyScore >= 80) return const Color(0xFF4CAF50);
    if (accuracyScore >= 55) return const Color(0xFFFFC107);
    return const Color(0xFFF44336);
  }
}

class ShadowingScoreResult {
  final double accuracyScore;
  final double fluencyScore;
  final double completenessScore;
  final double pronunciationScore;
  final List<WordResult> words;
  final String recognizedText;
  final String feedback;
  ShadowingScoreResult({
    required this.accuracyScore,
    required this.fluencyScore,
    required this.completenessScore,
    required this.pronunciationScore,
    required this.words,
    required this.recognizedText,
    required this.feedback,
  });
  factory ShadowingScoreResult.fromJson(Map<String, dynamic> j) =>
      ShadowingScoreResult(
        accuracyScore: (j['accuracy_score'] as num).toDouble(),
        fluencyScore: (j['fluency_score'] as num).toDouble(),
        completenessScore: (j['completeness_score'] as num).toDouble(),
        pronunciationScore: (j['pronunciation_score'] as num).toDouble(),
        words: (j['words'] as List)
            .map((w) => WordResult.fromJson(w as Map<String, dynamic>))
            .toList(),
        recognizedText: j['recognized_text'] as String,
        feedback: j['feedback'] as String,
      );
}

// ─────────────────────────────────────────────────────────────────────────────
// PAGE
// ─────────────────────────────────────────────────────────────────────────────

class PracticePage extends StatefulWidget {
  final String videoId;
  final Video? video;
  final List<Subtitle> subtitles;
  final String language; // zh | ja | ko | en

  const PracticePage({
    super.key,
    required this.videoId,
    required this.subtitles,
    this.video,
    this.language = 'zh',
  });

  @override
  State<PracticePage> createState() => _PracticePageState();
}

class _PracticePageState extends State<PracticePage> {
  PracticeMode? _selectedMode;

  late YoutubePlayerController _controller;
  bool _playerReady = false;

  bool _practiceStarted = false;
  int _currentIdx = -1;
  bool _inputVisible = false;
  bool _showResult = false;
  bool _isCorrect = false;

  final TextEditingController _inputCtrl = TextEditingController();
  bool _showHint = false;

  List<String> _scrambledWords = [];
  List<String> _selectedWords = [];

  double _playbackSpeed = 1.0;
  int _repeatCount = 1;
  int _currentRepeat = 0;
  int _seekingToIdx = -1;

  int _correctCount = 0;
  int _totalAnswered = 0;

  // ── Shadowing state ──────────────────────────────────────────────────────
  final AudioRecorder _recorder = AudioRecorder();
  ShadowingStep _shadowStep = ShadowingStep.idle;
  ShadowingScoreResult? _shadowResult;
  String? _shadowError;

  List<Subtitle> get _practiceSubtitles =>
      widget.subtitles.where((s) => s.text.trim().isNotEmpty).toList();

  Subtitle? get _currentSubtitle =>
      _currentIdx >= 0 && _currentIdx < _practiceSubtitles.length
          ? _practiceSubtitles[_currentIdx]
          : null;

  @override
  void initState() {
    super.initState();
    _initPlayer();
  }

  void _initPlayer() {
    _controller = YoutubePlayerController(
      initialVideoId: widget.videoId,
      flags: const YoutubePlayerFlags(
        autoPlay: false,
        mute: false,
        enableCaption: false,
      ),
    )..addListener(_playerListener);
  }

  // ─────────────────────────────────────────────────────────────────────────
  // PLAYER LISTENER
  // ─────────────────────────────────────────────────────────────────────────
  void _playerListener() {
    if (!mounted || !_playerReady || !_practiceStarted) return;

    final pos = _controller.value.position.inMilliseconds / 1000.0;

    if (_seekingToIdx >= 0) {
      final target = _practiceSubtitles[_seekingToIdx];
      if (pos >= target.startTime && pos < target.endTime - 0.1) {
        setState(() => _seekingToIdx = -1);
      }
      return;
    }

    int activeIdx = -1;
    for (int i = 0; i < _practiceSubtitles.length; i++) {
      final s = _practiceSubtitles[i];
      if (pos >= s.startTime && pos < s.endTime) {
        activeIdx = i;
        break;
      }
    }

    if (activeIdx >= 0 && activeIdx != _currentIdx) {
      setState(() {
        _currentIdx = activeIdx;
        _inputVisible = true;
        _showResult = false;
        _showHint = false;
        _inputCtrl.clear();
        _selectedWords = [];
        _currentRepeat = 0;
        // Reset shadowing
        _shadowStep = ShadowingStep.listening;
        _shadowResult = null;
        _shadowError = null;
      });
      if (_selectedMode == PracticeMode.dictationEasy) _buildScramble();
      return;
    }

    if (_currentIdx < 0 || _showResult) return;
    final sub = _practiceSubtitles[_currentIdx];
    if (pos < sub.endTime - 0.15) return;

    _controller.pause();

    if (_selectedMode == PracticeMode.shadowing) {
      // Câu kết thúc → bắt đầu ghi âm
      _startRecording();
      return;
    }

    if (_currentRepeat + 1 < _repeatCount) {
      final nextRepeat = _currentRepeat + 1;
      setState(() {
        _currentRepeat = nextRepeat;
        _seekingToIdx = _currentIdx;
      });
      _controller.seekTo(
          Duration(milliseconds: (sub.startTime * 1000).toInt()));
      Future.delayed(const Duration(milliseconds: 200), () {
        if (mounted) _controller.play();
      });
    }
  }

  // ─────────────────────────────────────────────────────────────────────────
  // START / NAVIGATION
  // ─────────────────────────────────────────────────────────────────────────

  void _startPractice(PracticeMode mode) {
    setState(() {
      _selectedMode = mode;
      _practiceStarted = true;
      _currentIdx = -1;
      _currentRepeat = 0;
      _correctCount = 0;
      _totalAnswered = 0;
      _inputVisible = false;
      _showResult = false;
      _seekingToIdx = -1;
      _shadowStep = ShadowingStep.idle;
      _shadowResult = null;
    });
    _controller.setPlaybackRate(_playbackSpeed);
    final firstSub = _practiceSubtitles.first;
    _controller.seekTo(
        Duration(milliseconds: (firstSub.startTime * 1000).toInt()));
    Future.delayed(const Duration(milliseconds: 300), () {
      if (mounted) _controller.play();
    });
  }

  void _continueToNext() {
    if (_currentIdx >= _practiceSubtitles.length - 1) {
      _showFinalResult();
      return;
    }
    final nextSub = _practiceSubtitles[_currentIdx + 1];
    setState(() {
      _seekingToIdx = _currentIdx + 1;
      _showResult = false;
      _shadowStep = ShadowingStep.idle;
      _shadowResult = null;
    });
    _controller.seekTo(
        Duration(milliseconds: (nextSub.startTime * 1000).toInt()));
    Future.delayed(const Duration(milliseconds: 200), () {
      if (mounted) _controller.play();
    });
  }

  void _replayCurrent() {
    if (_currentIdx < 0) return;
    final sub = _practiceSubtitles[_currentIdx];
    setState(() {
      _seekingToIdx = _currentIdx;
      _showResult = false;
      _currentRepeat = 0;
      _shadowStep = ShadowingStep.idle;
      _shadowResult = null;
    });
    _controller.seekTo(
        Duration(milliseconds: (sub.startTime * 1000).toInt()));
    Future.delayed(const Duration(milliseconds: 200), () {
      if (mounted) _controller.play();
    });
  }

  // ─────────────────────────────────────────────────────────────────────────
  // SHADOWING — RECORD + SCORE
  // ─────────────────────────────────────────────────────────────────────────

  Future<void> _startRecording() async {
    if (!await _recorder.hasPermission()) {
      setState(() {
        _shadowError = 'Cần quyền microphone. Vào Settings để cấp quyền.';
        _shadowStep = ShadowingStep.idle;
        _showResult = true;
      });
      return;
    }
    final dir = await getTemporaryDirectory();
    final path =
        '${dir.path}/shadow_${DateTime.now().millisecondsSinceEpoch}.m4a';
    await _recorder.start(
      const RecordConfig(encoder: AudioEncoder.aacLc, sampleRate: 16000),
      path: path,
    );
    setState(() => _shadowStep = ShadowingStep.recording);
  }

  Future<void> _stopAndScore() async {
    final path = await _recorder.stop();
    if (path == null) {
      setState(() {
        _shadowError = 'Không lưu được audio.';
        _shadowStep = ShadowingStep.idle;
        _showResult = true;
      });
      return;
    }
    setState(() => _shadowStep = ShadowingStep.processing);

    try {
      final req = http.MultipartRequest(
        'POST',
        Uri.parse('${ApiConstants.baseUrl}/shadowing/score'),
      );
      req.fields['reference_text'] = _currentSubtitle?.text ?? '';
      req.fields['language'] = widget.language;
      req.files.add(await http.MultipartFile.fromPath('audio', path));

      final streamed = await req.send().timeout(const Duration(seconds: 20));
      final body = await streamed.stream.bytesToString();

      if (streamed.statusCode == 200) {
        final result = ShadowingScoreResult.fromJson(
            jsonDecode(body) as Map<String, dynamic>);
        // tính điểm vào tổng
        final passed = result.pronunciationScore >= 70;
        setState(() {
          _shadowResult = result;
          _shadowStep = ShadowingStep.result;
          _showResult = true;
          _isCorrect = passed;
          _totalAnswered++;
          if (passed) _correctCount++;
        });
      } else {
        final msg =
            (jsonDecode(body) as Map<String, dynamic>)['detail'] ?? 'Lỗi API';
        setState(() {
          _shadowError = msg.toString();
          _shadowStep = ShadowingStep.result;
          _showResult = true;
        });
      }
    } catch (e) {
      setState(() {
        _shadowError = 'Lỗi kết nối: $e';
        _shadowStep = ShadowingStep.result;
        _showResult = true;
      });
    } finally {
      try {
        File(path).deleteSync();
      } catch (_) {}
    }
  }

  // ─────────────────────────────────────────────────────────────────────────
  // SCRAMBLE / CHECK
  // ─────────────────────────────────────────────────────────────────────────

  void _buildScramble() {
    final words = (_currentSubtitle?.text ?? '')
        .replaceAll(RegExp(r'[，。！？；：、「」『』（）《》…—～·]'), ' ')
        .split(RegExp(r'\s+'))
        .where((w) => w.isNotEmpty)
        .toList();
    final shuffled = List<String>.from(words)..shuffle(Random());
    setState(() {
      _scrambledWords = shuffled;
      _selectedWords = [];
    });
  }

  void _tapWord(String word) => setState(() {
    _scrambledWords.remove(word);
    _selectedWords.add(word);
  });

  void _untapWord(int idx) {
    final word = _selectedWords.removeAt(idx);
    setState(() => _scrambledWords.add(word));
  }

  void _checkAnswer() {
    if (_currentIdx < 0) return;
    final answer = _selectedMode == PracticeMode.dictationEasy
        ? _selectedWords.join(' ')
        : _inputCtrl.text.trim();
    final sub = _practiceSubtitles[_currentIdx];
    final target = sub.text
        .replaceAll(RegExp(r'[，。！？；：、「」『』（）《》…—～·\s]'), '')
        .toLowerCase();
    final clean = answer
        .replaceAll(RegExp(r'[，。！？；：、「」『』（）《》…—～·\s]'), '')
        .toLowerCase();
    setState(() {
      _showResult = true;
      _isCorrect = clean.isNotEmpty && clean == target;
      _totalAnswered++;
      if (_isCorrect) _correctCount++;
    });
  }

  void _showFinalResult() {
    showDialog(
      context: context,
      barrierDismissible: false,
      builder: (_) => _FinalResultDialog(
        correct: _correctCount,
        total: _totalAnswered,
        onRestart: () {
          Navigator.pop(context);
          _startPractice(_selectedMode!);
        },
        onExit: () {
          Navigator.pop(context);
          Navigator.pop(context);
        },
      ),
    );
  }

  String get _hintText {
    final chars = (_currentSubtitle?.text ?? '').characters.toList();
    return chars
        .asMap()
        .entries
        .map((e) => e.key % 2 == 0 ? e.value : '_')
        .join('');
  }

  bool get _canSubmit => _selectedMode == PracticeMode.dictationEasy
      ? _selectedWords.isNotEmpty
      : _inputCtrl.text.trim().isNotEmpty;

  @override
  void dispose() {
    _controller.dispose();
    _inputCtrl.dispose();
    _recorder.dispose();
    super.dispose();
  }

  // ─────────────────────────────────────────────────────────────────────────
  // BUILD
  // ─────────────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    return YoutubePlayerBuilder(
      onExitFullScreen: () =>
          SystemChrome.setPreferredOrientations(DeviceOrientation.values),
      player: YoutubePlayer(
        controller: _controller,
        showVideoProgressIndicator: false,
        onReady: () => setState(() => _playerReady = true),
      ),
      builder: (context, player) => PopScope(
        // FIX: Intercept back button
        canPop: _selectedMode == null, // chỉ cho pop khi ở màn chọn mode
        onPopInvoked: (didPop) {
          if (didPop) return; // đã pop rồi thì thôi
          if (_selectedMode != null) {
            // Đang luyện tập → về màn chọn chế độ, KHÔNG thoát
            _controller.pause();
            setState(() {
              _selectedMode = null;
              _practiceStarted = false;
              _currentIdx = -1;
              _inputVisible = false;
              _showResult = false;
              _shadowStep = ShadowingStep.idle;
              _shadowResult = null;
            });
          }
        },
        child: Scaffold(
          backgroundColor: const Color(0xFF0F1117),
          appBar: _buildAppBar(),
          body: Column(
            children: [
              ClipRRect(
                borderRadius:
                const BorderRadius.vertical(bottom: Radius.circular(16)),
                child: SizedBox(height: 200, child: player),
              ),
              Expanded(
                child: _selectedMode == null
                    ? _buildModeSelector()
                    : _buildPracticeBody(),
              ),
            ],
          ),
        ),
      ),
    );
  }

  AppBar _buildAppBar() {
    return AppBar(
      backgroundColor: const Color(0xFF0F1117),
      foregroundColor: Colors.white,
      // FIX: Khi đang luyện tập, back button sẽ về mode selector
      leading: _selectedMode != null
          ? IconButton(
        icon: const Icon(Icons.arrow_back_rounded),
        onPressed: () {
          _controller.pause();
          setState(() {
            _selectedMode = null;
            _practiceStarted = false;
            _currentIdx = -1;
            _inputVisible = false;
            _showResult = false;
            _shadowStep = ShadowingStep.idle;
            _shadowResult = null;
          });
        },
      )
          : null, // default back button khi ở mode selector
      title: Text(
        _selectedMode == null ? 'Luyện tập' : _modeLabel(_selectedMode!),
        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
      ),
      actions: [
        if (_practiceStarted)
          Padding(
            padding: const EdgeInsets.only(right: 16),
            child: Center(
              child: Text(
                '${_currentIdx + 1} / ${_practiceSubtitles.length}',
                style: TextStyle(color: Colors.grey.shade400, fontSize: 13),
              ),
            ),
          ),
      ],
    );
  }

  // ── Mode selector ────────────────────────────────────────────────────────

  Widget _buildModeSelector() {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const SizedBox(height: 8),
          Text('Chọn chế độ luyện tập',
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 22,
                  fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          Text(
            '${_practiceSubtitles.length} câu • ${widget.video?.title ?? ''}',
            style: TextStyle(color: Colors.grey.shade500, fontSize: 13),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
          const SizedBox(height: 32),
          _ModeCard(
            icon: Icons.view_module_rounded,
            color: const Color(0xFF4CAF50),
            title: 'Nghe chép — Dễ',
            subtitle: 'Sắp xếp các từ thành câu đúng',
            onTap: () => _showDictationSettings(PracticeMode.dictationEasy),
          ),
          const SizedBox(height: 16),
          _ModeCard(
            icon: Icons.edit_rounded,
            color: const Color(0xFF2196F3),
            title: 'Nghe chép — Khó',
            subtitle: 'Tự nhập câu, có gợi ý nếu cần',
            onTap: () => _showDictationSettings(PracticeMode.dictationHard),
          ),
          const SizedBox(height: 16),
          // Shadowing — ĐÃ BẬT
          _ModeCard(
            icon: Icons.mic_rounded,
            color: const Color(0xFFFF5722),
            title: 'Shadowing',
            subtitle: 'Nói theo câu, chấm điểm từng âm tiết',
            onTap: () => _startPractice(PracticeMode.shadowing),
          ),
        ],
      ),
    );
  }

  void _showDictationSettings(PracticeMode mode) {
    showModalBottomSheet(
      context: context,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => _SettingsSheet(
        mode: mode,
        initialSpeed: _playbackSpeed,
        initialRepeat: _repeatCount,
        onStart: (speed, repeat) {
          setState(() {
            _playbackSpeed = speed;
            _repeatCount = repeat;
          });
          Navigator.pop(context);
          _startPractice(mode);
        },
      ),
    );
  }

  // ── Practice body ────────────────────────────────────────────────────────

  Widget _buildPracticeBody() {
    return Column(
      children: [
        LinearProgressIndicator(
          value: _currentIdx < 0
              ? 0
              : (_currentIdx + 1) / _practiceSubtitles.length,
          backgroundColor: Colors.grey.shade800,
          valueColor:
          const AlwaysStoppedAnimation<Color>(Color(0xFF2196F3)),
          minHeight: 3,
        ),
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Column(
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    _ScoreChip(
                        correct: _correctCount, total: _totalAnswered),
                    Row(
                      children: [
                        Icon(Icons.speed,
                            size: 14, color: Colors.grey.shade500),
                        const SizedBox(width: 4),
                        Text('${_playbackSpeed}x',
                            style: TextStyle(
                                color: Colors.grey.shade400, fontSize: 12)),
                        if (_selectedMode != PracticeMode.shadowing) ...[
                          const SizedBox(width: 12),
                          Icon(Icons.repeat,
                              size: 14, color: Colors.grey.shade500),
                          const SizedBox(width: 4),
                          Text('×$_repeatCount',
                              style: TextStyle(
                                  color: Colors.grey.shade400, fontSize: 12)),
                        ],
                      ],
                    ),
                  ],
                ),
                const SizedBox(height: 20),
                if (!_inputVisible)
                  _buildWaitingState()
                else if (_selectedMode == PracticeMode.shadowing)
                  _buildShadowingPanel()
                else if (!_showResult)
                    _buildActiveInput()
                  else
                    _buildResultState(),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildWaitingState() {
    return Container(
      padding: const EdgeInsets.all(32),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        children: [
          Icon(
            _selectedMode == PracticeMode.shadowing
                ? Icons.mic_none_rounded
                : Icons.play_circle_outline,
            size: 48,
            color: Colors.grey.shade600,
          ),
          const SizedBox(height: 12),
          Text(
            _selectedMode == PracticeMode.shadowing
                ? 'Lắng nghe câu...'
                : 'Video đang chạy...',
            style: TextStyle(color: Colors.grey.shade500, fontSize: 14),
          ),
          const SizedBox(height: 4),
          Text(
            _selectedMode == PracticeMode.shadowing
                ? 'Sau đó đọc lại câu vừa nghe'
                : 'Phần nhập sẽ hiện khi câu bắt đầu',
            style: TextStyle(color: Colors.grey.shade700, fontSize: 12),
          ),
        ],
      ),
    );
  }

  // ─────────────────────────────────────────────────────────────────────────
  // SHADOWING PANEL
  // ─────────────────────────────────────────────────────────────────────────

  Widget _buildShadowingPanel() {
    return switch (_shadowStep) {
      ShadowingStep.idle      => _buildWaitingState(),
      ShadowingStep.listening => _buildShadowListening(),
      ShadowingStep.recording => _buildShadowRecording(),
      ShadowingStep.processing => _buildShadowProcessing(),
      ShadowingStep.result    => _buildShadowResult(),
    };
  }

  Widget _buildShadowListening() {
    final sub = _currentSubtitle;
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: Colors.blue.withOpacity(0.08),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.blue.withOpacity(0.2)),
      ),
      child: Column(
        children: [
          const Icon(Icons.hearing_rounded, color: Colors.blue, size: 40),
          const SizedBox(height: 10),
          const Text('Đang phát câu...',
              style: TextStyle(
                  color: Colors.blue,
                  fontSize: 15,
                  fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Text(
            'Câu #${sub?.sequenceNumber ?? ''} — lắng nghe rồi đọc lại',
            style: TextStyle(color: Colors.grey.shade400, fontSize: 13),
          ),
          const SizedBox(height: 16),
          // Hiện text câu để user xem trong khi nghe
          if (sub != null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFF1A1D26),
                borderRadius: BorderRadius.circular(10),
              ),
              child: SubtitleRubyText(
                text: sub.text,
                romanization: sub.getRomanization(sourceLanguage: ''),
                charFontSize: 18,
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildShadowRecording() {
    return Container(
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        color: Colors.red.withOpacity(0.08),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.red.withOpacity(0.3)),
      ),
      child: Column(
        children: [
          _PulsingMic(),
          const SizedBox(height: 14),
          const Text('Đang ghi âm...',
              style: TextStyle(
                  color: Colors.red,
                  fontSize: 16,
                  fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Text(
            _currentSubtitle?.text ?? '',
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.grey.shade400, fontSize: 14),
          ),
          const SizedBox(height: 20),
          SizedBox(
            width: double.infinity,
            child: ElevatedButton.icon(
              onPressed: _stopAndScore,
              icon: const Icon(Icons.stop_circle_rounded),
              label: const Text('Dừng & chấm điểm'),
              style: ElevatedButton.styleFrom(
                backgroundColor: Colors.red,
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12)),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildShadowProcessing() {
    return const Center(
      child: Padding(
        padding: EdgeInsets.all(40),
        child: Column(
          children: [
            CircularProgressIndicator(color: Color(0xFF2196F3)),
            SizedBox(height: 16),
            Text('Đang chấm điểm phát âm...',
                style: TextStyle(color: Colors.grey, fontSize: 14)),
          ],
        ),
      ),
    );
  }

  Widget _buildShadowResult() {
    final isLast = _currentIdx >= _practiceSubtitles.length - 1;

    // Lỗi
    if (_shadowError != null) {
      return Column(
        children: [
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: Colors.orange.withOpacity(0.1),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: Colors.orange.withOpacity(0.3)),
            ),
            child: Row(
              children: [
                const Icon(Icons.warning_rounded,
                    color: Colors.orange, size: 22),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(_shadowError!,
                      style: const TextStyle(
                          color: Colors.orange, fontSize: 13)),
                ),
              ],
            ),
          ),
          const SizedBox(height: 20),
          _buildShadowActions(isLast),
        ],
      );
    }

    final r = _shadowResult!;
    return Column(
      children: [
        // Score ring
        _ShadowScoreRing(score: r.pronunciationScore),
        const SizedBox(height: 16),

        // 3 bars
        _ShadowScoreBars(result: r),
        const SizedBox(height: 16),

        // Word highlight
        _ShadowWordHighlight(words: r.words),
        const SizedBox(height: 16),

        // Feedback
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: Colors.blue.withOpacity(0.08),
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: Colors.blue.withOpacity(0.2)),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Icon(Icons.tips_and_updates_rounded,
                  color: Colors.blue, size: 18),
              const SizedBox(width: 10),
              Expanded(
                child: Text(r.feedback,
                    style: TextStyle(
                        color: Colors.blue.shade200, fontSize: 13)),
              ),
            ],
          ),
        ),
        const SizedBox(height: 20),
        _buildShadowActions(isLast),
      ],
    );
  }

  Widget _buildShadowActions(bool isLast) {
    return Row(
      children: [
        Expanded(
          child: OutlinedButton.icon(
            onPressed: _replayCurrent,
            icon: const Icon(Icons.replay, size: 16),
            label: const Text('Nghe lại'),
            style: OutlinedButton.styleFrom(
              foregroundColor: Colors.grey.shade400,
              side: BorderSide(color: Colors.grey.shade700),
              padding: const EdgeInsets.symmetric(vertical: 12),
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          flex: 2,
          child: ElevatedButton(
            onPressed: isLast ? _showFinalResult : _continueToNext,
            style: ElevatedButton.styleFrom(
              backgroundColor: const Color(0xFF2196F3),
              foregroundColor: Colors.white,
              padding: const EdgeInsets.symmetric(vertical: 12),
              shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12)),
            ),
            child: Text(
              isLast ? 'Xem kết quả' : 'Câu tiếp →',
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
          ),
        ),
      ],
    );
  }

  // ─────────────────────────────────────────────────────────────────────────
  // DICTATION PANELS (không đổi)
  // ─────────────────────────────────────────────────────────────────────────

  Widget _buildActiveInput() {
    final sub = _currentSubtitle;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (sub != null) _buildSentenceHeader(sub),
        const SizedBox(height: 12),
        if (_selectedMode == PracticeMode.dictationEasy)
          _buildEasyInput()
        else
          _buildHardInput(),
        const SizedBox(height: 14),
        Row(
          children: [
            OutlinedButton.icon(
              onPressed: _replayCurrent,
              icon: const Icon(Icons.replay_rounded, size: 16),
              label: const Text('Nghe lại'),
              style: OutlinedButton.styleFrom(
                foregroundColor: Colors.grey.shade400,
                side: BorderSide(color: Colors.grey.shade700),
                padding: const EdgeInsets.symmetric(
                    vertical: 14, horizontal: 12),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: ElevatedButton(
                onPressed: _canSubmit ? _checkAnswer : null,
                style: ElevatedButton.styleFrom(
                  backgroundColor: _canSubmit
                      ? const Color(0xFF2196F3)
                      : const Color(0xFF252836),
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                child: Text(
                  _canSubmit ? 'Kiểm tra' : 'Nhập câu trả lời...',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildSentenceHeader(Subtitle sub) {
    return Row(
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
          decoration: BoxDecoration(
            color: Colors.blue.withOpacity(0.15),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.hearing_rounded, size: 14, color: Colors.blue),
              const SizedBox(width: 6),
              Text(
                'Câu #${sub.sequenceNumber} — nhập ngay!',
                style: const TextStyle(
                    color: Colors.blue,
                    fontSize: 12,
                    fontWeight: FontWeight.w600),
              ),
            ],
          ),
        ),
        const Spacer(),
        if (_repeatCount > 1)
          Text(
            'Lần ${_currentRepeat + 1}/$_repeatCount',
            style: TextStyle(color: Colors.grey.shade600, fontSize: 11),
          ),
      ],
    );
  }

  Widget _buildEasyInput() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: double.infinity,
          constraints: const BoxConstraints(minHeight: 64),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: const Color(0xFF1A1D26),
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
                color: _selectedWords.isEmpty
                    ? Colors.grey.shade800
                    : Colors.blue.shade700),
          ),
          child: _selectedWords.isEmpty
              ? Center(
              child: Text('Chọn các từ bên dưới',
                  style: TextStyle(
                      color: Colors.grey.shade600, fontSize: 13)))
              : Wrap(
            spacing: 8,
            runSpacing: 8,
            children: _selectedWords
                .asMap()
                .entries
                .map((e) => _WordChip(
              word: e.value,
              selected: true,
              onTap: () => _untapWord(e.key),
            ))
                .toList(),
          ),
        ),
        const SizedBox(height: 12),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: _scrambledWords
              .map((w) => _WordChip(
            word: w,
            selected: false,
            onTap: () => _tapWord(w),
          ))
              .toList(),
        ),
      ],
    );
  }

  Widget _buildHardInput() {
    return Column(
      children: [
        if (_showHint) ...[
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(12),
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: Colors.amber.withOpacity(0.1),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: Colors.amber.withOpacity(0.4)),
            ),
            child: Text(_hintText,
                style: TextStyle(
                    color: Colors.amber.shade300,
                    fontSize: 16,
                    letterSpacing: 2,
                    fontWeight: FontWeight.w500)),
          ),
        ],
        TextField(
          controller: _inputCtrl,
          autofocus: true,
          style: const TextStyle(color: Colors.white, fontSize: 16),
          decoration: InputDecoration(
            hintText: 'Nhập câu bạn vừa nghe...',
            hintStyle: TextStyle(color: Colors.grey.shade600),
            filled: true,
            fillColor: const Color(0xFF1A1D26),
            border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide(color: Colors.grey.shade700)),
            enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide(color: Colors.grey.shade700)),
            focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide:
                const BorderSide(color: Color(0xFF2196F3), width: 2)),
            suffixIcon: !_showHint
                ? TextButton(
              onPressed: () => setState(() => _showHint = true),
              child: Text('Gợi ý',
                  style: TextStyle(
                      color: Colors.amber.shade400, fontSize: 12)),
            )
                : null,
          ),
          onSubmitted: (_) => _canSubmit ? _checkAnswer() : null,
        ),
      ],
    );
  }

  Widget _buildResultState() {
    final sub = _currentSubtitle;
    if (sub == null) return const SizedBox.shrink();
    final isLast = _currentIdx >= _practiceSubtitles.length - 1;
    return Column(
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: _isCorrect
                ? Colors.green.withOpacity(0.15)
                : Colors.red.withOpacity(0.12),
            borderRadius: BorderRadius.circular(16),
            border: Border.all(
              color: _isCorrect
                  ? Colors.green.withOpacity(0.4)
                  : Colors.red.withOpacity(0.3),
            ),
          ),
          child: Row(
            children: [
              Icon(
                _isCorrect
                    ? Icons.check_circle_rounded
                    : Icons.cancel_rounded,
                color: _isCorrect ? Colors.green : Colors.red.shade400,
                size: 28,
              ),
              const SizedBox(width: 12),
              Text(
                _isCorrect ? 'Chính xác! 🎉' : 'Chưa đúng',
                style: TextStyle(
                  color: _isCorrect ? Colors.green : Colors.red.shade300,
                  fontSize: 18,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: const Color(0xFF1A1D26),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Câu đúng:',
                  style:
                  TextStyle(color: Colors.grey.shade500, fontSize: 12)),
              const SizedBox(height: 8),
              SubtitleRubyText(
                text: sub.text,
                romanization: sub.getRomanization(sourceLanguage: ''),
                charFontSize: 18,
              ),
              if (sub.getTranslation('vi') != null) ...[
                const SizedBox(height: 8),
                Text(sub.getTranslation('vi')!,
                    style: TextStyle(
                        color: Colors.grey.shade400, fontSize: 14)),
              ],
            ],
          ),
        ),
        const SizedBox(height: 20),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _replayCurrent,
                icon: const Icon(Icons.replay, size: 16),
                label: const Text('Nghe lại'),
                style: OutlinedButton.styleFrom(
                  foregroundColor: Colors.grey.shade400,
                  side: BorderSide(color: Colors.grey.shade700),
                  padding: const EdgeInsets.symmetric(vertical: 12),
                ),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              flex: 2,
              child: ElevatedButton(
                onPressed: isLast ? _showFinalResult : _continueToNext,
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF2196F3),
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                child: Text(
                  isLast ? 'Xem kết quả' : 'Câu tiếp →',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
            ),
          ],
        ),
      ],
    );
  }

  String _modeLabel(PracticeMode m) => switch (m) {
    PracticeMode.dictationEasy => 'Nghe chép — Dễ',
    PracticeMode.dictationHard => 'Nghe chép — Khó',
    PracticeMode.shadowing => 'Shadowing',
  };
}

// ─────────────────────────────────────────────────────────────────────────────
// SHADOWING RESULT WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _ShadowScoreRing extends StatelessWidget {
  final double score;
  const _ShadowScoreRing({required this.score});

  Color get _color {
    if (score >= 85) return const Color(0xFF4CAF50);
    if (score >= 65) return const Color(0xFFFFC107);
    return const Color(0xFFF44336);
  }

  @override
  Widget build(BuildContext context) {
    final emoji = score >= 85 ? '🎉' : score >= 65 ? '💪' : '📚';
    return Center(
      child: Container(
        width: 110,
        height: 110,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: _color, width: 5),
          color: _color.withOpacity(0.1),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text(emoji, style: const TextStyle(fontSize: 22)),
            Text('${score.round()}',
                style: TextStyle(
                    color: _color,
                    fontSize: 28,
                    fontWeight: FontWeight.bold)),
            Text('/ 100',
                style:
                TextStyle(color: _color.withOpacity(0.7), fontSize: 11)),
          ],
        ),
      ),
    );
  }
}

class _ShadowScoreBars extends StatelessWidget {
  final ShadowingScoreResult result;
  const _ShadowScoreBars({required this.result});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        children: [
          _Bar('Phát âm', result.accuracyScore, const Color(0xFF2196F3)),
          const SizedBox(height: 8),
          _Bar('Lưu loát', result.fluencyScore, const Color(0xFF9C27B0)),
          const SizedBox(height: 8),
          _Bar('Đầy đủ', result.completenessScore, const Color(0xFF00BCD4)),
        ],
      ),
    );
  }
}

class _Bar extends StatelessWidget {
  final String label;
  final double score;
  final Color color;
  const _Bar(this.label, this.score, this.color);

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        SizedBox(
          width: 60,
          child: Text(label,
              style:
              TextStyle(color: Colors.grey.shade400, fontSize: 12)),
        ),
        Expanded(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: score / 100,
              backgroundColor: Colors.grey.shade800,
              valueColor: AlwaysStoppedAnimation<Color>(color),
              minHeight: 8,
            ),
          ),
        ),
        const SizedBox(width: 8),
        SizedBox(
          width: 36,
          child: Text(score.round().toString(),
              textAlign: TextAlign.right,
              style: TextStyle(
                  color: color,
                  fontSize: 12,
                  fontWeight: FontWeight.w600)),
        ),
      ],
    );
  }
}

class _ShadowWordHighlight extends StatelessWidget {
  final List<WordResult> words;
  const _ShadowWordHighlight({required this.words});

  @override
  Widget build(BuildContext context) {
    if (words.isEmpty) return const SizedBox.shrink();
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Kết quả từng từ',
              style:
              TextStyle(color: Colors.grey.shade500, fontSize: 11)),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 10,
            children: words.map((w) => _WordTile(word: w)).toList(),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 12,
            children: [
              _Legend(color: const Color(0xFF4CAF50), label: '≥80 tốt'),
              _Legend(color: const Color(0xFFFFC107), label: '55–79 khá'),
              _Legend(color: const Color(0xFFF44336), label: '<55 sửa'),
              _Legend(color: const Color(0xFF9E9E9E), label: 'bỏ sót'),
            ],
          ),
        ],
      ),
    );
  }
}

class _WordTile extends StatelessWidget {
  final WordResult word;
  const _WordTile({required this.word});

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: word.phonemes.isEmpty
          ? null
          : () => showModalBottomSheet(
        context: context,
        backgroundColor: const Color(0xFF1A1D26),
        shape: const RoundedRectangleBorder(
            borderRadius:
            BorderRadius.vertical(top: Radius.circular(20))),
        builder: (_) => _PhonemeSheet(word: word),
      ),
      child: Container(
        padding:
        const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        decoration: BoxDecoration(
          color: word.color.withOpacity(0.12),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: word.color.withOpacity(0.5)),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(word.word,
                style: TextStyle(
                    color: word.color,
                    fontSize: 18,
                    fontWeight: FontWeight.w600)),
            Text('${word.accuracyScore.round()}',
                style: TextStyle(
                    color: word.color.withOpacity(0.8), fontSize: 10)),
          ],
        ),
      ),
    );
  }
}

class _PhonemeSheet extends StatelessWidget {
  final WordResult word;
  const _PhonemeSheet({required this.word});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(word.word,
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 24,
                  fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text('Điểm: ${word.accuracyScore.round()} — ${word.errorType}',
              style:
              TextStyle(color: Colors.grey.shade400, fontSize: 13)),
          const SizedBox(height: 20),
          Wrap(
            spacing: 10,
            runSpacing: 10,
            children: word.phonemes.map((ph) {
              final c = ph.accuracyScore >= 80
                  ? const Color(0xFF4CAF50)
                  : ph.accuracyScore >= 55
                  ? const Color(0xFFFFC107)
                  : const Color(0xFFF44336);
              return Container(
                padding: const EdgeInsets.symmetric(
                    horizontal: 12, vertical: 8),
                decoration: BoxDecoration(
                  color: c.withOpacity(0.12),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: c.withOpacity(0.5)),
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(ph.phoneme,
                        style: TextStyle(
                            color: c,
                            fontSize: 16,
                            fontWeight: FontWeight.w600)),
                    Text('${ph.accuracyScore.round()}',
                        style: TextStyle(
                            color: c.withOpacity(0.8), fontSize: 10)),
                  ],
                ),
              );
            }).toList(),
          ),
          const SizedBox(height: 16),
        ],
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  final Color color;
  final String label;
  const _Legend({required this.color, required this.label});

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
          width: 8,
          height: 8,
          decoration:
          BoxDecoration(color: color, shape: BoxShape.circle)),
      const SizedBox(width: 4),
      Text(label,
          style: TextStyle(
              color: Colors.grey.shade600, fontSize: 10)),
    ],
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// PULSING MIC ANIMATION
// ─────────────────────────────────────────────────────────────────────────────

class _PulsingMic extends StatefulWidget {
  const _PulsingMic();
  @override
  State<_PulsingMic> createState() => _PulsingMicState();
}

class _PulsingMicState extends State<_PulsingMic>
    with SingleTickerProviderStateMixin {
  late AnimationController _anim;
  late Animation<double> _scale;

  @override
  void initState() {
    super.initState();
    _anim = AnimationController(
        vsync: this, duration: const Duration(milliseconds: 800))
      ..repeat(reverse: true);
    _scale = Tween(begin: 1.0, end: 1.25)
        .animate(CurvedAnimation(parent: _anim, curve: Curves.easeInOut));
  }

  @override
  void dispose() {
    _anim.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ScaleTransition(
    scale: _scale,
    child: Container(
      width: 72,
      height: 72,
      decoration: BoxDecoration(
        color: Colors.red.withOpacity(0.15),
        shape: BoxShape.circle,
        border:
        Border.all(color: Colors.red.withOpacity(0.4), width: 2),
      ),
      child: const Icon(Icons.mic_rounded,
          color: Colors.red, size: 36),
    ),
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// SETTINGS SHEET
// ─────────────────────────────────────────────────────────────────────────────

class _SettingsSheet extends StatefulWidget {
  final PracticeMode mode;
  final double initialSpeed;
  final int initialRepeat;
  final void Function(double speed, int repeat) onStart;

  const _SettingsSheet({
    required this.mode,
    required this.initialSpeed,
    required this.initialRepeat,
    required this.onStart,
  });

  @override
  State<_SettingsSheet> createState() => _SettingsSheetState();
}

class _SettingsSheetState extends State<_SettingsSheet> {
  late double _speed;
  late int _repeat;

  @override
  void initState() {
    super.initState();
    _speed = widget.initialSpeed;
    _repeat = widget.initialRepeat;
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              widget.mode == PracticeMode.dictationEasy
                  ? 'Nghe chép — Dễ'
                  : 'Nghe chép — Khó',
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 18,
                  fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 24),
            Text('Tốc độ phát',
                style:
                TextStyle(color: Colors.grey.shade400, fontSize: 13)),
            const SizedBox(height: 8),
            Row(
              children: [0.5, 0.75, 1.0, 1.25, 1.5].map((s) {
                final sel = _speed == s;
                return Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: GestureDetector(
                    onTap: () => setState(() => _speed = s),
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 14, vertical: 8),
                      decoration: BoxDecoration(
                        color: sel
                            ? const Color(0xFF2196F3)
                            : const Color(0xFF252836),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text('${s}x',
                          style: TextStyle(
                              color: sel
                                  ? Colors.white
                                  : Colors.grey.shade400,
                              fontWeight: FontWeight.w600,
                              fontSize: 13)),
                    ),
                  ),
                );
              }).toList(),
            ),
            const SizedBox(height: 20),
            Text('Số lần lặp lại mỗi câu',
                style:
                TextStyle(color: Colors.grey.shade400, fontSize: 13)),
            const SizedBox(height: 8),
            Row(
              children: [1, 2, 3, 5].map((r) {
                final sel = _repeat == r;
                return Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: GestureDetector(
                    onTap: () => setState(() => _repeat = r),
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 16, vertical: 8),
                      decoration: BoxDecoration(
                        color: sel
                            ? const Color(0xFF2196F3)
                            : const Color(0xFF252836),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text('×$r',
                          style: TextStyle(
                              color: sel
                                  ? Colors.white
                                  : Colors.grey.shade400,
                              fontWeight: FontWeight.w600,
                              fontSize: 13)),
                    ),
                  ),
                );
              }).toList(),
            ),
            const SizedBox(height: 28),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () => widget.onStart(_speed, _repeat),
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF2196F3),
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 16),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14)),
                ),
                child: const Text('Bắt đầu luyện tập',
                    style: TextStyle(
                        fontSize: 16, fontWeight: FontWeight.bold)),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// FINAL RESULT DIALOG
// ─────────────────────────────────────────────────────────────────────────────

class _FinalResultDialog extends StatelessWidget {
  final int correct;
  final int total;
  final VoidCallback onRestart;
  final VoidCallback onExit;

  const _FinalResultDialog({
    required this.correct,
    required this.total,
    required this.onRestart,
    required this.onExit,
  });

  @override
  Widget build(BuildContext context) {
    final pct = total == 0 ? 0 : (correct / total * 100).round();
    final color = pct >= 80
        ? Colors.green
        : pct >= 50
        ? Colors.orange
        : Colors.red;
    return Dialog(
      backgroundColor: const Color(0xFF1A1D26),
      shape:
      RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
      child: Padding(
        padding: const EdgeInsets.all(28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(pct >= 80 ? '🎉' : pct >= 50 ? '💪' : '📚',
                style: const TextStyle(fontSize: 48)),
            const SizedBox(height: 12),
            const Text('Kết quả',
                style: TextStyle(
                    color: Colors.white,
                    fontSize: 22,
                    fontWeight: FontWeight.bold)),
            const SizedBox(height: 20),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(vertical: 20),
              decoration: BoxDecoration(
                color: color.withOpacity(0.1),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: color.withOpacity(0.3)),
              ),
              child: Column(
                children: [
                  Text('$pct%',
                      style: TextStyle(
                          color: color,
                          fontSize: 48,
                          fontWeight: FontWeight.bold)),
                  Text('$correct / $total câu đúng',
                      style: TextStyle(
                          color: Colors.grey.shade400, fontSize: 14)),
                ],
              ),
            ),
            const SizedBox(height: 24),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: onRestart,
                    style: OutlinedButton.styleFrom(
                      foregroundColor: Colors.white,
                      side: BorderSide(color: Colors.grey.shade700),
                      padding:
                      const EdgeInsets.symmetric(vertical: 14),
                    ),
                    child: const Text('Làm lại'),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: ElevatedButton(
                    onPressed: onExit,
                    style: ElevatedButton.styleFrom(
                      backgroundColor: const Color(0xFF2196F3),
                      foregroundColor: Colors.white,
                      padding:
                      const EdgeInsets.symmetric(vertical: 14),
                    ),
                    child: const Text('Thoát'),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _ModeCard extends StatelessWidget {
  final IconData icon;
  final Color color;
  final String title;
  final String subtitle;
  final String? badge;
  final VoidCallback? onTap;

  const _ModeCard({
    required this.icon,
    required this.color,
    required this.title,
    required this.subtitle,
    this.badge,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final disabled = onTap == null;
    return Opacity(
      opacity: disabled ? 0.45 : 1.0,
      child: Material(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(16),
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Row(
              children: [
                Container(
                  width: 52,
                  height: 52,
                  decoration: BoxDecoration(
                    color: color.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(14),
                  ),
                  child: Icon(icon, color: color, size: 26),
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Text(title,
                              style: const TextStyle(
                                  color: Colors.white,
                                  fontSize: 16,
                                  fontWeight: FontWeight.w600)),
                          if (badge != null) ...[
                            const SizedBox(width: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 7, vertical: 2),
                              decoration: BoxDecoration(
                                color: Colors.orange.withOpacity(0.2),
                                borderRadius: BorderRadius.circular(6),
                              ),
                              child: Text(badge!,
                                  style: const TextStyle(
                                      color: Colors.orange,
                                      fontSize: 10,
                                      fontWeight: FontWeight.w600)),
                            ),
                          ],
                        ],
                      ),
                      const SizedBox(height: 4),
                      Text(subtitle,
                          style: TextStyle(
                              color: Colors.grey.shade500,
                              fontSize: 13)),
                    ],
                  ),
                ),
                if (!disabled)
                  Icon(Icons.arrow_forward_ios_rounded,
                      color: Colors.grey.shade600, size: 16),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _WordChip extends StatelessWidget {
  final String word;
  final bool selected;
  final VoidCallback onTap;

  const _WordChip(
      {required this.word, required this.selected, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding:
        const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        decoration: BoxDecoration(
          color: selected
              ? const Color(0xFF1E3A5F)
              : const Color(0xFF252836),
          borderRadius: BorderRadius.circular(10),
          border: Border.all(
            color: selected
                ? const Color(0xFF2196F3)
                : Colors.grey.shade700,
          ),
        ),
        child: Text(word,
            style: TextStyle(
              color: selected ? Colors.blue.shade300 : Colors.white,
              fontSize: 16,
              fontWeight: FontWeight.w500,
            )),
      ),
    );
  }
}

class _ScoreChip extends StatelessWidget {
  final int correct;
  final int total;
  const _ScoreChip({required this.correct, required this.total});

  @override
  Widget build(BuildContext context) {
    if (total == 0) return const SizedBox.shrink();
    return Container(
      padding:
      const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: Colors.green.withOpacity(0.15),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: Colors.green.withOpacity(0.3)),
      ),
      child: Text('$correct/$total ✓',
          style: const TextStyle(
              color: Colors.green,
              fontSize: 12,
              fontWeight: FontWeight.w600)),
    );
  }
}