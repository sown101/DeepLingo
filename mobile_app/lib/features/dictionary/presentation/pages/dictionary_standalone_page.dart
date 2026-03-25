// lib/features/dictionary/presentation/pages/dictionary_standalone_page.dart

import 'dart:async';
import 'package:flutter/material.dart';

import '../../../../core/constants/api_constants.dart';
import '../../../../widgets/dictionary_ai_widget.dart';
import '../../../../widgets/dictionary_popup.dart';
import '../../../../features/auth/presentation/pages/auth_page.dart';

class DictionaryStandalonePage extends StatefulWidget {
  const DictionaryStandalonePage({super.key});

  @override
  State<DictionaryStandalonePage> createState() =>
      _DictionaryStandalonePageState();
}

class _DictionaryStandalonePageState extends State<DictionaryStandalonePage> {
  final _searchCtrl = TextEditingController();
  final _focusNode  = FocusNode();
  final _client     = DictionaryApiClient();
  String get _userId => AuthService.userId;

  String _language  = 'zh';
  bool _searching   = false;
  DictionaryLookupResult? _result;
  String? _error;
  List<Map<String, dynamic>> _suggestions = [];
  Timer? _debounce;

  static const List<(String, String, String)> _languages = [
    ('zh', '🇨🇳', '中文'),
    ('en', '🇺🇸', 'English'),
    ('ja', '🇯🇵', '日本語'),
    ('ko', '🇰🇷', '한국어'),
    ('fr', '🇫🇷', 'Français'),
    ('de', '🇩🇪', 'Deutsch'),
  ];

  @override
  void dispose() {
    _searchCtrl.dispose();
    _focusNode.dispose();
    _debounce?.cancel();
    super.dispose();
  }

  void _onSearchChanged(String value) {
    _debounce?.cancel();

    final q = value.trim();

    setState(() {
      _error = null;
    });

    if (q.isEmpty) {
      setState(() {
        _suggestions = [];
        _result = null;
      });
      return;
    }

    _debounce = Timer(const Duration(milliseconds: 400), () {
      _fetchSuggestions(q);
    });
  }

  Future<void> _fetchSuggestions(String query) async {
    if (!mounted) return;

    final q = query.trim().toLowerCase();
    if (q.isEmpty) return;

    const seed = {
      'zh': ['你好', '谢谢', '学习', '语言', '朋友', '中国', '老师', '学生'],
      'en': ['hello', 'help', 'healthy', 'hear', 'heart', 'learn', 'language', 'knowledge'],
      'ja': ['勉強', '友達', 'ありがとう', '先生', '学生', '日本語'],
      'ko': ['공부', '친구', '감사합니다', '학생', '선생님'],
      'fr': ['bonjour', 'bonsoir', 'merci', 'apprendre', 'ami'],
      'de': ['lernen', 'Freund', 'danke', 'Sprache'],
    };

    final raw = seed[_language] ?? const <String>[];
    final matched = raw
        .where((w) => w.toLowerCase().contains(q))
        .take(8)
        .map((w) => {'word': w})
        .toList();

    if (!mounted) return;
    setState(() {
      _suggestions = matched;
    });
  }

  Future<void> _search(String word) async {
    final w = word.trim();
    if (w.isEmpty) return;

    FocusScope.of(context).unfocus();

    setState(() {
      _searching = true;
      _result = null;
      _error = null;
      _suggestions = [];
    });

    try {
      final result = await _client.lookup(
        word: w,
        language: _language,
        userId: _userId,
      );

      if (mounted) {
        setState(() {
          _result = result;
          _searching = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _searching = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(title: const Text('Từ điển')),
      body: Column(
        children: [
          _buildSearchBar(),
          _buildLanguageSelector(),
          if (_suggestions.isNotEmpty && !_searching && _result == null)
            _buildSuggestions(),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _buildSuggestions() {
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Colors.white.withOpacity(0.05)),
      ),
      child: ListView.separated(
        shrinkWrap: true,
        physics: const NeverScrollableScrollPhysics(),
        itemCount: _suggestions.length,
        separatorBuilder: (_, __) => Divider(
          height: 1,
          color: Colors.white.withOpacity(0.05),
        ),
        itemBuilder: (_, i) {
          final item = _suggestions[i];
          final word = item['word']?.toString() ?? '';

          return ListTile(
            dense: true,
            leading: const Icon(
              Icons.search_rounded,
              color: Color(0xFF6B7280),
              size: 18,
            ),
            title: Text(
              word,
              style: const TextStyle(color: Colors.white),
            ),
            onTap: () {
              _searchCtrl.text = word;
              setState(() {
                _suggestions = [];
              });
              _search(word);
            },
          );
        },
      ),
    );
  }

  Future<List<String>> _showGroupSelector() async {
    final groups = await _client.getGroups(userId: _userId);
    if (!mounted) return [];

    final selected = await showModalBottomSheet<List<String>>(
      context: context,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => _StandaloneGroupSelectorSheet(
        groups: groups,
        userId: _userId,
        onDone: (ids) => Navigator.pop(context, ids),
      ),
    );

    return selected ?? [];
  }

  Future<void> _toggleSaveFromStandalone(DictionaryEntry entry, DictionaryLookupResult result) async {
    if (result.isSaved && result.savedWordId != null) {
      await _client.deleteWord(
        savedWordId: result.savedWordId!,
        userId: _userId,
      );
    } else {
      final groupIds = await _showGroupSelector();
      if (!mounted) return;

      await _client.saveWord(
        word: entry.word,
        language: entry.language,
        userId: _userId,
        definitionSnapshot: entry.definitions,
        pinyinSnapshot: entry.pronunciation,
        groupIds: groupIds,
      );
    }

    await _search(entry.word);
  }

  Widget _buildSearchBar() {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Row(
        children: [
          Expanded(
            child: TextField(
              controller: _searchCtrl,
              focusNode: _focusNode,
              style: const TextStyle(color: Colors.white, fontSize: 16),
              textInputAction: TextInputAction.search,
              onChanged: (value) {
                setState(() {});
                _onSearchChanged(value);
              },
              onSubmitted: _search,
              decoration: InputDecoration(
                hintText: 'Nhập từ cần tra...',
                hintStyle: const TextStyle(color: Color(0xFF6B7280)),
                prefixIcon: const Icon(Icons.search_rounded,
                    color: Color(0xFF6B7280)),
                suffixIcon: _searchCtrl.text.isNotEmpty
                    ? IconButton(
                  icon: const Icon(Icons.close_rounded,
                      color: Color(0xFF6B7280), size: 18),
                  onPressed: () {
                    _debounce?.cancel();
                    _searchCtrl.clear();
                    setState(() {
                      _suggestions = [];
                      _result = null;
                      _error = null;
                    });
                  },
                )
                    : null,
                filled: true,
                fillColor: const Color(0xFF1A1D26),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: BorderSide.none,
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          GestureDetector(
            onTap: () => _search(_searchCtrl.text),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
              decoration: BoxDecoration(
                color: const Color(0xFF2196F3),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Text('Tra',
                  style: TextStyle(
                      color: Colors.white, fontWeight: FontWeight.bold)),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildLanguageSelector() {
    return SizedBox(
      height: 48,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        children: _languages.map((lang) {
          final (code, flag, name) = lang;
          final sel = _language == code;

          return GestureDetector(
            onTap: () {
              setState(() {
                _language = code;
                _result = null;
                _error = null;
                _suggestions = [];
              });

              if (_searchCtrl.text.isNotEmpty) {
                _fetchSuggestions(_searchCtrl.text);
              }
            },
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 200),
              margin: const EdgeInsets.only(right: 8),
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
              decoration: BoxDecoration(
                color: sel
                    ? const Color(0xFF2196F3).withOpacity(0.2)
                    : const Color(0xFF1A1D26),
                borderRadius: BorderRadius.circular(20),
                border: Border.all(
                  color: sel
                      ? const Color(0xFF2196F3)
                      : Colors.white.withOpacity(0.08),
                ),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(flag, style: const TextStyle(fontSize: 14)),
                  const SizedBox(width: 6),
                  Text(
                    name,
                    style: TextStyle(
                      color: sel
                          ? const Color(0xFF64B5F6)
                          : const Color(0xFF6B7280),
                      fontSize: 13,
                      fontWeight: sel ? FontWeight.w600 : FontWeight.normal,
                    ),
                  ),
                ],
              ),
            ),
          );
        }).toList(),
      ),
    );
  }

  Widget _buildBody() {
    if (_searching) {
      return const Center(
          child: CircularProgressIndicator(color: Color(0xFF2196F3)));
    }
    if (_error != null) {
      return _NotFound(word: _searchCtrl.text);
    }
    if (_result == null) {
      return _buildInitialHints();
    }
    if (_result!.entry == null) {
      return _NotFound(word: _searchCtrl.text);
    }
    return _buildResult(_result!);
  }

  Widget _buildInitialHints() {
    const hints = {
      'zh': ['你好', '谢谢', '学习', '语言', '朋友'],
      'en': ['beautiful', 'language', 'learning', 'knowledge'],
      'ja': ['勉強', '友達', 'ありがとう'],
      'ko': ['공부', '친구', '감사합니다'],
      'fr': ['bonjour', 'merci', 'apprendre'],
      'de': ['lernen', 'Freund', 'danke'],
    };
    final words = hints[_language] ?? [];

    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Thử tra nhanh',
              style: TextStyle(color: Colors.grey.shade500, fontSize: 13)),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: words.map((w) => GestureDetector(
              onTap: () {
                _searchCtrl.text = w;
                _search(w);
              },
              child: Container(
                padding: const EdgeInsets.symmetric(
                    horizontal: 14, vertical: 8),
                decoration: BoxDecoration(
                  color: const Color(0xFF1A1D26),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: Colors.white.withOpacity(0.08)),
                ),
                child: Text(w,
                    style: const TextStyle(color: Colors.white, fontSize: 16)),
              ),
            )).toList(),
          ),
        ],
      ),
    );
  }

  Widget _buildResult(DictionaryLookupResult result) {
    final entry = result.entry!;
    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Header card
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: const Color(0xFF1A1D26),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: Colors.white.withOpacity(0.06)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(entry.word,
                            style: const TextStyle(
                                color: Colors.white,
                                fontSize: 32,
                                fontWeight: FontWeight.bold)),
                        if (entry.pronunciation != null)
                          Text(entry.pronunciation!,
                              style: TextStyle(
                                  color: Colors.blue.shade400,
                                  fontSize: 16,
                                  fontStyle: FontStyle.italic)),
                      ],
                    ),
                  ),
                  // Save button
                  IconButton(
                    icon: Icon(
                      result.isSaved
                          ? Icons.bookmark_rounded
                          : Icons.bookmark_border_rounded,
                      color: result.isSaved ? Colors.amber : Colors.grey,
                      size: 28,
                    ),
                    onPressed: () => _toggleSaveFromStandalone(entry, result),
                  ),
                ]),
                const SizedBox(height: 8),
                Wrap(spacing: 6, children: [
                  if (entry.hskLevel != null)
                    _Badge('HSK ${entry.hskLevel}', Colors.red),
                  if (entry.jlptLevel != null)
                    _Badge(entry.jlptLevel!, Colors.purple),
                  if (entry.wordType != null)
                    _Badge(entry.wordType!, const Color(0xFF2196F3)),
                ]),
              ],
            ),
          ),
          const SizedBox(height: 12),

          // Definitions
          if (entry.definitions.isNotEmpty)
            _ResultSection(
              title: 'Định nghĩa',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: entry.definitions.entries.map((e) {
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 8, vertical: 2),
                          decoration: BoxDecoration(
                            color: const Color(0xFF2196F3).withOpacity(0.15),
                            borderRadius: BorderRadius.circular(4),
                          ),
                          child: Text(e.key,
                              style: const TextStyle(
                                  color: Color(0xFF64B5F6), fontSize: 11)),
                        ),
                        const SizedBox(height: 6),
                        ...e.value.asMap().entries.map((d) => Padding(
                          padding: const EdgeInsets.only(bottom: 4),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${d.key + 1}. ',
                                  style: const TextStyle(
                                      color: Color(0xFF6B7280), fontSize: 14)),
                              Expanded(
                                child: Text(d.value,
                                    style: const TextStyle(
                                        color: Colors.white, fontSize: 15, height: 1.4)),
                              ),
                            ],
                          ),
                        )),
                        // Examples
                        if (entry.examples[e.key] != null)
                          ...entry.examples[e.key]!.map((ex) => Padding(
                            padding: const EdgeInsets.only(top: 4, left: 16),
                            child: Text('"$ex"',
                                style: TextStyle(
                                    color: Colors.grey.shade500,
                                    fontSize: 13,
                                    fontStyle: FontStyle.italic)),
                          )),
                      ],
                    ),
                  );
                }).toList(),
              ),
            ),

          // Synonyms
          if (entry.synonyms.isNotEmpty)
            _ResultSection(
              title: 'Đồng nghĩa',
              child: _WordChips(
                  words: entry.synonyms,
                  color: const Color(0xFF4CAF50),
                  onTap: (w) {
                    _searchCtrl.text = w;
                    _search(w);
                  }),
            ),

          // Antonyms
          if (entry.antonyms.isNotEmpty)
            _ResultSection(
              title: 'Trái nghĩa',
              child: _WordChips(
                  words: entry.antonyms,
                  color: const Color(0xFFFF5722),
                  onTap: (w) {
                    _searchCtrl.text = w;
                    _search(w);
                  }),
            ),

          // Video appearances
          if (result.videoAppearances.isNotEmpty)
            _ResultSection(
              title: 'Xuất hiện trong video',
              child: Column(
                children: result.videoAppearances.take(3).map((a) => Container(
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFF252836),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Row(children: [
                    const Icon(Icons.play_circle_outline,
                        color: Color(0xFF2196F3), size: 18),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(a.videoTitle,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                  color: Colors.white, fontSize: 13)),
                          Text('"${a.sentenceContext}"',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                  color: Colors.grey.shade500,
                                  fontSize: 12,
                                  fontStyle: FontStyle.italic)),
                        ],
                      ),
                    ),
                  ]),
                )).toList(),
              ),
            ),

          // ── AI Section ────────────────────────────────────────────────
          Container(
            margin: const EdgeInsets.only(bottom: 12),
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: const Color(0xFF1A1D26),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: Colors.white.withOpacity(0.05)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(children: [
                  const Icon(Icons.auto_awesome_rounded,
                      size: 14, color: Color(0xFF2196F3)),
                  const SizedBox(width: 6),
                  const Text('Hỏi AI',
                      style: TextStyle(
                          color: Color(0xFF6B7280),
                          fontSize: 12,
                          fontWeight: FontWeight.w500)),
                ]),
                const SizedBox(height: 10),
                DictionaryAISection(
                  word: entry.word,
                  language: entry.language,
                ),
              ],
            ),
          ),

          const SizedBox(height: 32),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _ResultSection extends StatelessWidget {
  final String title;
  final Widget child;
  const _ResultSection({required this.title, required this.child});

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: const Color(0xFF1A1D26),
      borderRadius: BorderRadius.circular(14),
      border: Border.all(color: Colors.white.withOpacity(0.05)),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title,
            style: const TextStyle(
                color: Color(0xFF6B7280),
                fontSize: 12,
                fontWeight: FontWeight.w500)),
        const SizedBox(height: 10),
        child,
      ],
    ),
  );
}

class _WordChips extends StatelessWidget {
  final List<String> words;
  final Color color;
  final void Function(String) onTap;
  const _WordChips({required this.words, required this.color, required this.onTap});

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 6,
    children: words.take(8).map((w) => GestureDetector(
      onTap: () => onTap(w),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: color.withOpacity(0.1),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Text(w,
            style: TextStyle(color: color, fontSize: 14)),
      ),
    )).toList(),
  );
}

Widget _Badge(String label, Color color) => Container(
  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
  decoration: BoxDecoration(
    color: color.withOpacity(0.15),
    borderRadius: BorderRadius.circular(6),
  ),
  child: Text(label,
      style: TextStyle(
          color: color, fontSize: 11, fontWeight: FontWeight.w600)),
);

class _NotFound extends StatelessWidget {
  final String word;
  const _NotFound({required this.word});

  @override
  Widget build(BuildContext context) => Center(
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        const Icon(Icons.search_off_rounded,
            size: 48, color: Color(0xFF6B7280)),
        const SizedBox(height: 12),
        Text('Không tìm thấy "$word"',
            style: const TextStyle(color: Colors.white, fontSize: 16)),
        const SizedBox(height: 6),
        const Text('Thử từ khác hoặc đổi ngôn ngữ',
            style: TextStyle(color: Color(0xFF6B7280))),
      ],
    ),
  );
}
class _StandaloneGroupSelectorSheet extends StatefulWidget {
  final List<Map<String, dynamic>> groups;
  final String userId;
  final void Function(List<String>) onDone;

  const _StandaloneGroupSelectorSheet({
    required this.groups,
    required this.userId,
    required this.onDone,
  });

  @override
  State<_StandaloneGroupSelectorSheet> createState() =>
      _StandaloneGroupSelectorSheetState();
}

class _StandaloneGroupSelectorSheetState
    extends State<_StandaloneGroupSelectorSheet> {
  final Set<String> _selected = {};
  final _nameCtrl = TextEditingController();
  bool _creating = false;

  @override
  void dispose() {
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _createGroup() async {
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) return;

    final newGroup = await DictionaryApiClient().createGroup(
      name: name,
      userId: widget.userId,
    );

    if (!mounted) return;
    setState(() {
      widget.groups.add(newGroup);
      _selected.add(newGroup['id'] as String);
      _creating = false;
      _nameCtrl.clear();
    });
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom,
          left: 20,
          right: 20,
          top: 20,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Lưu vào nhóm',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                TextButton(
                  onPressed: () => widget.onDone(_selected.toList()),
                  child: const Text(
                    'Xong',
                    style: TextStyle(color: Color(0xFF2196F3)),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (widget.groups.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  'Chưa có nhóm nào',
                  style: TextStyle(color: Colors.grey.shade500),
                ),
              )
            else
              ...widget.groups.map((g) {
                final id = g['id'] as String;
                final selected = _selected.contains(id);

                return ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Text(
                    g['emoji'] ?? '📚',
                    style: const TextStyle(fontSize: 20),
                  ),
                  title: Text(
                    g['name'] ?? '',
                    style: const TextStyle(color: Colors.white),
                  ),
                  subtitle: Text(
                    '${g['word_count'] ?? 0} từ',
                    style: TextStyle(color: Colors.grey.shade500),
                  ),
                  trailing: Checkbox(
                    value: selected,
                    onChanged: (_) => setState(() {
                      if (selected) {
                        _selected.remove(id);
                      } else {
                        _selected.add(id);
                      }
                    }),
                    activeColor: const Color(0xFF2196F3),
                    side: BorderSide(color: Colors.grey.shade600),
                  ),
                  onTap: () => setState(() {
                    if (selected) {
                      _selected.remove(id);
                    } else {
                      _selected.add(id);
                    }
                  }),
                );
              }),
            const Divider(color: Color(0xFF2A2D3A)),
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
                    child: const Text(
                      'Tạo',
                      style: TextStyle(color: Color(0xFF2196F3)),
                    ),
                  ),
                  TextButton(
                    onPressed: () => setState(() => _creating = false),
                    child: Text(
                      'Huỷ',
                      style: TextStyle(color: Colors.grey.shade500),
                    ),
                  ),
                ],
              )
            else
              TextButton.icon(
                onPressed: () => setState(() => _creating = true),
                icon: const Icon(Icons.add_rounded, size: 18),
                label: const Text('Tạo nhóm mới'),
                style: TextButton.styleFrom(
                  foregroundColor: Colors.grey.shade400,
                ),
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }
}