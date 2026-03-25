import 'package:flutter/material.dart';
import '../../domain/entities/video.dart';

class VideoCard extends StatelessWidget {
  final Video video;

  const VideoCard({super.key, required this.video});

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.all(16),
      elevation: 4,
      shape:
      RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Thumbnail với language badge
          Stack(
            children: [
              ClipRRect(
                borderRadius:
                const BorderRadius.vertical(top: Radius.circular(12)),
                child: Image.network(
                  video.thumbnailUrl,
                  height: 200,
                  width: double.infinity,
                  fit: BoxFit.cover,
                  errorBuilder: (_, __, ___) => Container(
                    height: 200,
                    color: Colors.grey[300],
                    child: const Center(
                        child:
                        Icon(Icons.error, size: 50, color: Colors.red)),
                  ),
                ),
              ),
              Positioned(
                top: 12,
                right: 12,
                child: _LanguageBadge(video: video),
              ),
            ],
          ),

          Padding(
            padding: const EdgeInsets.all(16.0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  video.title,
                  style: const TextStyle(
                      fontSize: 18, fontWeight: FontWeight.bold),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                const SizedBox(height: 8),

                Row(
                  children: [
                    Icon(Icons.person, size: 16, color: Colors.grey[600]),
                    const SizedBox(width: 4),
                    Expanded(
                      child: Text(video.channelName,
                          style: TextStyle(color: Colors.grey[600]),
                          overflow: TextOverflow.ellipsis),
                    ),
                  ],
                ),
                const SizedBox(height: 4),

                Row(
                  children: [
                    Icon(Icons.access_time,
                        size: 16, color: Colors.grey[600]),
                    const SizedBox(width: 4),
                    Text(_formatDuration(video.duration),
                        style: TextStyle(color: Colors.grey[600])),
                    const SizedBox(width: 16),
                    Icon(Icons.remove_red_eye,
                        size: 16, color: Colors.grey[600]),
                    const SizedBox(width: 4),
                    Text(_formatViews(video.viewCount),
                        style: TextStyle(color: Colors.grey[600])),
                  ],
                ),

                if (video.availableTranslations.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  _AvailableTranslations(
                      translations: video.availableTranslations),
                ],

                const Divider(height: 30),

                _buildProcessingStatus(context),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// DB processing_status CHECK: pending | transcript_ready | ai_ready | failed
  Widget _buildProcessingStatus(BuildContext context) {
    switch (video.processingStatus) {
      case 'ai_ready':
        return _statusBox(
          color: Colors.green,
          icon: Icons.check_circle,
          text: 'Đã phân tích AI. Tap để học!',
        );

      case 'transcript_ready':
      // Video phát được ngay, AI chưa phân tích hết
      // (phân tích on-demand khi user bấm "Giải thích")
        return _statusBox(
          color: Colors.blue,
          icon: Icons.subtitles,
          text: 'Sẵn sàng phát. AI phân tích khi cần.',
        );

      case 'failed':
        return _statusBox(
          color: Colors.red,
          icon: Icons.error,
          text: 'Xử lý thất bại. Vui lòng thử lại.',
        );

      case 'pending':
      default:
        return _statusBox(
          color: Colors.orange,
          icon: Icons.hourglass_empty,
          text: 'Đang chờ xử lý...',
        );
    }
  }

  Widget _statusBox({
    required MaterialColor color,
    required IconData icon,
    required String text,
  }) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: color.shade50,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.shade200),
      ),
      child: Row(
        children: [
          Icon(icon, color: color.shade700, size: 20),
          const SizedBox(width: 8),
          Expanded(child: Text(text, style: const TextStyle(fontSize: 14))),
        ],
      ),
    );
  }

  String _formatDuration(int seconds) {
    final d = Duration(seconds: seconds);
    final m = d.inMinutes;
    final s = d.inSeconds % 60;
    return '$m:${s.toString().padLeft(2, '0')}';
  }

  String _formatViews(int views) {
    if (views >= 1000000) return '${(views / 1000000).toStringAsFixed(1)}M views';
    if (views >= 1000) return '${(views / 1000).toStringAsFixed(1)}K views';
    return '$views views';
  }
}

class _LanguageBadge extends StatelessWidget {
  final Video video;

  const _LanguageBadge({required this.video});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: Colors.black.withOpacity(0.7),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(video.getFlagEmoji(),
              style: const TextStyle(fontSize: 16)),
          const SizedBox(width: 4),
          Text(
            video.originalLanguage.toUpperCase(),
            style: const TextStyle(
                color: Colors.white,
                fontSize: 11,
                fontWeight: FontWeight.bold),
          ),
        ],
      ),
    );
  }
}

class _AvailableTranslations extends StatelessWidget {
  final List<String> translations;

  const _AvailableTranslations({required this.translations});

  String _name(String code) {
    const names = {
      'vi': 'Tiếng Việt', 'zh': '中文', 'en': 'English',
      'ja': '日本語', 'ko': '한국어', 'th': 'ภาษาไทย',
      'ar': 'العربية', 'hi': 'हिन्दी',
    };
    return names[code] ?? code.toUpperCase();
  }

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 6,
      runSpacing: 6,
      children: [
        Icon(Icons.translate, size: 14, color: Colors.blue.shade700),
        ...translations.map((lang) => Container(
          padding:
          const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
          decoration: BoxDecoration(
            color: Colors.blue.shade50,
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: Colors.blue.shade200),
          ),
          child: Text(
            _name(lang),
            style: TextStyle(
                fontSize: 11,
                color: Colors.blue.shade700,
                fontWeight: FontWeight.w500),
          ),
        )),
      ],
    );
  }
}