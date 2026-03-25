import 'package:flutter/material.dart';

/// Set dấu câu CJK/fullwidth — KHÔNG consume pinyin token
const _kCjkPunct = {
  '，', '。', '！', '？', '；', '：', '、',
  '【', '】', '「', '」', '『', '』', '（', '）',
  '《', '》', '〈', '〉', '〔', '〕', '〖', '〗',
  '…', '—', '～', '·',
  '\u201C', '\u201D', '\u2018', '\u2019', // " " ' '
};

bool _isCjkPunct(String ch) {
  if (_kCjkPunct.contains(ch)) return true;
  final cp = ch.runes.first;
  // Fullwidth punctuation range: FF01–FF0F, FF1A–FF20
  if (cp >= 0xFF01 && cp <= 0xFF0F) return true;
  if (cp >= 0xFF1A && cp <= 0xFF20) return true;
  // CJK punctuation range: 3000–303F
  if (cp >= 0x3000 && cp <= 0x303F) return true;
  return false;
}

/// Ký tự CJK thực sự → consume 1 pinyin token
bool _isCjkChar(String ch) {
  if (_isCjkPunct(ch)) return false;
  final cp = ch.runes.first;
  return (cp >= 0x4E00 && cp <= 0x9FFF) ||
      (cp >= 0x3400 && cp <= 0x4DBF) ||
      (cp >= 0x3040 && cp <= 0x30FF) ||
      (cp >= 0xAC00 && cp <= 0xD7AF) ||
      (cp >= 0xF900 && cp <= 0xFAFF);
}

class RubyTextWidget extends StatelessWidget {
  final String text;
  final String romanization;
  final double charFontSize;
  final double rubyFontSize;
  final Color charColor;
  final Color rubyColor;
  final double runSpacing;
  /// Callback khi user tap 1 ký tự/từ CJK — dùng để mở dictionary popup
  final void Function(String word)? onWordTap;

  const RubyTextWidget({
    Key? key,
    required this.text,
    required this.romanization,
    this.charFontSize = 18,
    this.rubyFontSize = 11,
    this.charColor = Colors.black87,
    this.rubyColor = const Color(0xFF1565C0),
    this.runSpacing = 6,
    this.onWordTap,
  }) : super(key: key);

  /// Kiểm tra token có phải pinyin thực không (loại bỏ dấu câu lọt vào DB cũ)
  static bool _isPinyinToken(String token) {
    // Pinyin luôn chứa ký tự latin (a-z hoặc có dấu thanh)
    return RegExp(r'[a-zA-Zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]').hasMatch(token);
  }

  List<_RubyPair> _buildPairs() {
    final chars = text.characters.toList();
    // Lọc bỏ token dấu câu lọt vào DB (do pypinyin giữ nguyên dấu câu)
    final rawTokens = romanization.trim().isEmpty
        ? <String>[]
        : romanization.trim().split(RegExp(r'\s+'));
    final tokens = rawTokens.where(_isPinyinToken).toList();

    final pairs = <_RubyPair>[];
    int tokenIdx = 0;

    for (final ch in chars) {
      if (_isCjkChar(ch)) {
        final ruby = tokenIdx < tokens.length ? tokens[tokenIdx] : '';
        tokenIdx++;
        pairs.add(_RubyPair(char: ch, ruby: ruby, useColumn: true));
      } else if (_isCjkPunct(ch)) {
        // Dấu câu CJK → không lấy token, ruby rỗng để giữ chiều cao
        pairs.add(_RubyPair(char: ch, ruby: '', useColumn: true));
      } else {
        // ASCII, Latin, số, space
        pairs.add(_RubyPair(char: ch, ruby: null, useColumn: false));
      }
    }
    return pairs;
  }

  @override
  Widget build(BuildContext context) {
    final pairs = _buildPairs();
    return Wrap(
      spacing: 0,
      runSpacing: runSpacing,
      crossAxisAlignment: WrapCrossAlignment.end,
      children: pairs.map(_buildPairWidget).toList(),
    );
  }

  Widget _buildPairWidget(_RubyPair pair) {
    if (!pair.useColumn) {
      return Text(
        pair.char,
        style: TextStyle(
          fontSize: charFontSize,
          color: charColor,
          fontWeight: FontWeight.bold,
          height: 1.1,
        ),
      );
    }

    final column = IntrinsicWidth(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          // Ruby row — SizedBox cố định chiều cao dù rỗng
          SizedBox(
            height: rubyFontSize * 1.5,
            child: pair.ruby!.isNotEmpty
                ? Text(
              pair.ruby!,
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: rubyFontSize,
                color: rubyColor,
                fontStyle: FontStyle.italic,
                fontWeight: FontWeight.w500,
                height: 1.2,
              ),
            )
                : const SizedBox.shrink(),
          ),
          Text(
            pair.char,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: charFontSize,
              color: charColor,
              fontWeight: FontWeight.bold,
              height: 1.1,
            ),
          ),
        ],
      ),
    );

    // Bọc GestureDetector nếu có onWordTap
    if (onWordTap != null) {
      return GestureDetector(
        onTap: () => onWordTap!(pair.char),
        child: column,
      );
    }
    return column;
  }
}

class _RubyPair {
  final String char;
  final String? ruby;
  final bool useColumn;
  const _RubyPair({
    required this.char,
    required this.ruby,
    required this.useColumn,
  });
}

/// Wrapper dùng trong SubtitleCard
class SubtitleRubyText extends StatelessWidget {
  final String text;
  final String? romanization;
  final bool isActive;
  final double charFontSize;
  final void Function(String word)? onWordTap;

  const SubtitleRubyText({
    Key? key,
    required this.text,
    required this.romanization,
    this.isActive = false,
    this.charFontSize = 18,
    this.onWordTap,
  }) : super(key: key);

  @override
  Widget build(BuildContext context) {
    final charColor =
    isActive ? Theme.of(context).colorScheme.primary : Colors.black87;
    final rubyColor = isActive
        ? Theme.of(context).colorScheme.primary.withOpacity(0.7)
        : Colors.blue.shade700;

    if (romanization == null || romanization!.isEmpty) {
      return SelectableText(
        text,
        style: TextStyle(
          fontSize: charFontSize,
          fontWeight: FontWeight.bold,
          color: charColor,
          height: 1.4,
        ),
      );
    }

    return RubyTextWidget(
      text: text,
      romanization: romanization!,
      charFontSize: charFontSize,
      charColor: charColor,
      rubyColor: rubyColor,
      onWordTap: onWordTap,
    );
  }
}