// lib/widgets/dictionary_ai_chat.dart
// Widget AI chat tích hợp vào DictionaryPopup và DictionaryStandalonePage

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import '../../../../core/constants/api_constants.dart';

// ─────────────────────────────────────────────────────────────────────────────
// QUICK QUESTION CHIPS — gợi ý câu hỏi nhanh
// ─────────────────────────────────────────────────────────────────────────────

class DictionaryAISection extends StatefulWidget {
  final String word;
  final String language;

  const DictionaryAISection({
    super.key,
    required this.word,
    required this.language,
  });

  @override
  State<DictionaryAISection> createState() => _DictionaryAISectionState();
}

class _DictionaryAISectionState extends State<DictionaryAISection> {
  final _ctrl        = TextEditingController();
  final _scrollCtrl  = ScrollController();
  final List<_Message> _messages = [];
  bool _loading      = false;
  bool _enrichLoaded = false;
  Map<String, dynamic>? _enrichData;

  static const _quickQuestions = [
    'Từ đồng nghĩa?',
    'Từ trái nghĩa?',
    'Từ họ hàng?',
    'Cách dùng trong câu?',
    'Sắc thái khác nhau?',
    'Cụm từ phổ biến?',
  ];

  @override
  void initState() {
    super.initState();
    _loadEnrich();
  }

  @override
  void dispose() {
    _ctrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadEnrich() async {
    try {
      final uri = Uri.parse('${ApiConstants.baseUrl}/dictionary/ai-enrich')
          .replace(queryParameters: {
        'word': widget.word,
        'language': widget.language,
      });
      final res = await http.get(uri);
      if (res.statusCode == 200 && mounted) {
        setState(() {
          _enrichData = jsonDecode(res.body) as Map<String, dynamic>;
          _enrichLoaded = true;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _enrichLoaded = true);
    }
  }

  Future<void> _ask(String question) async {
    if (question.trim().isEmpty || _loading) return;
    _ctrl.clear();

    setState(() {
      _messages.add(_Message(role: 'user', text: question));
      _loading = true;
    });
    _scrollToBottom();

    try {
      final history = _messages
          .take(_messages.length - 1)
          .map((m) => {'role': m.role, 'text': m.text})
          .toList();

      final res = await http.post(
        Uri.parse('${ApiConstants.baseUrl}/dictionary/ai-chat'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'word': widget.word,
          'language': widget.language,
          'question': question,
          'conversation': history,
        }),
      );
      if (!mounted) return;
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body) as Map<String, dynamic>;
        setState(() {
          _messages.add(_Message(role: 'ai', text: data['answer'] as String));
          _loading = false;
        });
      } else {
        setState(() {
          _messages.add(_Message(role: 'ai', text: '❌ Không thể kết nối AI'));
          _loading = false;
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _messages.add(_Message(role: 'ai', text: '❌ Lỗi kết nối'));
        _loading = false;
      });
    }
    _scrollToBottom();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollCtrl.hasClients) {
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // ── Enrich data (synonyms, antonyms, related) ──────────────────
        if (!_enrichLoaded)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Row(
              children: [
                SizedBox(width: 16, height: 16,
                    child: CircularProgressIndicator(
                        strokeWidth: 1.5, color: Color(0xFF2196F3))),
                SizedBox(width: 8),
                Text('AI đang phân tích...',
                    style: TextStyle(color: Color(0xFF6B7280), fontSize: 12)),
              ],
            ),
          )
        else if (_enrichData != null) ...[
          _EnrichCard(data: _enrichData!, onWordTap: (w) => _ask('Giải thích từ "$w"')),
          const SizedBox(height: 12),
        ],

        // ── Chat messages ──────────────────────────────────────────────
        if (_messages.isNotEmpty) ...[
          SizedBox(
            height: 200,
            child: ListView.builder(
              controller: _scrollCtrl,
              padding: const EdgeInsets.symmetric(vertical: 4),
              itemCount: _messages.length + (_loading ? 1 : 0),
              itemBuilder: (_, i) {
                if (_loading && i == _messages.length) {
                  return const _TypingIndicator();
                }
                return _ChatBubble(message: _messages[i]);
              },
            ),
          ),
          const SizedBox(height: 8),
        ],

        // ── Quick question chips ───────────────────────────────────────
        if (_messages.isEmpty) ...[
          Text('Hỏi AI về từ này:',
              style: TextStyle(color: Colors.grey.shade500, fontSize: 12)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6, runSpacing: 6,
            children: _quickQuestions.map((q) => GestureDetector(
              onTap: () => _ask(q),
              child: Container(
                padding: const EdgeInsets.symmetric(
                    horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: const Color(0xFF2196F3).withOpacity(0.1),
                  borderRadius: BorderRadius.circular(20),
                  border: Border.all(
                      color: const Color(0xFF2196F3).withOpacity(0.3)),
                ),
                child: Text(q,
                    style: const TextStyle(
                        color: Color(0xFF64B5F6), fontSize: 12)),
              ),
            )).toList(),
          ),
          const SizedBox(height: 12),
        ],

        // ── Input ──────────────────────────────────────────────────────
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _ctrl,
                style: const TextStyle(color: Colors.white, fontSize: 13),
                decoration: InputDecoration(
                  hintText: 'Hỏi thêm về "${widget.word}"...',
                  hintStyle: const TextStyle(
                      color: Color(0xFF6B7280), fontSize: 12),
                  filled: true,
                  fillColor: const Color(0xFF252836),
                  contentPadding: const EdgeInsets.symmetric(
                      horizontal: 12, vertical: 10),
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                    borderSide: BorderSide.none,
                  ),
                ),
                onSubmitted: _ask,
              ),
            ),
            const SizedBox(width: 8),
            GestureDetector(
              onTap: () => _ask(_ctrl.text),
              child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: _loading
                      ? const Color(0xFF252836)
                      : const Color(0xFF2196F3),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: _loading
                    ? const SizedBox(
                    width: 16, height: 16,
                    child: CircularProgressIndicator(
                        strokeWidth: 2, color: Colors.white))
                    : const Icon(Icons.send_rounded,
                    color: Colors.white, size: 16),
              ),
            ),
          ],
        ),
      ],
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// ENRICH CARD — synonyms, antonyms, related, usage_tips
// ─────────────────────────────────────────────────────────────────────────────

class _EnrichCard extends StatelessWidget {
  final Map<String, dynamic> data;
  final void Function(String) onWordTap;

  const _EnrichCard({required this.data, required this.onWordTap});

  @override
  Widget build(BuildContext context) {
    final synonyms     = List<String>.from(data['synonyms'] ?? []);
    final antonyms     = List<String>.from(data['antonyms'] ?? []);
    final related      = List<String>.from(data['related'] ?? []);
    final usageTips    = data['usage_tips'] as String?;
    final phrases      = List<String>.from(data['common_phrases'] ?? []);
    final level        = data['level'] as String?;

    if (synonyms.isEmpty && antonyms.isEmpty && related.isEmpty) {
      return const SizedBox.shrink();
    }

    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
            color: const Color(0xFF2196F3).withOpacity(0.2)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.auto_awesome_rounded,
                  size: 13, color: Color(0xFF2196F3)),
              const SizedBox(width: 6),
              const Text('AI phân tích',
                  style: TextStyle(
                      color: Color(0xFF2196F3),
                      fontSize: 11,
                      fontWeight: FontWeight.w600)),
              const Spacer(),
              if (level != null)
                Container(
                  padding: const EdgeInsets.symmetric(
                      horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: const Color(0xFF9C27B0).withOpacity(0.15),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(level,
                      style: const TextStyle(
                          color: Color(0xFFCE93D8),
                          fontSize: 10,
                          fontWeight: FontWeight.bold)),
                ),
            ],
          ),
          const SizedBox(height: 10),
          if (synonyms.isNotEmpty)
            _WordRow('Đồng nghĩa', synonyms,
                const Color(0xFF4CAF50), onWordTap),
          if (antonyms.isNotEmpty)
            _WordRow('Trái nghĩa', antonyms,
                const Color(0xFFFF5722), onWordTap),
          if (related.isNotEmpty)
            _WordRow('Họ hàng', related,
                const Color(0xFFFFC107), onWordTap),
          if (usageTips != null && usageTips.isNotEmpty) ...[
            const SizedBox(height: 6),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: const Color(0xFF252836),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('💡 ', style: TextStyle(fontSize: 12)),
                  Expanded(
                    child: Text(usageTips,
                        style: TextStyle(
                            color: Colors.grey.shade300,
                            fontSize: 12,
                            height: 1.5)),
                  ),
                ],
              ),
            ),
          ],
          if (phrases.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text('Cụm từ phổ biến:',
                style: TextStyle(
                    color: Colors.grey.shade500, fontSize: 11)),
            const SizedBox(height: 4),
            ...phrases.map((p) => Padding(
              padding: const EdgeInsets.only(bottom: 3),
              child: Row(
                children: [
                  const Text('• ',
                      style: TextStyle(
                          color: Color(0xFF2196F3), fontSize: 12)),
                  Expanded(
                    child: Text(p,
                        style: const TextStyle(
                            color: Colors.white70, fontSize: 12)),
                  ),
                ],
              ),
            )),
          ],
        ],
      ),
    );
  }
}

class _WordRow extends StatelessWidget {
  final String label;
  final List<String> words;
  final Color color;
  final void Function(String) onTap;

  const _WordRow(this.label, this.words, this.color, this.onTap);

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 70,
          child: Text(label,
              style: TextStyle(
                  color: Colors.grey.shade600,
                  fontSize: 11,
                  fontWeight: FontWeight.w500)),
        ),
        Expanded(
          child: Wrap(
            spacing: 6, runSpacing: 4,
            children: words.take(6).map((w) => GestureDetector(
              onTap: () => onTap(w),
              child: Container(
                padding: const EdgeInsets.symmetric(
                    horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: color.withOpacity(0.1),
                  borderRadius: BorderRadius.circular(6),
                  border:
                  Border.all(color: color.withOpacity(0.3)),
                ),
                child: Text(w,
                    style: TextStyle(
                        color: color, fontSize: 12)),
              ),
            )).toList(),
          ),
        ),
      ],
    ),
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// CHAT BUBBLES
// ─────────────────────────────────────────────────────────────────────────────

class _Message {
  final String role; // 'user' | 'ai'
  final String text;
  const _Message({required this.role, required this.text});
}

class _ChatBubble extends StatelessWidget {
  final _Message message;
  const _ChatBubble({required this.message});

  @override
  Widget build(BuildContext context) {
    final isUser = message.role == 'user';
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 3),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        constraints: BoxConstraints(
            maxWidth: MediaQuery.of(context).size.width * 0.75),
        decoration: BoxDecoration(
          color: isUser
              ? const Color(0xFF2196F3).withOpacity(0.2)
              : const Color(0xFF252836),
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(12),
            topRight: const Radius.circular(12),
            bottomLeft: Radius.circular(isUser ? 12 : 4),
            bottomRight: Radius.circular(isUser ? 4 : 12),
          ),
        ),
        child: Text(
          message.text,
          style: TextStyle(
            color: isUser
                ? const Color(0xFF90CAF9)
                : Colors.white70,
            fontSize: 13,
            height: 1.5,
          ),
        ),
      ),
    );
  }
}

class _TypingIndicator extends StatelessWidget {
  const _TypingIndicator();

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.centerLeft,
    child: Container(
      margin: const EdgeInsets.symmetric(vertical: 3),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xFF252836),
        borderRadius: const BorderRadius.only(
          topLeft: Radius.circular(12),
          topRight: Radius.circular(12),
          bottomRight: Radius.circular(12),
          bottomLeft: Radius.circular(4),
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _Dot(delay: 0),
          const SizedBox(width: 4),
          _Dot(delay: 200),
          const SizedBox(width: 4),
          _Dot(delay: 400),
        ],
      ),
    ),
  );
}

class _Dot extends StatefulWidget {
  final int delay;
  const _Dot({required this.delay});

  @override
  State<_Dot> createState() => _DotState();
}

class _DotState extends State<_Dot>
    with SingleTickerProviderStateMixin {
  late AnimationController _ctrl;
  late Animation<double> _anim;

  @override
  void initState() {
    super.initState();
    _ctrl = AnimationController(
        vsync: this, duration: const Duration(milliseconds: 600));
    _anim = Tween<double>(begin: 0.3, end: 1).animate(
        CurvedAnimation(parent: _ctrl, curve: Curves.easeInOut));
    Future.delayed(Duration(milliseconds: widget.delay), () {
      if (mounted) _ctrl.repeat(reverse: true);
    });
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FadeTransition(
    opacity: _anim,
    child: Container(
      width: 6, height: 6,
      decoration: const BoxDecoration(
        color: Color(0xFF6B7280),
        shape: BoxShape.circle,
      ),
    ),
  );
}