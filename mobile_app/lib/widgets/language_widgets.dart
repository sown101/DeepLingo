import 'package:flutter/material.dart';

/// Language selector dropdown for choosing translation language
class LanguageSelector extends StatelessWidget {
  final String selectedLanguage;
  final List<String> availableLanguages;
  final Function(String) onLanguageSelected;

  const LanguageSelector({
    Key? key,
    required this.selectedLanguage,
    required this.availableLanguages,
    required this.onLanguageSelected,
  }) : super(key: key);

  @override
  Widget build(BuildContext context) {
    return PopupMenuButton<String>(
      icon: Icon(
        Icons.translate,
        color: Theme.of(context).iconTheme.color,
      ),
      tooltip: 'Chọn ngôn ngữ dịch',
      onSelected: onLanguageSelected,
      itemBuilder: (context) {
        return availableLanguages.map((lang) {
          return PopupMenuItem<String>(
            value: lang,
            child: Row(
              children: [
                Text(_getLanguageFlag(lang)),
                SizedBox(width: 8),
                Text(_getLanguageName(lang)),
                if (lang == selectedLanguage)
                  Padding(
                    padding: EdgeInsets.only(left: 8),
                    child: Icon(Icons.check, size: 16),
                  ),
              ],
            ),
          );
        }).toList();
      },
    );
  }

  String _getLanguageFlag(String langCode) {
    const flags = {
      'vi': '🇻🇳',
      'en': '🇺🇸',
      'zh': '🇨🇳',
      'ja': '🇯🇵',
      'ko': '🇰🇷',
      'es': '🇪🇸',
      'fr': '🇫🇷',
      'de': '🇩🇪',
      'ru': '🇷🇺',
      'pt': '🇵🇹',
      'it': '🇮🇹',
      'ar': '🇸🇦',
      'th': '🇹🇭',
      'hi': '🇮🇳',
    };
    return flags[langCode] ?? '🌐';
  }

  String _getLanguageName(String langCode) {
    const names = {
      'vi': 'Tiếng Việt',
      'en': 'English',
      'zh': '中文',
      'ja': '日本語',
      'ko': '한국어',
      'es': 'Español',
      'fr': 'Français',
      'de': 'Deutsch',
      'ru': 'Русский',
      'pt': 'Português',
      'it': 'Italiano',
      'ar': 'العربية',
      'th': 'ไทย',
      'hi': 'हिन्दी',
    };
    return names[langCode] ?? langCode.toUpperCase();
  }
}

/// Toggle button for showing/hiding romanization (Pinyin/Romaji)
class RomanizationToggle extends StatelessWidget {
  final bool showRomanization;
  final VoidCallback onToggle;
  final String? romanizationSystem; // pinyin | romaji | hangul-roman

  const RomanizationToggle({
    Key? key,
    required this.showRomanization,
    required this.onToggle,
    this.romanizationSystem,
  }) : super(key: key);

  @override
  Widget build(BuildContext context) {
    return IconButton(
      icon: Icon(
        showRomanization ? Icons.text_fields : Icons.abc,
        color: showRomanization
            ? Theme.of(context).primaryColor
            : Colors.grey,
      ),
      tooltip: _getTooltip(),
      onPressed: onToggle,
    );
  }

  String _getTooltip() {
    if (showRomanization) {
      switch (romanizationSystem) {
        case 'pinyin':
          return 'Ẩn Pinyin';
        case 'romaji':
          return 'Ẩn Romaji';
        case 'hangul-roman':
          return 'Ẩn chữ La-tinh';
        default:
          return 'Ẩn phiên âm';
      }
    } else {
      switch (romanizationSystem) {
        case 'pinyin':
          return 'Hiện Pinyin';
        case 'romaji':
          return 'Hiện Romaji';
        case 'hangul-roman':
          return 'Hiện chữ La-tinh';
        default:
          return 'Hiện phiên âm';
      }
    }
  }
}

/// Language chip to display video's original language
class LanguageChip extends StatelessWidget {
  final String languageCode;
  final String? languageName;
  final String? flagEmoji;

  const LanguageChip({
    Key? key,
    required this.languageCode,
    this.languageName,
    this.flagEmoji,
  }) : super(key: key);

  @override
  Widget build(BuildContext context) {
    final flag = flagEmoji ?? _getLanguageFlag(languageCode);
    final name = languageName ?? _getLanguageName(languageCode);

    return Chip(
      avatar: Text(flag, style: TextStyle(fontSize: 16)),
      label: Text(name),
      backgroundColor: Theme.of(context).primaryColor.withOpacity(0.1),
      padding: EdgeInsets.symmetric(horizontal: 4, vertical: 2),
    );
  }

  String _getLanguageFlag(String langCode) {
    const flags = {
      'vi': '🇻🇳',
      'en': '🇺🇸',
      'zh': '🇨🇳',
      'ja': '🇯🇵',
      'ko': '🇰🇷',
      'es': '🇪🇸',
      'fr': '🇫🇷',
    };
    return flags[langCode] ?? '🌐';
  }

  String _getLanguageName(String langCode) {
    const names = {
      'vi': 'Tiếng Việt',
      'en': 'English',
      'zh': '中文',
      'ja': '日本語',
      'ko': '한국어',
      'es': 'Español',
      'fr': 'Français',
    };
    return names[langCode] ?? langCode.toUpperCase();
  }
}