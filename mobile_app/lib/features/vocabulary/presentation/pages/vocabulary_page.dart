// lib/features/vocabulary/presentation/pages/vocabulary_page.dart
// Sổ tay từ vựng — 2 tab: Nhóm tuỳ chỉnh | Nhóm thông minh
// ⭐ FIX: Flashcard mặt sau đầy đủ theo POS, input mode show mặt từ sau check,
//         FSRS debug panel, video clip navigation

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../../../../core/constants/api_constants.dart';
import '../../../../widgets/dictionary_popup.dart';
import '../../../../features/auth/presentation/pages/auth_page.dart';

// ─────────────────────────────────────────────────────────────────────────────
// ENTRY POINT
// ─────────────────────────────────────────────────────────────────────────────

class VocabularyPage extends StatelessWidget {
  const VocabularyPage({super.key});
  @override
  Widget build(BuildContext context) => const _VocabularyView();
}

class _VocabularyView extends StatefulWidget {
  const _VocabularyView();
  @override
  State<_VocabularyView> createState() => _VocabularyViewState();
}

class _VocabularyViewState extends State<_VocabularyView>
    with SingleTickerProviderStateMixin {
  late TabController _tab;
  final _api = DictionaryApiClient();
  String get _userId => AuthService.userId;

  List<Map<String, dynamic>> _customGroups = [];
  List<Map<String, dynamic>> _smartGroups  = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _tab = TabController(length: 2, vsync: this);
    _load();
  }

  @override
  void dispose() {
    _tab.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final results = await Future.wait([
        _api.getGroups(userId: _userId),
        _fetchSmartGroups(),
      ]);
      if (mounted) {
        setState(() {
          _customGroups = results[0];
          _smartGroups  = results[1];
          _loading      = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<List<Map<String, dynamic>>> _fetchSmartGroups() async {
    final uri = Uri.parse('${ApiConstants.baseUrl}/vocabulary/groups/smart')
        .replace(queryParameters: {'user_id': _userId});
    final res = await http.get(uri);
    if (res.statusCode != 200) return [];
    return List<Map<String, dynamic>>.from(jsonDecode(res.body));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(
        title: const Text('Sổ tay từ vựng'),
        actions: [
          IconButton(
            icon: const Icon(Icons.add_rounded),
            onPressed: _createGroup,
            tooltip: 'Tạo nhóm mới',
          ),
        ],
        bottom: TabBar(
          controller: _tab,
          labelColor: const Color(0xFF2196F3),
          unselectedLabelColor: const Color(0xFF6B7280),
          indicatorColor: const Color(0xFF2196F3),
          indicatorSize: TabBarIndicatorSize.label,
          tabs: const [Tab(text: 'Nhóm của tôi'), Tab(text: 'Thông minh')],
        ),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: Color(0xFF2196F3)))
          : TabBarView(
        controller: _tab,
        children: [
          _CustomGroupsTab(groups: _customGroups, userId: _userId,
              onRefresh: _load, onCreate: _createGroup),
          _SmartGroupsTab(groups: _smartGroups, userId: _userId,
              onRefresh: _load),
        ],
      ),
    );
  }

  Future<void> _createGroup() async {
    final result = await showModalBottomSheet<Map<String, dynamic>>(
      context: context, isScrollControlled: true,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => _CreateGroupSheet(userId: _userId),
    );
    if (result != null) setState(() => _customGroups.insert(0, result));
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// CUSTOM GROUPS TAB
// ─────────────────────────────────────────────────────────────────────────────

class _CustomGroupsTab extends StatelessWidget {
  final List<Map<String, dynamic>> groups;
  final String userId;
  final VoidCallback onRefresh;
  final VoidCallback onCreate;
  const _CustomGroupsTab({required this.groups, required this.userId,
    required this.onRefresh, required this.onCreate});

  @override
  Widget build(BuildContext context) {
    if (groups.isEmpty) {
      return _EmptyState(
        icon: Icons.bookmark_border_rounded,
        title: 'Chưa có nhóm nào',
        subtitle: 'Tạo nhóm để phân loại từ vựng\nvà ôn tập theo chủ đề',
        action: ElevatedButton.icon(
          onPressed: onCreate,
          icon: const Icon(Icons.add, size: 16),
          label: const Text('Tạo nhóm đầu tiên'),
          style: ElevatedButton.styleFrom(
            backgroundColor: const Color(0xFF2196F3),
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
          ),
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: () async => onRefresh(),
      color: const Color(0xFF2196F3),
      backgroundColor: const Color(0xFF1A1D26),
      child: ListView.separated(
        padding: const EdgeInsets.all(16),
        itemCount: groups.length,
        separatorBuilder: (_, __) => const SizedBox(height: 10),
        itemBuilder: (_, i) => _GroupCard(group: groups[i], userId: userId,
            onRefresh: onRefresh),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMART GROUPS TAB
// ─────────────────────────────────────────────────────────────────────────────

class _SmartGroupsTab extends StatelessWidget {
  final List<Map<String, dynamic>> groups;
  final String userId;
  final VoidCallback onRefresh;
  const _SmartGroupsTab({required this.groups, required this.userId,
    required this.onRefresh});

  static const _meta = {
    'due_today':     (Icons.local_fire_department_rounded, Color(0xFFFF5722), 'Cần ôn hôm nay'),
    'new_this_week': (Icons.auto_awesome_rounded,          Color(0xFF9C27B0), 'Từ mới tuần này'),
    'hard_words':    (Icons.psychology_rounded,            Color(0xFFFFC107), 'Hay quên nhất'),
  };

  @override
  Widget build(BuildContext context) {
    final filtered = groups.where((g) => (g['word_count'] ?? 0) > 0).toList();
    if (filtered.isEmpty) {
      return const _EmptyState(
        icon: Icons.auto_awesome_rounded,
        title: 'Chưa có dữ liệu',
        subtitle: 'Lưu từ vựng và bắt đầu ôn tập\nđể nhóm thông minh hoạt động',
      );
    }
    return RefreshIndicator(
      onRefresh: () async => onRefresh(),
      color: const Color(0xFF2196F3),
      backgroundColor: const Color(0xFF1A1D26),
      child: ListView.separated(
        padding: const EdgeInsets.all(16),
        itemCount: filtered.length,
        separatorBuilder: (_, __) => const SizedBox(height: 10),
        itemBuilder: (_, i) {
          final g   = filtered[i];
          final key = g['group_key'] as String? ?? '';
          final meta = _meta[key];
          return _SmartGroupCard(
            group: g, icon: meta?.$1 ?? Icons.folder_rounded,
            color: meta?.$2 ?? const Color(0xFF2196F3), userId: userId,
          );
        },
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// GROUP CARD
// ─────────────────────────────────────────────────────────────────────────────

class _GroupCard extends StatelessWidget {
  final Map<String, dynamic> group;
  final String userId;
  final VoidCallback onRefresh;
  const _GroupCard({required this.group, required this.userId, required this.onRefresh});

  Color get _color {
    try {
      final hex = group['color'] as String? ?? '#2196F3';
      return Color(int.parse(hex.replaceFirst('#', '0xFF')));
    } catch (_) { return const Color(0xFF2196F3); }
  }

  @override
  Widget build(BuildContext context) {
    final count = group['word_count'] ?? 0;
    final color = _color;
    return GestureDetector(
      onTap: () => Navigator.push(context, MaterialPageRoute(
        builder: (_) => WordListPage(groupId: group['id'] as String,
            groupName: group['name'] as String,
            emoji: group['emoji'] as String? ?? '📚',
            color: color, userId: userId),
      )),
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.white.withOpacity(0.06)),
        ),
        child: Row(
          children: [
            Container(
              width: 48, height: 48,
              decoration: BoxDecoration(color: color.withOpacity(0.15),
                  borderRadius: BorderRadius.circular(12)),
              child: Center(child: Text(group['emoji'] ?? '📚',
                  style: const TextStyle(fontSize: 22))),
            ),
            const SizedBox(width: 14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(group['name'] ?? '',
                  style: const TextStyle(color: Colors.white, fontSize: 15,
                      fontWeight: FontWeight.w600)),
              const SizedBox(height: 3),
              Text('$count từ',
                  style: const TextStyle(color: Color(0xFF6B7280), fontSize: 12)),
            ])),
            if (count > 0)
              GestureDetector(
                onTap: () async {
                  final mode = await showStudyModePicker(context);
                  if (mode == null || !context.mounted) return;
                  await Navigator.push(context, MaterialPageRoute(
                    builder: (_) => FlashcardSession(
                        groupId: group['id'] as String,
                        groupName: group['name'] as String,
                        userId: userId, initialMode: mode),
                  ));
                  onRefresh();
                },
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                  decoration: BoxDecoration(
                      color: color.withOpacity(0.15), borderRadius: BorderRadius.circular(8),
                      border: Border.all(color: color.withOpacity(0.3))),
                  child: Text('Ôn tập',
                      style: TextStyle(color: color, fontSize: 12,
                          fontWeight: FontWeight.w600)),
                ),
              ),
            const SizedBox(width: 8),
            Icon(Icons.chevron_right_rounded, color: Colors.grey.shade700, size: 20),
          ],
        ),
      ),
    );
  }
}

class _SmartGroupCard extends StatelessWidget {
  final Map<String, dynamic> group;
  final IconData icon;
  final Color color;
  final String userId;
  const _SmartGroupCard({required this.group, required this.icon,
    required this.color, required this.userId});

  @override
  Widget build(BuildContext context) {
    final count = group['word_count'] ?? 0;
    final name  = group['group_name'] ?? group['group_key'] ?? '';
    return GestureDetector(
      onTap: () async {
        final mode = await showStudyModePicker(context);
        if (mode == null || !context.mounted) return;
        await Navigator.push(context, MaterialPageRoute(
          builder: (_) => FlashcardSession(groupId: null, groupName: name,
              userId: userId, smartKey: group['group_key'] as String?,
              initialMode: mode),
        ));
      },
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
            color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(14),
            border: Border.all(color: color.withOpacity(0.2))),
        child: Row(
          children: [
            Container(width: 48, height: 48,
                decoration: BoxDecoration(color: color.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(12)),
                child: Icon(icon, color: color, size: 24)),
            const SizedBox(width: 14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(name, style: const TextStyle(color: Colors.white, fontSize: 15,
                  fontWeight: FontWeight.w600)),
              const SizedBox(height: 3),
              Text('$count từ cần ôn', style: TextStyle(color: color, fontSize: 12)),
            ])),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
              decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(8)),
              child: const Text('Ôn ngay',
                  style: TextStyle(color: Colors.white, fontSize: 12,
                      fontWeight: FontWeight.bold)),
            ),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// WORD LIST PAGE
// ─────────────────────────────────────────────────────────────────────────────

class WordListPage extends StatefulWidget {
  final String groupId;
  final String groupName;
  final String emoji;
  final Color color;
  final String userId;
  const WordListPage({super.key, required this.groupId, required this.groupName,
    required this.emoji, required this.color, required this.userId});
  @override
  State<WordListPage> createState() => _WordListPageState();
}

class _WordListPageState extends State<WordListPage> {
  List<Map<String, dynamic>> _words = [];
  bool _loading = true;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    final uri = Uri.parse('${ApiConstants.baseUrl}/vocabulary/saved')
        .replace(queryParameters: {
      'user_id': widget.userId, 'group_id': widget.groupId, 'limit': '100',
    });
    try {
      final res = await http.get(uri);
      if (res.statusCode == 200 && mounted) {
        setState(() {
          _words   = List<Map<String, dynamic>>.from(jsonDecode(res.body));
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(
        title: Row(children: [
          Text(widget.emoji, style: const TextStyle(fontSize: 20)),
          const SizedBox(width: 8), Text(widget.groupName),
        ]),
        actions: [
          if (_words.isNotEmpty)
            TextButton.icon(
              onPressed: () async {
                final mode = await showStudyModePicker(context);
                if (mode == null || !context.mounted) return;
                await Navigator.push(context, MaterialPageRoute(
                  builder: (_) => FlashcardSession(groupId: widget.groupId,
                      groupName: widget.groupName, userId: widget.userId,
                      initialMode: mode),
                ));
                _load();
              },
              icon: const Icon(Icons.play_arrow_rounded, size: 18),
              label: const Text('Ôn tập'),
              style: TextButton.styleFrom(foregroundColor: widget.color),
            ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: Color(0xFF2196F3)))
          : _words.isEmpty
          ? const _EmptyState(icon: Icons.bookmark_border_rounded,
          title: 'Nhóm trống', subtitle: 'Chưa có từ nào trong nhóm này')
          : ListView.separated(
        padding: const EdgeInsets.all(16),
        itemCount: _words.length,
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (_, i) => _WordTile(word: _words[i], userId: widget.userId,
            onDelete: () => setState(() => _words.removeAt(i))),
      ),
    );
  }
}

class _WordTile extends StatelessWidget {
  final Map<String, dynamic> word;
  final String userId;
  final VoidCallback onDelete;
  const _WordTile({required this.word, required this.userId, required this.onDelete});

  @override
  Widget build(BuildContext context) {
    final defs = (word['definition_snapshot'] is Map)
        ? Map<String, dynamic>.from(word['definition_snapshot'] as Map) : <String, dynamic>{};
    final general = defs['general'] is List
        ? List<String>.from(defs['general'] as List) : const <String>[];
    final firstDef = general.isNotEmpty ? general.first : '';

    Map<String, dynamic>? flashcard;
    final raw = word['flashcards'];
    if (raw is Map) flashcard = Map<String, dynamic>.from(raw);
    else if (raw is List && raw.isNotEmpty && raw.first is Map)
      flashcard = Map<String, dynamic>.from(raw.first as Map);

    final state = flashcard?['fsrs_state'] as String? ?? 'new';

    // ── FSRS details for debug ──────────────────────────────────────────────
    final stability    = (flashcard?['stability']    as num?)?.toStringAsFixed(2);
    final difficulty   = (flashcard?['difficulty']   as num?)?.toStringAsFixed(2);
    final nextReview   = flashcard?['next_review']   as String?;
    final reviewCount  = flashcard?['review_count']  as int?;

    return GestureDetector(
      onTap: () => showDictionaryPopup(context: context,
          word: word['word'] as String, language: word['language'] as String,
          userId: userId),
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
            color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(12),
            border: Border.all(color: Colors.white.withOpacity(0.05))),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Text(word['word'] ?? '', style: const TextStyle(
                    color: Colors.white, fontSize: 16, fontWeight: FontWeight.bold)),
                if (word['pinyin_snapshot'] != null) ...[
                  const SizedBox(width: 8),
                  Text(word['pinyin_snapshot'],
                      style: TextStyle(color: Colors.blue.shade400, fontSize: 13,
                          fontStyle: FontStyle.italic)),
                ],
              ]),
              if (firstDef.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 3),
                  child: Text(firstDef, maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: const TextStyle(color: Color(0xFF6B7280), fontSize: 13)),
                ),
              if (word['sentence_context'] != null)
                Padding(
                  padding: const EdgeInsets.only(top: 3),
                  child: Text('"${word['sentence_context']}"', maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: Colors.grey.shade700, fontSize: 12,
                          fontStyle: FontStyle.italic)),
                ),
            ])),
            const SizedBox(width: 8),
            _FsrsBadge(state),
            IconButton(
              icon: const Icon(Icons.delete_outline_rounded, color: Color(0xFF6B7280), size: 18),
              onPressed: () async {
                final ok = await showDialog<bool>(context: context, builder: (_) =>
                    AlertDialog(backgroundColor: const Color(0xFF1A1D26),
                      title: const Text('Xoá từ?', style: TextStyle(color: Colors.white)),
                      content: Text('Xoá "${word['word']}" khỏi sổ tay?',
                          style: const TextStyle(color: Color(0xFF6B7280))),
                      actions: [
                        TextButton(onPressed: () => Navigator.pop(context, false),
                            child: const Text('Huỷ')),
                        TextButton(onPressed: () => Navigator.pop(context, true),
                            child: const Text('Xoá', style: TextStyle(color: Colors.red))),
                      ],
                    ),
                );
                if (ok == true) {
                  await http.delete(Uri.parse(
                      '${ApiConstants.baseUrl}/vocabulary/saved/${word['id']}')
                      .replace(queryParameters: {'user_id': userId}));
                  onDelete();
                }
              },
              padding: EdgeInsets.zero, constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
            ),
          ]),
          // ── FSRS debug info ───────────────────────────────────────────────
          if (stability != null || nextReview != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: _FsrsDebugBar(
                stability: stability, difficulty: difficulty,
                nextReview: nextReview, reviewCount: reviewCount,
              ),
            ),
        ]),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// FSRS DEBUG BAR  (trực quan hoá FSRS)
// ─────────────────────────────────────────────────────────────────────────────

class _FsrsDebugBar extends StatelessWidget {
  final String? stability;
  final String? difficulty;
  final String? nextReview;
  final int? reviewCount;
  const _FsrsDebugBar({this.stability, this.difficulty,
    this.nextReview, this.reviewCount});

  String _fmtNextReview() {
    if (nextReview == null) return '—';
    try {
      final dt   = DateTime.parse(nextReview!).toLocal();
      final now  = DateTime.now();
      final diff = dt.difference(now);
      if (diff.isNegative) return '⚠ Quá hạn';
      if (diff.inMinutes < 60)  return 'Sau ${diff.inMinutes}p';
      if (diff.inHours  < 24)  return 'Sau ${diff.inHours}h';
      if (diff.inDays   < 30)  return 'Sau ${diff.inDays} ngày';
      return 'Sau ${(diff.inDays / 30).round()} tháng';
    } catch (_) { return nextReview!; }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
          color: const Color(0xFF252836), borderRadius: BorderRadius.circular(8)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.schedule_rounded, size: 11, color: Color(0xFF6B7280)),
          const SizedBox(width: 4),
          Text('Ôn: ${_fmtNextReview()}',
              style: const TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
          if (stability != null) ...[
            const SizedBox(width: 10),
            const Icon(Icons.memory_rounded, size: 11, color: Color(0xFF6B7280)),
            const SizedBox(width: 4),
            Text('S:$stability',
                style: const TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
          ],
          if (difficulty != null) ...[
            const SizedBox(width: 10),
            Text('D:$difficulty',
                style: const TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
          ],
          if (reviewCount != null) ...[
            const SizedBox(width: 10),
            Text('×$reviewCount',
                style: const TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
          ],
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// FLASHCARD SESSION
// ─────────────────────────────────────────────────────────────────────────────

class FlashcardSession extends StatefulWidget {
  final String? groupId;
  final String groupName;
  final String userId;
  final String? smartKey;
  final String initialMode;
  const FlashcardSession({super.key, required this.groupId, required this.groupName,
    required this.userId, this.smartKey, this.initialMode = 'flip'});
  @override
  State<FlashcardSession> createState() => _FlashcardSessionState();
}

Future<String?> showStudyModePicker(BuildContext context) {
  return showModalBottomSheet<String>(
    context: context,
    backgroundColor: const Color(0xFF1A1D26),
    shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
    builder: (_) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          const Text('Chọn kiểu ôn tập',
              style: TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 16),
          _StudyModeTile(icon: Icons.style_rounded, title: 'Flashcard thường',
              subtitle: 'Xem từ → lật thẻ → tự đánh giá',
              onTap: () => Navigator.pop(context, 'flip')),
          const SizedBox(height: 10),
          _StudyModeTile(icon: Icons.edit_rounded, title: 'Nhập đáp án',
              subtitle: 'Xem nghĩa → tự nhập từ vựng',
              onTap: () => Navigator.pop(context, 'input')),
          const SizedBox(height: 12),
        ]),
      ),
    ),
  );
}

class _StudyModeTile extends StatelessWidget {
  final IconData icon; final String title, subtitle;
  final VoidCallback onTap;
  const _StudyModeTile({required this.icon, required this.title,
    required this.subtitle, required this.onTap});
  @override
  Widget build(BuildContext context) => InkWell(
    onTap: onTap, borderRadius: BorderRadius.circular(14),
    child: Container(
      width: double.infinity, padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(color: const Color(0xFF252836),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.white.withOpacity(0.06))),
      child: Row(children: [
        Icon(icon, color: const Color(0xFF2196F3)),
        const SizedBox(width: 12),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text(subtitle, style: const TextStyle(color: Color(0xFF6B7280), fontSize: 12)),
        ])),
      ]),
    ),
  );
}

class _FlashcardSessionState extends State<FlashcardSession> {
  List<Map<String, dynamic>> _cards = [];
  int _currentIdx = 0;
  bool _flipped   = false;
  bool _loading   = true;
  bool _sessionDone = false;
  int _correct = 0, _total = 0;
  String _mode = 'flip';

  // ── FSRS debug ──────────────────────────────────────────────────────────
  bool _showFsrsDebug = false;
  List<Map<String, dynamic>> _ratingHistory = [];
  // Labels thực từ server cho lần ôn tiếp — cập nhật khi preview
  Map<int, String> _previewLabels = {};

  @override
  void initState() {
    super.initState();
    _mode = widget.initialMode;
    _loadCards();
  }

  Future<void> _loadCards() async {
    setState(() => _loading = true);
    final params = <String, String>{'user_id': widget.userId, 'limit': '20'};
    if (widget.groupId != null) params['group_id'] = widget.groupId!;
    if (widget.smartKey != null) params['smart_key'] = widget.smartKey!;

    final uri = Uri.parse('${ApiConstants.baseUrl}/vocabulary/flashcards/due')
        .replace(queryParameters: params);
    try {
      final res = await http.get(uri);
      if (!mounted) return;
      if (res.statusCode == 200) {
        final data  = jsonDecode(res.body) as Map<String, dynamic>;
        final cards = List<Map<String, dynamic>>.from(data['cards'] ?? []);
        setState(() {
          _cards = cards; _currentIdx = 0; _flipped = false;
          _loading = false; _sessionDone = cards.isEmpty;
        });
      } else {
        setState(() { _cards = []; _loading = false; _sessionDone = true; });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() { _cards = []; _loading = false; _sessionDone = true; });
    }
  }

  Future<void> _rate(
      int rating, {
        String? userInput,
        bool? isCorrect,
      }) async {
    if (_currentIdx >= _cards.length) return;

    final card = _cards[_currentIdx];
    final flashcardId = (card['flashcard_id'] ?? card['id']) as String?;
    if (flashcardId == null) return;

    if (rating >= 3) {
      setState(() => _correct++);
    }
    setState(() => _total++);

    _ratingHistory.add({
      'word': card['word'],
      'rating': rating,
      'label': _ratingLabel(rating),
      'at': DateTime.now().toIso8601String(),
      if (userInput != null) 'user_input': userInput,
      if (isCorrect != null) 'is_correct': isCorrect,
    });

    final res = await http.post(
      Uri.parse('${ApiConstants.baseUrl}/vocabulary/flashcards/rate')
          .replace(queryParameters: {'user_id': widget.userId}),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'flashcard_id': flashcardId,
        'rating': rating,
        'review_mode': _mode,
        'user_input': userInput,
        'is_correct': isCorrect,
      }),
    );

    if (res.statusCode == 200) {
      try {
        final resp = jsonDecode(res.body) as Map<String, dynamic>;
        final nextInterval = resp['interval_days'] ?? 0;
        final nextLabel = resp['next_review_label'] as String? ?? '';
        final nextReview = resp['next_due'];

        if (_ratingHistory.isNotEmpty) {
          _ratingHistory.last['next_interval'] = nextInterval;
          _ratingHistory.last['next_label'] = nextLabel;
          _ratingHistory.last['next_review'] = nextReview;
        }
      } catch (_) {}
    }

    if (mounted) {
      setState(() => _previewLabels = {});
    }

    setState(() {
      _flipped = false;
      if (_currentIdx + 1 >= _cards.length) {
        _sessionDone = true;
      } else {
        _currentIdx++;
      }
    });
  }

  String _ratingLabel(int r) => switch (r) {
    1 => 'Quên', 2 => 'Khó', 3 => 'Ổn', 4 => 'Dễ', _ => '?',
  };

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(
        title: Text(widget.groupName),
        actions: [
          // ── FSRS debug toggle ───────────────────────────────────────────
          IconButton(
            icon: Icon(_showFsrsDebug ? Icons.analytics : Icons.analytics_outlined,
                color: _showFsrsDebug ? const Color(0xFF2196F3) : Colors.grey),
            tooltip: 'FSRS debug',
            onPressed: () => setState(() => _showFsrsDebug = !_showFsrsDebug),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: Color(0xFF2196F3)))
          : _sessionDone
          ? _buildDone()
          : Column(children: [
        if (_showFsrsDebug) _buildFsrsDebugPanel(),
        Expanded(child: _buildCard()),
      ]),
    );
  }

  // ── FSRS debug panel ──────────────────────────────────────────────────────
  Widget _buildFsrsDebugPanel() {
    final card = (_cards.isNotEmpty && _currentIdx < _cards.length)
        ? _cards[_currentIdx] : null;
    final stability   = (card?['stability']   as num?)?.toStringAsFixed(2) ?? '—';
    final difficulty  = (card?['difficulty']  as num?)?.toStringAsFixed(2) ?? '—';
    final nextReview  = card?['next_review']  as String?;
    final reviewCount = card?['review_count'] as int? ?? 0;
    final state       = card?['fsrs_state']   as String? ?? 'new';

    String nextStr = '—';
    if (nextReview != null) {
      try {
        final dt   = DateTime.parse(nextReview).toLocal();
        final diff = dt.difference(DateTime.now());
        nextStr = diff.isNegative ? '⚠ Quá hạn'
            : diff.inMinutes < 60 ? '${diff.inMinutes}p'
            : diff.inHours  < 24 ? '${diff.inHours}h'
            : '${diff.inDays}d';
      } catch (_) { nextStr = nextReview; }
    }

    return Container(
      margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
          color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(12),
          border: Border.all(color: const Color(0xFF2196F3).withOpacity(0.3))),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Icon(Icons.analytics_outlined, size: 13, color: Color(0xFF2196F3)),
          const SizedBox(width: 6),
          const Text('FSRS Debug — Thẻ hiện tại',
              style: TextStyle(color: Color(0xFF2196F3), fontSize: 11,
                  fontWeight: FontWeight.w700)),
          const Spacer(),
          _FsrsBadge(state),
        ]),
        const SizedBox(height: 8),
        Wrap(spacing: 16, runSpacing: 4, children: [
          _DebugKV('S (Stability)', stability),
          _DebugKV('D (Difficulty)', difficulty),
          _DebugKV('Ôn tiếp', nextStr),
          _DebugKV('Lần ôn', '$reviewCount'),
        ]),
        if (_ratingHistory.isNotEmpty) ...[
          const SizedBox(height: 8),
          const Divider(color: Color(0xFF252836), height: 1),
          const SizedBox(height: 6),
          const Text('Lịch sử phiên này:',
              style: TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
          const SizedBox(height: 4),
          Wrap(spacing: 8, runSpacing: 4,
              children: _ratingHistory.reversed.take(5).map((h) {
                final ni = h['next_interval'];
                return Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                  decoration: BoxDecoration(
                      color: const Color(0xFF252836), borderRadius: BorderRadius.circular(6)),
                  child: Text(
                      '${h['word']} → ${h['label']}'
                          '${ni != null ? " (${ni}d)" : ""}',
                      style: const TextStyle(color: Colors.white70, fontSize: 10)),
                );
              }).toList()),
        ],
      ]),
    );
  }

  Widget _buildCard() {
    if (_cards.isEmpty || _currentIdx >= _cards.length)
      return const Center(child: Text('Không còn thẻ', style: TextStyle(color: Colors.white70)));

    final card     = _cards[_currentIdx];
    final progress = (_currentIdx + 1) / _cards.length;

    return Column(children: [
      LinearProgressIndicator(value: progress,
          backgroundColor: const Color(0xFF252836),
          valueColor: const AlwaysStoppedAnimation(Color(0xFF2196F3)), minHeight: 3),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text('${_currentIdx + 1} / ${_cards.length}',
              style: const TextStyle(color: Color(0xFF6B7280), fontSize: 13)),
          Text('$_correct đúng',
              style: const TextStyle(color: Color(0xFF4CAF50), fontSize: 13)),
        ]),
      ),
      Expanded(child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 20),
        child: _mode == 'flip' ? _buildFlipCard(card) : _buildInputCard(card),
      )),
    ]);
  }

  // ── FLIP CARD ─────────────────────────────────────────────────────────────
  Widget _buildFlipCard(Map<String, dynamic> card) {
    return Column(children: [
      Expanded(
        child: GestureDetector(
          onTap: () => setState(() => _flipped = !_flipped),
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 300),
            child: _flipped
                ? _CardBack(key: const ValueKey('back'), card: card,
                onOpenVideo: _navigateToVideo)
                : _CardFront(key: const ValueKey('front'), card: card),
          ),
        ),
      ),
      if (!_flipped)
        Padding(
          padding: const EdgeInsets.only(bottom: 24),
          child: Text('Nhấn vào thẻ để xem đáp án',
              style: TextStyle(color: Colors.grey.shade600, fontSize: 13)),
        )
      else
        _buildRatingButtons(),
      const SizedBox(height: 16),
    ]);
  }

  // ── INPUT CARD ────────────────────────────────────────────────────────────
  Widget _buildInputCard(Map<String, dynamic> card) {
    final keyValue = (card['flashcard_id'] ?? card['id'] ?? _currentIdx).toString();

    return _InputCardWidget(
      key: ValueKey('input_$keyValue'),
      card: card,
      onRate: _rate,
      onOpenVideo: _navigateToVideo,
    );
  }

  void _navigateToVideo(String videoId, double? clipStart) {
    Navigator.pushNamed(context, '/video-player',
        arguments: {'videoId': videoId, 'seekTo': clipStart});
  }

  // Default sublabels khi chưa có data từ server (FSRS v5 defaults)
  static const _defaultLabels = {
    1: '< 1h', 2: '1 ngày', 3: '3 ngày', 4: '7 ngày'
  };

  Widget _buildRatingButtons() {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(children: [
        _RatingBtn(label: 'Quên', sublabel: _previewLabels[1] ?? _defaultLabels[1]!,
            color: const Color(0xFFFF5722), rating: 1, onRate: _rate),
        const SizedBox(width: 8),
        _RatingBtn(label: 'Khó',  sublabel: _previewLabels[2] ?? _defaultLabels[2]!,
            color: const Color(0xFFFFC107), rating: 2, onRate: _rate),
        const SizedBox(width: 8),
        _RatingBtn(label: 'Ổn',   sublabel: _previewLabels[3] ?? _defaultLabels[3]!,
            color: const Color(0xFF4CAF50), rating: 3, onRate: _rate),
        const SizedBox(width: 8),
        _RatingBtn(label: 'Dễ',   sublabel: _previewLabels[4] ?? _defaultLabels[4]!,
            color: const Color(0xFF2196F3), rating: 4, onRate: _rate),
      ]),
    );
  }

  Widget _buildDone() {
    final pct   = _total == 0 ? 0 : (_correct / _total * 100).round();
    final color = pct >= 80 ? const Color(0xFF4CAF50)
        : pct >= 50 ? const Color(0xFFFFC107) : const Color(0xFFFF5722);
    return Center(child: Padding(
      padding: const EdgeInsets.all(32),
      child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
        Text(pct >= 80 ? '🎉' : pct >= 50 ? '💪' : '📚',
            style: const TextStyle(fontSize: 56)),
        const SizedBox(height: 16),
        const Text('Phiên ôn tập hoàn tất!',
            style: TextStyle(color: Colors.white, fontSize: 22,
                fontWeight: FontWeight.bold)),
        const SizedBox(height: 24),
        Container(
          padding: const EdgeInsets.symmetric(vertical: 24, horizontal: 32),
          decoration: BoxDecoration(color: color.withOpacity(0.1),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: color.withOpacity(0.3))),
          child: Column(children: [
            Text('$pct%', style: TextStyle(color: color, fontSize: 52,
                fontWeight: FontWeight.bold)),
            Text('$_correct / $_total thẻ đúng',
                style: const TextStyle(color: Color(0xFF6B7280))),
          ]),
        ),
        // ── FSRS session summary ──────────────────────────────────────────
        if (_ratingHistory.isNotEmpty) ...[
          const SizedBox(height: 16),
          _FsrsSessionSummary(history: _ratingHistory),
        ],
        const SizedBox(height: 28),
        Row(children: [
          Expanded(child: OutlinedButton(
            onPressed: () async {
              setState(() { _currentIdx = 0; _flipped = false; _sessionDone = false;
              _correct = 0; _total = 0; _loading = true; _cards = [];
              _ratingHistory = []; });
              await _loadCards();
            },
            style: OutlinedButton.styleFrom(foregroundColor: Colors.white,
                side: BorderSide(color: Colors.grey.shade700),
                padding: const EdgeInsets.symmetric(vertical: 14)),
            child: const Text('Ôn lại'),
          )),
          const SizedBox(width: 12),
          Expanded(child: ElevatedButton(
            onPressed: () => Navigator.pop(context),
            style: ElevatedButton.styleFrom(backgroundColor: const Color(0xFF2196F3),
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(vertical: 14)),
            child: const Text('Xong'),
          )),
        ]),
      ]),
    ));
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// CARD FRONT  (chế độ flip: hiển thị từ + pinyin)
// ─────────────────────────────────────────────────────────────────────────────

class _CardFront extends StatelessWidget {
  final Map<String, dynamic> card;
  const _CardFront({super.key, required this.card});

  @override
  Widget build(BuildContext context) {
    final word   = card['word'] as String? ?? '';
    final pinyin = card['pinyin_snapshot'] as String?;

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(28),
      decoration: BoxDecoration(
          color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(20),
          border: Border.all(color: Colors.white.withOpacity(0.08))),
      child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
        Text(word, style: const TextStyle(color: Colors.white, fontSize: 44,
            fontWeight: FontWeight.bold)),
        if (pinyin != null)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Text(pinyin, style: TextStyle(color: Colors.blue.shade400,
                fontSize: 22, fontStyle: FontStyle.italic)),
          ),
        const SizedBox(height: 20),
        Text('Nhấn để xem nghĩa',
            style: TextStyle(color: Colors.grey.shade600, fontSize: 13)),
      ]),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// CARD BACK  (chế độ flip: hiển thị nghĩa + POS + ví dụ + video)
// ─────────────────────────────────────────────────────────────────────────────

class _CardBack extends StatelessWidget {
  final Map<String, dynamic> card;
  final void Function(String videoId, double? clipStart)? onOpenVideo;
  const _CardBack({super.key, required this.card, this.onOpenVideo});

  @override
  Widget build(BuildContext context) {
    final word              = card['word'] as String? ?? '';
    final pinyin            = card['pinyin_snapshot'] as String?;
    final context_          = card['sentence_context']    as String?;
    final contextTrans      = card['context_translation'] as String?;
    final clipStart         = card['clip_start']          as num?;
    final videoId           = card['video_id']            as String?;
    final grouped           = _groupByPos(card['definition_snapshot']);
    final allDefs           = _extractDefinitions(card['definition_snapshot']);

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
          color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(20),
          border: Border.all(color: const Color(0xFF2196F3).withOpacity(0.3))),
      child: SingleChildScrollView(
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          // ── Word + pinyin reminder ──────────────────────────────────────
          Text(word, style: const TextStyle(color: Color(0xFF64B5F6), fontSize: 24,
              fontWeight: FontWeight.bold)),
          if (pinyin != null)
            Text(pinyin, style: TextStyle(color: Colors.blue.shade300,
                fontSize: 15, fontStyle: FontStyle.italic)),
          const SizedBox(height: 12),
          const Divider(color: Color(0xFF252836)),
          const SizedBox(height: 10),

          // ── Definitions grouped by POS ──────────────────────────────────
          if (grouped.isNotEmpty)
            ...grouped.entries.take(4).map((e) => _PosSection(
                posKey: e.key, defs: e.value))
          else if (allDefs.isNotEmpty)
            ...allDefs.take(4).map((d) => Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Text(d, textAlign: TextAlign.center,
                  style: const TextStyle(color: Colors.white, fontSize: 18, height: 1.4)),
            ))
          else
            const Text('Chưa có nghĩa',
                style: TextStyle(color: Color(0xFF6B7280), fontSize: 18)),

          // ── Example sentence ────────────────────────────────────────────
          if (context_ != null) ...[
            const SizedBox(height: 14),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: const Color(0xFF252836),
                  borderRadius: BorderRadius.circular(10)),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('📖 Ví dụ', style: TextStyle(
                    color: Colors.grey.shade500, fontSize: 11,
                    fontWeight: FontWeight.w600)),
                const SizedBox(height: 4),
                Text('"$context_"', style: TextStyle(
                    color: Colors.grey.shade300, fontSize: 14,
                    fontStyle: FontStyle.italic)),
                if (contextTrans != null) ...[
                  const SizedBox(height: 4),
                  Text(contextTrans,
                      style: TextStyle(color: Colors.grey.shade500, fontSize: 12)),
                ],
              ]),
            ),
          ],

          // ── Video clip button ───────────────────────────────────────────
          if (videoId != null && clipStart != null) ...[
            const SizedBox(height: 12),
            GestureDetector(
              onTap: () => onOpenVideo?.call(videoId, clipStart.toDouble()),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                decoration: BoxDecoration(
                    color: const Color(0xFF2196F3).withOpacity(0.15),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                        color: const Color(0xFF2196F3).withOpacity(0.4))),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.play_circle_rounded,
                      color: Color(0xFF2196F3), size: 18),
                  const SizedBox(width: 8),
                  Text('Xem clip ngữ cảnh', style: TextStyle(
                      color: Colors.blue.shade300, fontSize: 13,
                      fontWeight: FontWeight.w500)),
                ]),
              ),
            ),
          ],
        ]),
      ),
    );
  }
}

// ── POS section in CardBack ──────────────────────────────────────────────────

class _PosSection extends StatelessWidget {
  final String posKey;
  final List<String> defs;
  const _PosSection({required this.posKey, required this.defs});

  @override
  Widget build(BuildContext context) {
    final color = _posColor(posKey);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
            decoration: BoxDecoration(
                color: color.withOpacity(0.18), borderRadius: BorderRadius.circular(6)),
            child: Text(_posLabel(posKey), style: TextStyle(
                color: color, fontSize: 10, fontWeight: FontWeight.w700)),
          ),
        ]),
        const SizedBox(height: 6),
        ...defs.take(2).map((d) => Padding(
          padding: const EdgeInsets.only(bottom: 4, left: 4),
          child: Text('• $d', style: const TextStyle(
              color: Colors.white, fontSize: 15, height: 1.35)),
        )),
      ]),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// INPUT CARD WIDGET
// ─────────────────────────────────────────────────────────────────────────────

class _InputCardWidget extends StatefulWidget {
  final Map<String, dynamic> card;
  final Future<void> Function(
      int, {
      String? userInput,
      bool? isCorrect,
      }) onRate;
  final void Function(String videoId, double? clipStart) onOpenVideo;

  const _InputCardWidget({
    super.key,
    required this.card,
    required this.onRate,
    required this.onOpenVideo,
  });

  @override
  State<_InputCardWidget> createState() => _InputCardWidgetState();
}

class _InputCardWidgetState extends State<_InputCardWidget> {
  final _ctrl = TextEditingController();
  bool _checked = false, _isCorrect = false;

  @override
  void dispose() { _ctrl.dispose(); super.dispose(); }

  void _check() {
    final answer = _normalizeAnswer(_ctrl.text);
    final target = _normalizeAnswer(widget.card['word'] as String? ?? '');
    setState(() {
      _checked = true;
      _isCorrect = answer == target;
    });
  }


  @override
  void didUpdateWidget(covariant _InputCardWidget oldWidget) {
    super.didUpdateWidget(oldWidget);

    final oldId =
    (oldWidget.card['flashcard_id'] ?? oldWidget.card['id'] ?? '').toString();
    final newId =
    (widget.card['flashcard_id'] ?? widget.card['id'] ?? '').toString();

    if (oldId != newId) {
      _ctrl.clear();
      _checked = false;
      _isCorrect = false;
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final firstDef = _firstDefinition(widget.card['definition_snapshot']);
    final grouped  = _groupByPos(widget.card['definition_snapshot']);
    final word     = widget.card['word'] as String? ?? '';
    final pinyin   = widget.card['pinyin_snapshot'] as String?;
    final videoId  = widget.card['video_id']   as String?;
    final clipStart= widget.card['clip_start'] as num?;

    return Column(children: [
      // ── Prompt card ───────────────────────────────────────────────────────
      Expanded(
        child: Container(
          width: double.infinity,
          padding: const EdgeInsets.all(24),
          decoration: BoxDecoration(
              color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(20),
              border: Border.all(color: Colors.white.withOpacity(0.08))),
          child: _checked
          // ── AFTER CHECK: show full word face (like CardBack) ──────────
              ? SingleChildScrollView(child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              // Result indicator
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                decoration: BoxDecoration(
                    color: (_isCorrect ? const Color(0xFF4CAF50) : const Color(0xFFFF5722))
                        .withOpacity(0.15),
                    borderRadius: BorderRadius.circular(8)),
                child: Text(
                    _isCorrect ? '✓ Chính xác!' : '✗ Đáp án: $word',
                    style: TextStyle(
                        color: _isCorrect ? const Color(0xFF4CAF50) : const Color(0xFFFF5722),
                        fontWeight: FontWeight.w600, fontSize: 14)),
              ),
              const SizedBox(height: 14),

              // Word + pinyin
              Text(word, style: const TextStyle(color: Colors.white,
                  fontSize: 38, fontWeight: FontWeight.bold)),
              if (pinyin != null)
                Text(pinyin, style: TextStyle(color: Colors.blue.shade400,
                    fontSize: 18, fontStyle: FontStyle.italic)),
              const SizedBox(height: 12),
              const Divider(color: Color(0xFF252836)),
              const SizedBox(height: 8),

              // Definitions by POS
              if (grouped.isNotEmpty)
                ...grouped.entries.take(3).map((e) =>
                    _PosSection(posKey: e.key, defs: e.value))
              else if (firstDef.isNotEmpty)
                Text(firstDef, textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white,
                        fontSize: 18, height: 1.4)),

              // Video clip button
              if (videoId != null && clipStart != null) ...[
                const SizedBox(height: 10),
                GestureDetector(
                  onTap: () => widget.onOpenVideo(videoId, clipStart.toDouble()),
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                        horizontal: 14, vertical: 8),
                    decoration: BoxDecoration(
                        color: const Color(0xFF2196F3).withOpacity(0.15),
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(
                            color: const Color(0xFF2196F3).withOpacity(0.4))),
                    child: Row(mainAxisSize: MainAxisSize.min, children: [
                      const Icon(Icons.play_circle_rounded,
                          color: Color(0xFF2196F3), size: 16),
                      const SizedBox(width: 6),
                      Text('Xem clip ngữ cảnh', style: TextStyle(
                          color: Colors.blue.shade300, fontSize: 12,
                          fontWeight: FontWeight.w500)),
                    ]),
                  ),
                ),
              ],
            ],
          ))
          // ── BEFORE CHECK: show meaning prompt ────────────────────────
              : LayoutBuilder(
            builder: (context, constraints) {
              return SingleChildScrollView(
                child: ConstrainedBox(
                  constraints: BoxConstraints(minHeight: constraints.maxHeight),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      Text(
                        'Nhập từ có nghĩa là:',
                        style: TextStyle(color: Colors.grey.shade500, fontSize: 13),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 14),
                      if (grouped.isNotEmpty)
                        ...grouped.entries.take(2).map((e) => _PosSection(
                          posKey: e.key,
                          defs: e.value,
                        ))
                      else
                        Text(
                          firstDef.isNotEmpty ? firstDef : 'Không có nghĩa',
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 20,
                            height: 1.4,
                          ),
                        ),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
      ),
      const SizedBox(height: 16),

      // ── Input field ───────────────────────────────────────────────────────
      TextField(
        controller: _ctrl,
        autofocus: true,
        enabled: !_checked,
        style: const TextStyle(color: Colors.white, fontSize: 18),
        textAlign: TextAlign.center,
        onChanged: (_) => setState(() {}),
        decoration: InputDecoration(
          hintText: 'Nhập từ...',
          hintStyle: const TextStyle(color: Color(0xFF6B7280)),
          filled: true, fillColor: const Color(0xFF1A1D26),
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(12),
              borderSide: BorderSide(
                  color: _checked
                      ? (_isCorrect ? const Color(0xFF4CAF50) : const Color(0xFFFF5722))
                      : const Color(0xFF252836))),
          enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Color(0xFF252836))),
          focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Color(0xFF2196F3), width: 1.5)),
        ),
        onSubmitted: (_) => !_checked ? _check() : null,
      ),
      const SizedBox(height: 12),

      // ── Action buttons ────────────────────────────────────────────────────
      if (!_checked)
        SizedBox(width: double.infinity, child: ElevatedButton(
          onPressed: _ctrl.text.trim().isEmpty ? null : _check,
          style: ElevatedButton.styleFrom(backgroundColor: const Color(0xFF2196F3),
              foregroundColor: Colors.white,
              padding: const EdgeInsets.symmetric(vertical: 14),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12))),
          child: const Text('Kiểm tra', style: TextStyle(fontWeight: FontWeight.w600)),
        ))
      else
        Row(children: [
          _RatingBtn(
            label: 'Quên',
            sublabel: '',
            color: const Color(0xFFFF5722),
            rating: 1,
            onRate: (rating) => widget.onRate(
              rating,
              userInput: _ctrl.text.trim(),
              isCorrect: _isCorrect,
            ),
          ),
          const SizedBox(width: 8),
          _RatingBtn(
            label: 'Khó',
            sublabel: '',
            color: const Color(0xFFFFC107),
            rating: 2,
            onRate: (rating) => widget.onRate(
              rating,
              userInput: _ctrl.text.trim(),
              isCorrect: _isCorrect,
            ),
          ),
          const SizedBox(width: 8),
          _RatingBtn(
            label: 'Ổn',
            sublabel: '',
            color: const Color(0xFF4CAF50),
            rating: 3,
            onRate: (rating) => widget.onRate(
              rating,
              userInput: _ctrl.text.trim(),
              isCorrect: _isCorrect,
            ),
          ),
          const SizedBox(width: 8),
          _RatingBtn(
            label: 'Dễ',
            sublabel: '',
            color: const Color(0xFF2196F3),
            rating: 4,
            onRate: (rating) => widget.onRate(
              rating,
              userInput: _ctrl.text.trim(),
              isCorrect: _isCorrect,
            ),
          ),
        ]),
      const SizedBox(height: 16),
    ]);
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// FSRS SESSION SUMMARY
// ─────────────────────────────────────────────────────────────────────────────

class _FsrsSessionSummary extends StatelessWidget {
  final List<Map<String, dynamic>> history;
  const _FsrsSessionSummary({required this.history});

  @override
  Widget build(BuildContext context) {
    final counts = <int, int>{1: 0, 2: 0, 3: 0, 4: 0};
    for (final h in history) { counts[(h['rating'] as int)] = (counts[h['rating'] as int] ?? 0) + 1; }

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
          color: const Color(0xFF1A1D26), borderRadius: BorderRadius.circular(12),
          border: Border.all(color: Colors.white.withOpacity(0.06))),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Phân bổ đánh giá phiên này:',
            style: TextStyle(color: Color(0xFF6B7280), fontSize: 11,
                fontWeight: FontWeight.w600)),
        const SizedBox(height: 8),
        Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
          _RatingStat('Quên', counts[1] ?? 0, const Color(0xFFFF5722)),
          _RatingStat('Khó',  counts[2] ?? 0, const Color(0xFFFFC107)),
          _RatingStat('Ổn',   counts[3] ?? 0, const Color(0xFF4CAF50)),
          _RatingStat('Dễ',   counts[4] ?? 0, const Color(0xFF2196F3)),
        ]),
        if (history.any((h) => h['next_interval'] != null)) ...[
          const SizedBox(height: 10),
          const Text('Lần ôn tiếp theo (sample):',
              style: TextStyle(color: Color(0xFF6B7280), fontSize: 11)),
          const SizedBox(height: 4),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: history
                .where((h) => h['next_interval'] != null || h['next_label'] != null)
                .take(5)
                .map((h) => Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
              decoration: BoxDecoration(
                color: const Color(0xFF252836),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                '${h['word']}: ${h['next_label'] ?? "${h['next_interval']}d"}',
                style: const TextStyle(color: Colors.white70, fontSize: 10),
              ),
            ))
                .toList(),
          ),
        ],
      ]),
    );
  }
}

class _RatingStat extends StatelessWidget {
  final String label; final int count; final Color color;
  const _RatingStat(this.label, this.count, this.color);
  @override
  Widget build(BuildContext context) => Column(children: [
    Text('$count', style: TextStyle(color: color, fontSize: 20,
        fontWeight: FontWeight.bold)),
    Text(label, style: TextStyle(color: color.withOpacity(0.7), fontSize: 11)),
  ]);
}

class _DebugKV extends StatelessWidget {
  final String k, v;
  const _DebugKV(this.k, this.v);
  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
    Text('$k: ', style: const TextStyle(color: Color(0xFF6B7280), fontSize: 10)),
    Text(v, style: const TextStyle(color: Colors.white70, fontSize: 10,
        fontWeight: FontWeight.w600)),
  ]);
}

// ─────────────────────────────────────────────────────────────────────────────
// CREATE GROUP SHEET
// ─────────────────────────────────────────────────────────────────────────────

class _CreateGroupSheet extends StatefulWidget {
  final String userId;
  const _CreateGroupSheet({required this.userId});
  @override
  State<_CreateGroupSheet> createState() => _CreateGroupSheetState();
}

class _CreateGroupSheetState extends State<_CreateGroupSheet> {
  final _nameCtrl = TextEditingController();
  String _emoji = '📚', _color = '#2196F3';
  bool _saving = false;

  static const _emojis = ['📚', '🎯', '💼', '🍜', '🎵', '✈️', '🏠', '💬', '📖', '⭐'];
  static const List<(String, Color)> _colors = [
    ('#2196F3', Color(0xFF2196F3)), ('#4CAF50', Color(0xFF4CAF50)),
    ('#FF5722', Color(0xFFFF5722)), ('#9C27B0', Color(0xFF9C27B0)),
    ('#FFC107', Color(0xFFFFC107)), ('#00BCD4', Color(0xFF00BCD4)),
    ('#E91E63', Color(0xFFE91E63)),
  ];

  @override
  void dispose() { _nameCtrl.dispose(); super.dispose(); }

  Future<void> _save() async {
    if (_nameCtrl.text.trim().isEmpty) return;
    setState(() => _saving = true);
    try {
      final client = DictionaryApiClient();
      final result = await client.createGroup(name: _nameCtrl.text.trim(),
          userId: widget.userId, emoji: _emoji, color: _color);
      if (mounted) Navigator.pop(context, result);
    } catch (_) {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom + 24,
          left: 24, right: 24, top: 20),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Center(child: Container(width: 40, height: 4,
              decoration: BoxDecoration(color: Colors.grey.shade700,
                  borderRadius: BorderRadius.circular(2)))),
          const SizedBox(height: 20),
          const Text('Tạo nhóm mới', style: TextStyle(color: Colors.white,
              fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 16),
          TextField(controller: _nameCtrl, autofocus: true,
              style: const TextStyle(color: Colors.white),
              decoration: const InputDecoration(hintText: 'Tên nhóm...',
                  filled: true, fillColor: Color(0xFF252836))),
          const SizedBox(height: 16),
          Text('Biểu tượng', style: TextStyle(color: Colors.grey.shade400, fontSize: 13)),
          const SizedBox(height: 8),
          Wrap(spacing: 8, children: _emojis.map((e) => GestureDetector(
            onTap: () => setState(() => _emoji = e),
            child: Container(padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                    color: _emoji == e ? const Color(0xFF2196F3).withOpacity(0.2)
                        : const Color(0xFF252836),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: _emoji == e
                        ? const Color(0xFF2196F3) : Colors.transparent)),
                child: Text(e, style: const TextStyle(fontSize: 20))),
          )).toList()),
          const SizedBox(height: 16),
          Text('Màu sắc', style: TextStyle(color: Colors.grey.shade400, fontSize: 13)),
          const SizedBox(height: 8),
          Row(children: _colors.map((item) {
            final (hex, col) = item;
            return GestureDetector(
              onTap: () => setState(() => _color = hex),
              child: Container(width: 32, height: 32,
                  margin: const EdgeInsets.only(right: 8),
                  decoration: BoxDecoration(color: col, shape: BoxShape.circle,
                      border: Border.all(
                          color: _color == hex ? Colors.white : Colors.transparent,
                          width: 2.5))),
            );
          }).toList()),
          const SizedBox(height: 24),
          SizedBox(width: double.infinity, child: ElevatedButton(
            onPressed: _saving ? null : _save,
            style: ElevatedButton.styleFrom(backgroundColor: const Color(0xFF2196F3),
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12))),
            child: _saving
                ? const SizedBox(width: 20, height: 20,
                child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                : const Text('Tạo nhóm', style: TextStyle(fontWeight: FontWeight.bold)),
          )),
        ],
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _RatingBtn extends StatelessWidget {
  final String label, sublabel; final Color color;
  final int rating; final Future<void> Function(int) onRate;
  const _RatingBtn({required this.label, required this.sublabel,
    required this.color, required this.rating, required this.onRate});
  @override
  Widget build(BuildContext context) => Expanded(
    child: GestureDetector(
      onTap: () => onRate(rating),
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(color: color.withOpacity(0.15),
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: color.withOpacity(0.3))),
        child: Column(children: [
          Text(label, style: TextStyle(color: color, fontSize: 13,
              fontWeight: FontWeight.bold)),
          if (sublabel.isNotEmpty)
            Text(sublabel, style: TextStyle(color: color.withOpacity(0.7), fontSize: 10)),
        ]),
      ),
    ),
  );
}

Widget _FsrsBadge(String state) {
  final (label, color) = switch (state) {
    'new'        => ('Mới',     const Color(0xFF6B7280)),
    'learning'   => ('Đang học',const Color(0xFF2196F3)),
    'review'     => ('Ôn tập',  const Color(0xFF4CAF50)),
    'relearning' => ('Quên',    const Color(0xFFFF5722)),
    _            => ('?',       const Color(0xFF6B7280)),
  };
  return Container(
    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
    decoration: BoxDecoration(color: color.withOpacity(0.15),
        borderRadius: BorderRadius.circular(6)),
    child: Text(label, style: TextStyle(color: color, fontSize: 10,
        fontWeight: FontWeight.w600)),
  );
}

class _EmptyState extends StatelessWidget {
  final IconData icon; final String title, subtitle; final Widget? action;
  const _EmptyState({required this.icon, required this.title,
    required this.subtitle, this.action});
  @override
  Widget build(BuildContext context) => Center(child: Padding(
    padding: const EdgeInsets.all(32),
    child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
      Icon(icon, size: 56, color: const Color(0xFF2196F3)),
      const SizedBox(height: 16),
      Text(title, style: const TextStyle(color: Colors.white, fontSize: 18,
          fontWeight: FontWeight.w600)),
      const SizedBox(height: 8),
      Text(subtitle, textAlign: TextAlign.center,
          style: const TextStyle(color: Color(0xFF6B7280), fontSize: 13, height: 1.5)),
      if (action != null) ...[const SizedBox(height: 24), action!],
    ]),
  ));
}

// ─────────────────────────────────────────────────────────────────────────────
// DEFINITION HELPERS
// ─────────────────────────────────────────────────────────────────────────────

Map<String, List<String>> _groupByPos(dynamic raw) {
  if (raw is! Map) return {};
  final result = <String, List<String>>{};
  for (final entry in (raw as Map).entries) {
    final key  = entry.key.toString();
    final defs = <String>[];
    final val  = entry.value;
    if (val is List) {
      for (final item in val) {
        final t = item?.toString().trim() ?? '';
        if (t.isNotEmpty) defs.add(t);
      }
    } else if (val is String && val.trim().isNotEmpty) {
      defs.add(val.trim());
    } else if (val is Map) {
      for (final sub in (val as Map).values) {
        if (sub is List) {
          for (final item in sub) {
            final t = item?.toString().trim() ?? '';
            if (t.isNotEmpty) defs.add(t);
          }
        } else if (sub is String && sub.trim().isNotEmpty) {
          defs.add(sub.trim());
        }
      }
    }
    if (defs.isNotEmpty) result[key] = defs;
  }
  return result;
}

List<String> _extractDefinitions(dynamic raw) {
  final result = <String>[];
  for (final defs in _groupByPos(raw).values) result.addAll(defs);
  return result.toSet().toList();
}

String _firstDefinition(dynamic raw) {
  final d = _extractDefinitions(raw);
  return d.isNotEmpty ? d.first : '';
}

String _normalizeAnswer(String s) =>
    s.trim().toLowerCase().replaceAll(RegExp(r'\s+'), ' ');

Color _posColor(String pos) => switch (pos.toLowerCase()) {
  'verb'   || 'động từ' || 'v'   => const Color(0xFF4CAF50),
  'noun'   || 'danh từ' || 'n'   => const Color(0xFF2196F3),
  'adj'    || 'tính từ'           => const Color(0xFFFF9800),
  'adv'    || 'trạng từ'          => const Color(0xFF9C27B0),
  'general'                       => const Color(0xFF00BCD4),
  _                               => const Color(0xFF6B7280),
};

String _posLabel(String pos) => switch (pos.toLowerCase()) {
  'verb'  || 'v'       => '🔵 Động từ',
  'noun'  || 'n'       => '🟢 Danh từ',
  'adj'                => '🟠 Tính từ',
  'adv'                => '🟣 Trạng từ',
  'general'            => '📚 Nghĩa',
  _                    => '  ${pos[0].toUpperCase()}${pos.substring(1)}',
};