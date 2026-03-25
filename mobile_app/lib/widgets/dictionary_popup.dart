// dictionary_popup.dart
// Gồm 3 phần:
//   1. TappableSubtitleText   — wrap subtitle text, detect tap từng từ
//   2. DictionaryPopup        — bottom sheet hiện khi tap
//   3. DictionaryApiClient    — gọi backend /dictionary/lookup

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../features/video_player/domain/entities/subtitle.dart';
import '../../../../core/constants/api_constants.dart';

// ─────────────────────────────────────────────────────────────────────────────
// 1. TAPPABLE SUBTITLE TEXT
// Dùng thay thế cho Text/SelectableText trong subtitle widget.
// Tách text thành các token (từ + dấu câu), mỗi từ là 1 InlineSpan có tap.
// ─────────────────────────────────────────────────────────────────────────────

class TappableSubtitleText extends StatelessWidget {
  final Subtitle subtitle;
  final String language;        // 'zh' | 'ja' | 'ko' | 'en' | ...
  final String userId;
  final double fontSize;
  final Color textColor;

  const TappableSubtitleText({
    super.key,
    required this.subtitle,
    required this.language,
    required this.userId,
    this.fontSize = 18,
    this.textColor = Colors.white,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = _tokenize(subtitle.text, language);

    return RichText(
      textAlign: TextAlign.center,
      text: TextSpan(
        children: tokens.map((token) {
          if (!token.isWord) {
            // Dấu câu / khoảng trắng — hiện bình thường
            return TextSpan(
              text: token.text,
              style: TextStyle(fontSize: fontSize, color: textColor),
            );
          }

          // Từ có thể tap
          return WidgetSpan(
            alignment: PlaceholderAlignment.middle,
            child: _TappableWord(
              word: token.text,
              language: language,
              userId: userId,
              subtitle: subtitle,
              fontSize: fontSize,
              textColor: textColor,
            ),
          );
        }).toList(),
      ),
    );
  }

  /// Tách text thành tokens: từ + dấu câu
  List<_Token> _tokenize(String text, String lang) {
    final tokens = <_Token>[];
    // CJK: mỗi ký tự là 1 từ
    if (lang == 'zh' || lang == 'ja') {
      for (final char in text.characters) {
        final isCjk = _isCjkChar(char);
        final isPunct = _isCjkPunct(char);
        tokens.add(_Token(text: char, isWord: isCjk && !isPunct));
      }
      return tokens;
    }
    // Latin (en, fr, de, ko, ...): tách theo khoảng trắng + giữ dấu câu
    final regex = RegExp(r"([a-zA-ZÀ-ÿ\u00C0-\u024F\uAC00-\uD7A3']+)|([^a-zA-ZÀ-ÿ\u00C0-\u024F\uAC00-\uD7A3']+)");
    for (final m in regex.allMatches(text)) {
      final word = m.group(1);
      final other = m.group(2);
      if (word != null) tokens.add(_Token(text: word, isWord: true));
      if (other != null) tokens.add(_Token(text: other, isWord: false));
    }
    return tokens;
  }

  bool _isCjkChar(String c) {
    if (c.isEmpty) return false;
    final cp = c.runes.first;
    return (cp >= 0x4E00 && cp <= 0x9FFF) ||
        (cp >= 0x3400 && cp <= 0x4DBF) ||
        (cp >= 0x3040 && cp <= 0x30FF) ||
        (cp >= 0xAC00 && cp <= 0xD7A3);
  }

  bool _isCjkPunct(String c) {
    if (c.isEmpty) return false;
    const puncts = {'，', '。', '！', '？', '；', '：', '、', '「', '」',
      '『', '』', '（', '）', '《', '》', '…', '—', '～', '·', '　'};
    return puncts.contains(c);
  }
}

class _Token {
  final String text;
  final bool isWord;
  const _Token({required this.text, required this.isWord});
}

// ─────────────────────────────────────────────────────────────────────────────

class _TappableWord extends StatefulWidget {
  final String word;
  final String language;
  final String userId;
  final Subtitle subtitle;
  final double fontSize;
  final Color textColor;

  const _TappableWord({
    required this.word,
    required this.language,
    required this.userId,
    required this.subtitle,
    required this.fontSize,
    required this.textColor,
  });

  @override
  State<_TappableWord> createState() => _TappableWordState();
}

class _TappableWordState extends State<_TappableWord> {
  bool _highlighted = false;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: _onTap,
      child: Container(
        decoration: _highlighted
            ? BoxDecoration(
          color: Colors.blue.withOpacity(0.3),
          borderRadius: BorderRadius.circular(3),
        )
            : null,
        child: Text(
          widget.word,
          style: TextStyle(
            fontSize: widget.fontSize,
            color: widget.textColor,
            height: 1.4,
          ),
        ),
      ),
    );
  }

  void _onTap() async {
    setState(() => _highlighted = true);

    // Tìm VocabularyWord trong subtitle nếu có (data đã có sẵn)
    final preloaded = widget.subtitle.vocabulary
        .where((v) => v.word == widget.word)
        .firstOrNull;

    if (!mounted) return;
    await showDictionaryPopup(
      context: context,
      word: widget.word,
      language: widget.language,
      userId: widget.userId,
      subtitle: widget.subtitle,
      preloadedWord: preloaded,
    );

    if (mounted) setState(() => _highlighted = false);
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// 2. SHOW DICTIONARY POPUP
// ─────────────────────────────────────────────────────────────────────────────

Future<void> showDictionaryPopup({
  required BuildContext context,
  required String word,
  required String language,
  required String userId,
  Subtitle? subtitle,
  VocabularyWord? preloadedWord,
}) {
  return showModalBottomSheet(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => DictionaryPopup(
      word: word,
      language: language,
      userId: userId,
      subtitle: subtitle,
      preloadedWord: preloadedWord,
    ),
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// 3. DICTIONARY POPUP WIDGET
// ─────────────────────────────────────────────────────────────────────────────

class DictionaryPopup extends StatefulWidget {
  final String word;
  final String language;
  final String userId;
  final Subtitle? subtitle;
  final VocabularyWord? preloadedWord;

  const DictionaryPopup({
    super.key,
    required this.word,
    required this.language,
    required this.userId,
    this.subtitle,
    this.preloadedWord,
  });

  @override
  State<DictionaryPopup> createState() => _DictionaryPopupState();
}

class _DictionaryPopupState extends State<DictionaryPopup> {
  final _client = DictionaryApiClient();
  DictionaryLookupResult? _result;
  bool _loading = true;
  bool _isSaved = false;
  String? _savedWordId;
  bool _saving = false;
  String? _error;

  // AI enrichment state
  Map<String, dynamic> _aiData = {};
  bool _loadingAI = false;
  bool _aiLoaded = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _loadAI() async {
    if (_aiLoaded || _loadingAI) return;
    setState(() => _loadingAI = true);
    final data = await _client.aiEnrich(
      word: widget.word,
      language: widget.language,
    );
    if (mounted) {
      setState(() {
        _aiData = data;
        _loadingAI = false;
        _aiLoaded = true;
      });
    }
  }

  Future<void> _load() async {
    try {
      final result = await _client.lookup(
        word: widget.word,
        language: widget.language,
        userId: widget.userId,
      );
      if (mounted) {
        setState(() {
          _result = result;
          _isSaved = result.isSaved;
          _savedWordId = result.savedWordId;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _loading = false; _error = e.toString(); });
    }
  }

  Future<void> _toggleSave() async {
    if (_saving) return;
    setState(() => _saving = true);

    if (_isSaved && _savedWordId != null) {
      // Unsave
      await _client.deleteWord(savedWordId: _savedWordId!, userId: widget.userId);
      if (mounted) setState(() { _isSaved = false; _savedWordId = null; });
    } else {
      // Save — mở bottom sheet chọn nhóm
      final groupIds = await _showGroupSelector();
      if (!mounted) return;
      final res = await _client.saveWord(
        word: widget.word,
        language: widget.language,
        userId: widget.userId,
        subtitle: widget.subtitle,
        definitionSnapshot: _result?.entry?.definitions,
        pinyinSnapshot: _result?.entry?.pronunciation,
        groupIds: groupIds,
      );
      if (mounted) setState(() {
        _isSaved = true;
        _savedWordId = res['saved_word_id'];
      });
    }
    if (mounted) setState(() => _saving = false);
  }

  Future<List<String>> _showGroupSelector() async {
    final groups = await _client.getGroups(userId: widget.userId);
    if (!mounted) return [];
    final selected = await showModalBottomSheet<List<String>>(
      context: context,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => _GroupSelectorSheet(
        groups: groups,
        userId: widget.userId,
        onDone: (ids) => Navigator.pop(context, ids),
      ),
    );
    return selected ?? [];
  }

  @override
  Widget build(BuildContext context) {
    return DraggableScrollableSheet(
      initialChildSize: 0.55,
      minChildSize: 0.35,
      maxChildSize: 0.92,
      builder: (_, scrollCtrl) => Container(
        decoration: const BoxDecoration(
          color: Color(0xFF1A1D26),
          borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
        ),
        child: Column(
          children: [
            // Handle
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
            // Header
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 16, 8),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          widget.word,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 26,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        if (_result?.entry?.pronunciation != null)
                          Text(
                            _result!.entry!.pronunciation!,
                            style: TextStyle(
                                color: Colors.blue.shade300, fontSize: 15),
                          ),
                      ],
                    ),
                  ),
                  // Audio button
                  if (_result?.entry?.audioUrl != null)
                    IconButton(
                      icon: const Icon(Icons.volume_up_rounded,
                          color: Colors.blue),
                      onPressed: () {/* TODO: play audio */},
                    ),
                  // Save button
                  _saving
                      ? const SizedBox(
                      width: 40, height: 40,
                      child: CircularProgressIndicator(strokeWidth: 2))
                      : IconButton(
                    icon: Icon(
                      _isSaved
                          ? Icons.bookmark_rounded
                          : Icons.bookmark_border_rounded,
                      color: _isSaved ? Colors.amber : Colors.grey,
                      size: 28,
                    ),
                    onPressed: _toggleSave,
                  ),
                ],
              ),
            ),
            const Divider(height: 1, color: Color(0xFF2A2D3A)),
            // Content
            Expanded(
              child: _loading
                  ? const Center(
                  child: CircularProgressIndicator(color: Color(0xFF2196F3)))
                  : _error != null
                  ? _buildError()
                  : ListView(
                controller: scrollCtrl,
                padding: const EdgeInsets.all(20),
                children: [
                  if (_result?.entry != null) ...[
                    _buildDefinitions(_result!.entry!),
                    const SizedBox(height: 16),
                    if ((_result!.entry!.synonyms).isNotEmpty)
                      _buildWordList(
                          'Đồng nghĩa', _result!.entry!.synonyms,
                          Colors.green),
                    if ((_result!.entry!.antonyms).isNotEmpty)
                      _buildWordList(
                          'Trái nghĩa', _result!.entry!.antonyms,
                          Colors.red),
                  ],
                  // Context câu từ video đang xem
                  if (widget.subtitle != null)
                    _buildVideoContext(widget.subtitle!),
                  // AI enrichment — load lazy khi user scroll tới
                  _buildAISection(),
                  // Context câu từ video đang xem
                  // (đã có _buildVideoContext phía trên)
                  // Các video khác có từ này → bấm vào mở video
                  if ((_result?.videoAppearances ?? []).isNotEmpty)
                    _buildVideoAppearancesNav(context, _result!.videoAppearances),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildError() => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.search_off_rounded,
              size: 48, color: Colors.grey.shade600),
          const SizedBox(height: 12),
          Text('Không tìm thấy từ "${widget.word}"',
              style: TextStyle(color: Colors.grey.shade400)),
        ],
      ),
    ),
  );

  Widget _buildDefinitions(DictionaryEntry entry) {
    if (entry.definitions.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (entry.hskLevel != null)
          _Chip('HSK ${entry.hskLevel}', Colors.red),
        if (entry.jlptLevel != null)
          _Chip(entry.jlptLevel!, Colors.purple),
        const SizedBox(height: 8),
        ...entry.definitions.entries.map((e) {
          final pos = e.key;
          final defs = e.value;
          return Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Part of speech badge
                Container(
                  padding: const EdgeInsets.symmetric(
                      horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                    color: Colors.blue.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(pos,
                      style: TextStyle(
                          color: Colors.blue.shade300, fontSize: 11)),
                ),
                const SizedBox(height: 6),
                ...defs.asMap().entries.map((d) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${d.key + 1}. ',
                          style: TextStyle(
                              color: Colors.grey.shade500,
                              fontSize: 14)),
                      Expanded(
                        child: Text(d.value,
                            style: const TextStyle(
                                color: Colors.white, fontSize: 15)),
                      ),
                    ],
                  ),
                )),
                // Examples
                if (entry.examples[pos] != null)
                  ...entry.examples[pos]!.map((ex) => Padding(
                    padding:
                    const EdgeInsets.only(top: 4, left: 16),
                    child: Text(
                      '"$ex"',
                      style: TextStyle(
                          color: Colors.grey.shade400,
                          fontSize: 13,
                          fontStyle: FontStyle.italic),
                    ),
                  )),
              ],
            ),
          );
        }),
      ],
    );
  }

  Widget _buildWordList(String label, List<String> words, Color color) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label,
              style: TextStyle(
                  color: Colors.grey.shade500,
                  fontSize: 12,
                  fontWeight: FontWeight.w500)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: words.take(6).map((w) => GestureDetector(
              onTap: () {
                Navigator.pop(context);
                showDictionaryPopup(
                  context: context,
                  word: w,
                  language: widget.language,
                  userId: widget.userId,
                );
              },
              child: Container(
                padding: const EdgeInsets.symmetric(
                    horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: color.withOpacity(0.1),
                  borderRadius: BorderRadius.circular(6),
                  border: Border.all(color: color.withOpacity(0.4)),
                ),
                child: Text(w,
                    style: TextStyle(color: color, fontSize: 13)),
              ),
            )).toList(),
          ),
        ],
      ),
    );
  }

  Widget _buildVideoContext(Subtitle sub) {
    final translation = sub.getTranslation('vi');
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Colors.blue.withOpacity(0.08),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Colors.blue.withOpacity(0.2)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            const Icon(Icons.play_circle_outline,
                color: Colors.blue, size: 14),
            const SizedBox(width: 6),
            Text('Ngữ cảnh trong video',
                style: TextStyle(
                    color: Colors.blue.shade300,
                    fontSize: 12,
                    fontWeight: FontWeight.w500)),
          ]),
          const SizedBox(height: 8),
          Text(sub.text,
              style: const TextStyle(color: Colors.white, fontSize: 15)),
          if (translation != null) ...[
            const SizedBox(height: 4),
            Text(translation,
                style: TextStyle(
                    color: Colors.grey.shade400, fontSize: 13)),
          ],
        ],
      ),
    );
  }

  Widget _buildVideoAppearances(List<VideoAppearance> appearances) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Xuất hiện trong ${appearances.length} video',
            style: TextStyle(
                color: Colors.grey.shade500,
                fontSize: 12,
                fontWeight: FontWeight.w500)),
        const SizedBox(height: 8),
        ...appearances.take(3).map((a) => Container(
          margin: const EdgeInsets.only(bottom: 8),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: const Color(0xFF252836),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Row(
            children: [
              const Icon(Icons.video_library_outlined,
                  color: Colors.grey, size: 16),
              const SizedBox(width: 8),
              Expanded(
                child: Text(a.videoTitle,
                    style: const TextStyle(
                        color: Colors.white, fontSize: 13),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis),
              ),
            ],
          ),
        )),
      ],
    );
  }
  Widget _buildAISection() {
    // Lazy load AI khi chưa load
    if (!_aiLoaded && !_loadingAI && _result?.entry != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _loadAI());
    }

    final synonyms = List<String>.from(_aiData['synonyms'] ?? []);
    final antonyms = List<String>.from(_aiData['antonyms'] ?? []);
    final related = List<Map<String, dynamic>>.from(
        (_aiData['related_words'] as List? ?? []).map((e) => Map<String, dynamic>.from(e)));
    final examples = List<Map<String, dynamic>>.from(
        (_aiData['natural_examples'] as List? ?? []).map((e) => Map<String, dynamic>.from(e)));
    final mnemonic = _aiData['mnemonic'] as String?;
    final nuances = _aiData['nuances'] as String?;

    if (_loadingAI) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(children: [
          const SizedBox(width: 16, height: 16,
              child: CircularProgressIndicator(strokeWidth: 2, color: Color(0xFF2196F3))),
          const SizedBox(width: 10),
          Text('AI đang phân tích...', style: TextStyle(color: Colors.grey.shade500, fontSize: 13)),
        ]),
      );
    }

    if (_aiData.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (synonyms.isNotEmpty) ...[
          _buildWordList('Đồng nghĩa (AI)', synonyms, Colors.green),
          const SizedBox(height: 8),
        ],
        if (antonyms.isNotEmpty) ...[
          _buildWordList('Trái nghĩa (AI)', antonyms, Colors.red),
          const SizedBox(height: 8),
        ],
        if (related.isNotEmpty) ...[
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Từ họ hàng', style: TextStyle(color: Colors.grey.shade500, fontSize: 12, fontWeight: FontWeight.w500)),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 6,
                  children: related.take(5).map((r) => GestureDetector(
                    onTap: () {
                      Navigator.pop(context);
                      showDictionaryPopup(context: context, word: r['word'] ?? '', language: widget.language, userId: widget.userId);
                    },
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                      decoration: BoxDecoration(
                        color: const Color(0xFF9C27B0).withOpacity(0.1),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(color: const Color(0xFF9C27B0).withOpacity(0.3)),
                      ),
                      child: Column(
                        children: [
                          Text(r['word'] ?? '', style: const TextStyle(color: Color(0xFFCE93D8), fontSize: 13)),
                          if (r['relationship'] != null)
                            Text(r['relationship'], style: TextStyle(color: Colors.grey.shade600, fontSize: 10)),
                        ],
                      ),
                    ),
                  )).toList(),
                ),
              ],
            ),
          ),
        ],
        if (examples.isNotEmpty) ...[
          Text('Ví dụ tự nhiên', style: TextStyle(color: Colors.grey.shade500, fontSize: 12, fontWeight: FontWeight.w500)),
          const SizedBox(height: 8),
          ...examples.take(2).map((e) => Container(
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: const Color(0xFF252836),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(e['sentence'] ?? '', style: const TextStyle(color: Colors.white, fontSize: 14)),
              if (e['translation'] != null)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(e['translation'], style: TextStyle(color: Colors.grey.shade400, fontSize: 12, fontStyle: FontStyle.italic)),
                ),
            ]),
          )),
          const SizedBox(height: 8),
        ],
        if (nuances != null) ...[
          Container(
            padding: const EdgeInsets.all(12),
            margin: const EdgeInsets.only(bottom: 8),
            decoration: BoxDecoration(
              color: const Color(0xFFFFC107).withOpacity(0.08),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: const Color(0xFFFFC107).withOpacity(0.25)),
            ),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Icon(Icons.lightbulb_rounded, color: Color(0xFFFFC107), size: 16),
              const SizedBox(width: 8),
              Expanded(child: Text(nuances, style: const TextStyle(color: Colors.white70, fontSize: 13, height: 1.5))),
            ]),
          ),
        ],
        if (mnemonic != null) ...[
          Container(
            padding: const EdgeInsets.all(12),
            margin: const EdgeInsets.only(bottom: 16),
            decoration: BoxDecoration(
              color: const Color(0xFF4CAF50).withOpacity(0.08),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: const Color(0xFF4CAF50).withOpacity(0.25)),
            ),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Icon(Icons.psychology_rounded, color: Color(0xFF4CAF50), size: 16),
              const SizedBox(width: 8),
              Expanded(child: Text('Mẹo nhớ: $mnemonic', style: const TextStyle(color: Colors.white70, fontSize: 13))),
            ]),
          ),
        ],
      ],
    );
  }

  Widget _buildVideoAppearancesNav(BuildContext ctx, List<VideoAppearance> appearances) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Xuất hiện trong \${appearances.length} video',
            style: TextStyle(color: Colors.grey.shade500, fontSize: 12, fontWeight: FontWeight.w500)),
        const SizedBox(height: 8),
        ...appearances.take(3).map((a) => GestureDetector(
          onTap: () {
            Navigator.pop(ctx); // đóng popup
            Navigator.pushNamed(ctx, '/video-player', arguments: a.videoId);
          },
          child: Container(
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: const Color(0xFF252836),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: Colors.white.withOpacity(0.05)),
            ),
            child: Row(children: [
              const Icon(Icons.play_circle_rounded, color: Color(0xFF2196F3), size: 18),
              const SizedBox(width: 10),
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(a.videoTitle, maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: Colors.white, fontSize: 13)),
                Text('"${a.sentenceContext}"', maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: Colors.grey.shade500, fontSize: 12, fontStyle: FontStyle.italic)),
              ])),
              Icon(Icons.arrow_forward_ios_rounded, color: Colors.grey.shade700, size: 13),
            ]),
          ),
        )),
      ],
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// GROUP SELECTOR SHEET
// ─────────────────────────────────────────────────────────────────────────────

class _GroupSelectorSheet extends StatefulWidget {
  final List<Map<String, dynamic>> groups;
  final String userId;
  final void Function(List<String>) onDone;

  const _GroupSelectorSheet({
    required this.groups,
    required this.userId,
    required this.onDone,
  });

  @override
  State<_GroupSelectorSheet> createState() => _GroupSelectorSheetState();
}

class _GroupSelectorSheetState extends State<_GroupSelectorSheet> {
  final Set<String> _selected = {};
  final _nameCtrl = TextEditingController();
  bool _creating = false;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom,
          left: 20, right: 20, top: 20,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text('Lưu vào nhóm',
                      style: TextStyle(
                          color: Colors.white,
                          fontSize: 18,
                          fontWeight: FontWeight.bold)),
                ),
                TextButton(
                  onPressed: () => widget.onDone(_selected.toList()),
                  child: const Text('Xong',
                      style: TextStyle(color: Color(0xFF2196F3))),
                ),
              ],
            ),
            const SizedBox(height: 12),
            // List nhóm
            if (widget.groups.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text('Chưa có nhóm nào',
                    style: TextStyle(color: Colors.grey.shade500)),
              )
            else
              ...widget.groups.map((g) {
                final id = g['id'] as String;
                final selected = _selected.contains(id);
                return ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Text(g['emoji'] ?? '📚',
                      style: const TextStyle(fontSize: 20)),
                  title: Text(g['name'] ?? '',
                      style: const TextStyle(color: Colors.white)),
                  subtitle: Text('${g['word_count'] ?? 0} từ',
                      style: TextStyle(color: Colors.grey.shade500)),
                  trailing: Checkbox(
                    value: selected,
                    onChanged: (_) => setState(() {
                      if (selected) _selected.remove(id);
                      else _selected.add(id);
                    }),
                    activeColor: const Color(0xFF2196F3),
                    side: BorderSide(color: Colors.grey.shade600),
                  ),
                  onTap: () => setState(() {
                    if (selected) _selected.remove(id);
                    else _selected.add(id);
                  }),
                );
              }),
            const Divider(color: Color(0xFF2A2D3A)),
            // Tạo nhóm mới inline
            if (_creating)
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _nameCtrl,
                      autofocus: true,
                      style: const TextStyle(color: Colors.white),
                      decoration: InputDecoration(
                        hintText: 'Tên nhóm mới...',
                        hintStyle: TextStyle(color: Colors.grey.shade600),
                        border: InputBorder.none,
                      ),
                    ),
                  ),
                  TextButton(
                    onPressed: _createGroup,
                    child: const Text('Tạo',
                        style: TextStyle(color: Color(0xFF2196F3))),
                  ),
                  TextButton(
                    onPressed: () => setState(() => _creating = false),
                    child: Text('Huỷ',
                        style: TextStyle(color: Colors.grey.shade500)),
                  ),
                ],
              )
            else
              TextButton.icon(
                onPressed: () => setState(() => _creating = true),
                icon: const Icon(Icons.add_rounded, size: 18),
                label: const Text('Tạo nhóm mới'),
                style: TextButton.styleFrom(
                    foregroundColor: Colors.grey.shade400),
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  Future<void> _createGroup() async {
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) return;
    final client = DictionaryApiClient();
    final newGroup = await client.createGroup(
        name: name, userId: widget.userId);
    if (mounted) {
      setState(() {
        widget.groups.add(newGroup);
        _selected.add(newGroup['id'] as String);
        _creating = false;
        _nameCtrl.clear();
      });
    }
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    super.dispose();
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL HELPERS
// ─────────────────────────────────────────────────────────────────────────────

Widget _Chip(String label, Color color) => Container(
  margin: const EdgeInsets.only(right: 6, bottom: 8),
  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
  decoration: BoxDecoration(
    color: color.withOpacity(0.15),
    borderRadius: BorderRadius.circular(6),
    border: Border.all(color: color.withOpacity(0.4)),
  ),
  child: Text(label,
      style: TextStyle(
          color: color, fontSize: 11, fontWeight: FontWeight.w600)),
);

// ─────────────────────────────────────────────────────────────────────────────
// 4. API CLIENT
// ─────────────────────────────────────────────────────────────────────────────

class DictionaryApiClient {
  final String _base = ApiConstants.baseUrl;

  Future<DictionaryLookupResult> lookup({
    required String word,
    required String language,
    required String userId,
  }) async {
    final uri = Uri.parse('$_base/dictionary/lookup')
        .replace(queryParameters: {
      'word': word,
      'language': language,
      'user_id': userId,
    });
    final res = await http.get(uri).timeout(const Duration(seconds: 8));
    if (res.statusCode == 404) {
      return DictionaryLookupResult(
          entry: null, videoAppearances: [], isSaved: false);
    }
    if (res.statusCode != 200) throw Exception('Lookup failed: ${res.body}');
    final json = jsonDecode(res.body) as Map<String, dynamic>;
    return DictionaryLookupResult.fromJson(json);
  }

  Future<Map<String, dynamic>> saveWord({
    required String word,
    required String language,
    required String userId,
    Subtitle? subtitle,
    Map<String, dynamic>? definitionSnapshot,
    String? pinyinSnapshot,
    List<String> groupIds = const [],
  }) async {
    final uri = Uri.parse('$_base/vocabulary/saved')
        .replace(queryParameters: {'user_id': userId});
    final res = await http.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'word': word,
        'language': language,
        'video_id': subtitle?.videoId,
        'subtitle_id': subtitle?.id,
        'clip_start': subtitle?.startTime,
        'clip_end': subtitle?.endTime,
        'sentence_context': subtitle?.text,
        'definition_snapshot': definitionSnapshot ?? {},
        'pinyin_snapshot': pinyinSnapshot,
        'group_ids': groupIds,
      }),
    );
    if (res.statusCode != 201) throw Exception('Save failed');
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<void> deleteWord({
    required String savedWordId,
    required String userId,
  }) async {
    final uri = Uri.parse('$_base/vocabulary/saved/$savedWordId')
        .replace(queryParameters: {'user_id': userId});
    await http.delete(uri);
  }

  Future<List<Map<String, dynamic>>> getGroups(
      {required String userId}) async {
    final uri = Uri.parse('$_base/vocabulary/groups')
        .replace(queryParameters: {'user_id': userId});
    final res = await http.get(uri);
    if (res.statusCode != 200) return [];
    return List<Map<String, dynamic>>.from(jsonDecode(res.body));
  }

  Future<Map<String, dynamic>> aiEnrich({
    required String word,
    required String language,
    String userLanguage = 'vi',
  }) async {
    try {
      final uri = Uri.parse('\$_base/dictionary/ai-enrich').replace(
        queryParameters: {'word': word, 'language': language, 'user_language': userLanguage},
      );
      final res = await http.get(uri).timeout(const Duration(seconds: 12));
      if (res.statusCode == 200) return jsonDecode(res.body) as Map<String, dynamic>;
    } catch (_) {}
    return {};
  }

  Future<Map<String, dynamic>> createGroup({
    required String name,
    required String userId,
    String emoji = '📚',
    String color = '#2196F3',
  }) async {
    final uri = Uri.parse('$_base/vocabulary/groups')
        .replace(queryParameters: {'user_id': userId});
    final res = await http.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'name': name, 'emoji': emoji, 'color': color}),
    );
    if (res.statusCode != 201) throw Exception('Create group failed');
    return jsonDecode(res.body) as Map<String, dynamic>;
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// 5. DATA MODELS (Flutter side)
// ─────────────────────────────────────────────────────────────────────────────

class DictionaryLookupResult {
  final DictionaryEntry? entry;
  final List<VideoAppearance> videoAppearances;
  final bool isSaved;
  final String? savedWordId;

  DictionaryLookupResult({
    required this.entry,
    required this.videoAppearances,
    required this.isSaved,
    this.savedWordId,
  });

  factory DictionaryLookupResult.fromJson(Map<String, dynamic> j) =>
      DictionaryLookupResult(
        entry: j['entry'] != null
            ? DictionaryEntry.fromJson(j['entry'] as Map<String, dynamic>)
            : null,
        videoAppearances: (j['video_appearances'] as List? ?? [])
            .map((v) =>
            VideoAppearance.fromJson(v as Map<String, dynamic>))
            .toList(),
        isSaved: j['is_saved'] as bool? ?? false,
        savedWordId: j['saved_word_id'] as String?,
      );
}

class DictionaryEntry {
  final String word;
  final String language;
  final String? pronunciation;
  final String? audioUrl;
  final String? wordType;
  final Map<String, List<String>> definitions;
  final Map<String, List<String>> examples;
  final List<String> synonyms;
  final List<String> antonyms;
  final int? hskLevel;
  final String? jlptLevel;

  DictionaryEntry({
    required this.word,
    required this.language,
    this.pronunciation,
    this.audioUrl,
    this.wordType,
    this.definitions = const {},
    this.examples = const {},
    this.synonyms = const [],
    this.antonyms = const [],
    this.hskLevel,
    this.jlptLevel,
  });

  factory DictionaryEntry.fromJson(Map<String, dynamic> j) {
    Map<String, List<String>> parseMapList(dynamic raw) {
      if (raw == null) return {};
      return (raw as Map).map((k, v) =>
          MapEntry(k as String, List<String>.from(v as List)));
    }

    return DictionaryEntry(
      word: j['word'] as String,
      language: j['language'] as String,
      pronunciation: j['pronunciation'] as String?,
      audioUrl: j['audio_url'] as String?,
      wordType: j['word_type'] as String?,
      definitions: parseMapList(j['definitions']),
      examples: parseMapList(j['examples']),
      synonyms: List<String>.from(j['synonyms'] as List? ?? []),
      antonyms: List<String>.from(j['antonyms'] as List? ?? []),
      hskLevel: j['hsk_level'] as int?,
      jlptLevel: j['jlpt_level'] as String?,
    );
  }
}

class VideoAppearance {
  final String videoId;
  final String videoTitle;
  final String subtitleId;
  final double startTime;
  final double endTime;
  final String sentenceContext;

  VideoAppearance({
    required this.videoId,
    required this.videoTitle,
    required this.subtitleId,
    required this.startTime,
    required this.endTime,
    required this.sentenceContext,
  });

  factory VideoAppearance.fromJson(Map<String, dynamic> j) =>
      VideoAppearance(
        videoId: j['video_id'] as String,
        videoTitle: j['video_title'] as String,
        subtitleId: j['subtitle_id'] as String,
        startTime: (j['start_time'] as num).toDouble(),
        endTime: (j['end_time'] as num).toDouble(),
        sentenceContext: j['sentence_context'] as String,
      );
}