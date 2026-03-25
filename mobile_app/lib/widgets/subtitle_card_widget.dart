import 'package:flutter/material.dart';
import '../features/video_player/domain/entities/subtitle.dart';

/// Subtitle card với multi-language support và romanization.
///
/// [sourceLanguage]: Ngôn ngữ gốc của video — cần để auto-detect
/// romanization system (zh→pinyin, ja→romaji, ko→hangul-roman).
class SubtitleCard extends StatelessWidget {
  final Subtitle subtitle;
  final String selectedLanguage;
  final bool showRomanization;
  final String romanizationPosition; // above | below
  final String? sourceLanguage;      // en | zh | ja | ko | ...
  final VoidCallback? onTap;
  final bool isActive;

  const SubtitleCard({
    super.key,
    required this.subtitle,
    this.selectedLanguage = 'vi',
    this.showRomanization = true,
    this.romanizationPosition = 'above',
    this.sourceLanguage,
    this.onTap,
    this.isActive = false,
  });

  @override
  Widget build(BuildContext context) {
    final translation = subtitle.getTranslation(selectedLanguage);
    // Truyền sourceLanguage để getRomanization auto-detect system đúng
    final romanization =
    subtitle.getRomanization(sourceLanguage: sourceLanguage);

    return Card(
      elevation: isActive ? 4 : 1,
      color: isActive
          ? Theme.of(context).primaryColor.withOpacity(0.1)
          : null,
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(8),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _buildTimeStamp(),
              const SizedBox(height: 8),

              if (showRomanization &&
                  romanization != null &&
                  romanizationPosition == 'above')
                _buildRomanization(romanization),

              _buildOriginalText(context),

              if (showRomanization &&
                  romanization != null &&
                  romanizationPosition == 'below')
                _buildRomanization(romanization),

              if (translation != null && translation.isNotEmpty)
                _buildTranslation(translation),

              if (subtitle.hasSlang ||
                  subtitle.hasIdiom ||
                  subtitle.hasGrammarError)
                _buildFlags(),

              if (subtitle.difficultyLevel != null)
                _buildDifficultyBadge(),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildTimeStamp() {
    final min =
    (subtitle.startTime ~/ 60).toString().padLeft(2, '0');
    final sec =
    (subtitle.startTime % 60).floor().toString().padLeft(2, '0');
    return Row(
      children: [
        Icon(Icons.access_time, size: 14, color: Colors.grey[600]),
        const SizedBox(width: 4),
        Text(
          '$min:$sec',
          style: TextStyle(
              fontSize: 12,
              color: Colors.grey[600],
              fontWeight: FontWeight.w500),
        ),
        const SizedBox(width: 8),
        Text(
          '#${subtitle.sequenceNumber}',
          style: TextStyle(fontSize: 12, color: Colors.grey[500]),
        ),
      ],
    );
  }

  Widget _buildOriginalText(BuildContext context) {
    return SelectableText(
      subtitle.text,
      style: TextStyle(
        fontSize: 18,
        fontWeight: FontWeight.bold,
        height: 1.4,
        color:
        isActive ? Theme.of(context).primaryColor : Colors.black87,
      ),
    );
  }

  Widget _buildRomanization(String romanization) {
    return Padding(
      padding: EdgeInsets.only(
        top: romanizationPosition == 'above' ? 0 : 6,
        bottom: romanizationPosition == 'above' ? 6 : 0,
      ),
      child: SelectableText(
        romanization,
        style: TextStyle(
          fontSize: 14,
          color: Colors.blue[700],
          fontStyle: FontStyle.italic,
          fontWeight: FontWeight.w500,
        ),
      ),
    );
  }

  Widget _buildTranslation(String translation) {
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: SelectableText(
        translation,
        style: TextStyle(
            fontSize: 15, color: Colors.grey[700], height: 1.3),
      ),
    );
  }

  Widget _buildFlags() {
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Wrap(
        spacing: 6,
        runSpacing: 4,
        children: [
          if (subtitle.hasSlang)
            _chip('Slang', Colors.purple[100]!, Colors.purple[700]!),
          if (subtitle.hasIdiom)
            _chip('Idiom', Colors.orange[100]!, Colors.orange[700]!),
          if (subtitle.hasGrammarError)
            _chip('Grammar', Colors.red[100]!, Colors.red[700]!),
        ],
      ),
    );
  }

  Widget _chip(String label, Color bg, Color fg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration:
      BoxDecoration(color: bg, borderRadius: BorderRadius.circular(12)),
      child: Text(label,
          style: TextStyle(
              fontSize: 11, color: fg, fontWeight: FontWeight.w600)),
    );
  }

  Widget _buildDifficultyBadge() {
    final level = subtitle.difficultyLevel!;
    final color = _difficultyColor(level);
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Container(
        padding:
        const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        decoration: BoxDecoration(
          color: color.withOpacity(0.1),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Text(
          level.toUpperCase(),
          style: TextStyle(
              fontSize: 11,
              color: color,
              fontWeight: FontWeight.bold,
              letterSpacing: 0.5),
        ),
      ),
    );
  }

  /// Support CEFR / HSK / JLPT / TOPIK
  Color _difficultyColor(String level) {
    final l = level.toUpperCase();
    // Beginner
    if ({'A1', 'A2', 'HSK1', 'HSK2', 'N5', 'N4', 'TOPIK1', 'TOPIK2'}
        .contains(l)) return Colors.green;
    // Intermediate
    if ({'B1', 'B2', 'HSK3', 'HSK4', 'N3', 'N2', 'TOPIK3', 'TOPIK4'}
        .contains(l)) return Colors.blue;
    // Advanced
    if ({'C1', 'C2', 'HSK5', 'HSK6', 'N1', 'TOPIK5', 'TOPIK6'}
        .contains(l)) return Colors.purple;
    return Colors.grey;
  }
}

// ─────────────────────────────────────────────────────────────────────────────

class SubtitleCompactCard extends StatelessWidget {
  final Subtitle subtitle;
  final String selectedLanguage;
  final bool showRomanization;
  final VoidCallback? onTap;

  const SubtitleCompactCard({
    super.key,
    required this.subtitle,
    this.selectedLanguage = 'vi',
    this.showRomanization = false,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final translation = subtitle.getTranslation(selectedLanguage);

    return ListTile(
      leading: CircleAvatar(
        backgroundColor:
        Theme.of(context).primaryColor.withOpacity(0.1),
        child: Text(
          '#${subtitle.sequenceNumber}',
          style: TextStyle(
              fontSize: 12,
              color: Theme.of(context).primaryColor,
              fontWeight: FontWeight.bold),
        ),
      ),
      title: Text(
        subtitle.text,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(fontWeight: FontWeight.w500),
      ),
      subtitle: translation != null
          ? Text(
        translation,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(color: Colors.grey[600]),
      )
          : null,
      trailing: (subtitle.hasSlang ||
          subtitle.hasIdiom ||
          subtitle.hasGrammarError)
          ? Container(
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(
            color: Colors.orange[100], shape: BoxShape.circle),
        child: Icon(Icons.lightbulb,
            size: 16, color: Colors.orange[700]),
      )
          : const SizedBox.shrink(),
      onTap: onTap,
    );
  }
}