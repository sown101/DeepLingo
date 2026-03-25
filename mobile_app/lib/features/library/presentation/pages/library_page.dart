// lib/features/library/presentation/pages/library_page.dart

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../../../../core/constants/api_constants.dart';
import '../../../../features/auth/presentation/pages/auth_page.dart';

class LibraryPage extends StatefulWidget {
  const LibraryPage({super.key});

  @override
  State<LibraryPage> createState() => _LibraryPageState();
}

class _LibraryPageState extends State<LibraryPage> {
  String get _userId => AuthService.userId;
  List<Map<String, dynamic>> _videos = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      // FIX: trailing slash để tránh 307 redirect + đúng format response
      final uri = Uri.parse('${ApiConstants.baseUrl}/library/')
          .replace(queryParameters: {'limit': '50'});
      final res = await http.get(
        uri,
        headers: {'user-id': _userId}, // hoặc Bearer token tuỳ backend
      );
      if (res.statusCode == 200 && mounted) {
        final body = jsonDecode(res.body);
        // Backend trả LibraryResponse { items: [...], total, favorites_count, completed_count }
        final items = body is Map
            ? List<Map<String, dynamic>>.from(body['items'] ?? [])
            : List<Map<String, dynamic>>.from(body ?? []);
        setState(() {
          _videos = items;
          _loading = false;
        });
      } else {
        if (mounted) {
          setState(() {
            _error = 'Lỗi ${res.statusCode}';
            _loading = false;
          });
        }
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = 'Lỗi kết nối';
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(
        title: const Text('Thư viện'),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _load,
          ),
        ],
      ),
      body: _loading
          ? const Center(
          child: CircularProgressIndicator(color: Color(0xFF2196F3)))
          : _error != null
          ? _buildError()
          : _videos.isEmpty
          ? _buildEmpty()
          : RefreshIndicator(
        onRefresh: _load,
        color: const Color(0xFF2196F3),
        backgroundColor: const Color(0xFF1A1D26),
        child: ListView.separated(
          padding: const EdgeInsets.all(16),
          itemCount: _videos.length,
          separatorBuilder: (_, __) =>
          const SizedBox(height: 10),
          itemBuilder: (_, i) => _LibraryVideoCard(
            data: _videos[i],
            onTap: () => Navigator.pushNamed(
              context,
              '/video-player',
              arguments: _videos[i]['video_id'] as String?,
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildEmpty() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.video_library_outlined,
              size: 56, color: Color(0xFF2196F3)),
          const SizedBox(height: 16),
          const Text('Thư viện trống',
              style: TextStyle(
                  color: Colors.white,
                  fontSize: 18,
                  fontWeight: FontWeight.w600)),
          const SizedBox(height: 8),
          Text('Video bạn đã xem sẽ xuất hiện ở đây',
              textAlign: TextAlign.center,
              style: TextStyle(color: Colors.grey.shade500, fontSize: 13)),
        ],
      ),
    );
  }

  Widget _buildError() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.error_outline_rounded,
              size: 48, color: Color(0xFFFF5722)),
          const SizedBox(height: 12),
          Text(_error ?? 'Đã có lỗi xảy ra',
              style: const TextStyle(color: Colors.white70)),
          const SizedBox(height: 16),
          ElevatedButton.icon(
            onPressed: _load,
            icon: const Icon(Icons.refresh, size: 16),
            label: const Text('Thử lại'),
            style: ElevatedButton.styleFrom(
              backgroundColor: const Color(0xFF2196F3),
              foregroundColor: Colors.white,
            ),
          ),
        ],
      ),
    );
  }
}

class _LibraryVideoCard extends StatelessWidget {
  final Map<String, dynamic> data;
  final VoidCallback onTap;

  const _LibraryVideoCard({required this.data, required this.onTap});

  String _formatProgress(dynamic pct) {
    final p = (pct as num?)?.toInt() ?? 0;
    return '$p%';
  }

  String _formatTime(dynamic seconds) {
    final s = (seconds as num?)?.toInt() ?? 0;
    final m = s ~/ 60;
    final ss = (s % 60).toString().padLeft(2, '0');
    return '$m:$ss';
  }

  @override
  Widget build(BuildContext context) {
    final pct = (data['completion_percentage'] as num?)?.toInt() ?? 0;
    // Backend dùng video_title và video_thumbnail (từ LibraryItem schema)
    final title = data['video_title'] ?? data['title'] ?? '';
    final thumbnail =
        data['video_thumbnail'] ?? data['thumbnail_url'];
    final duration = data['video_duration'] ?? data['duration'];

    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: const Color(0xFF1A1D26),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.white.withOpacity(0.05)),
        ),
        child: Row(
          children: [
            // Thumbnail
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: SizedBox(
                width: 90,
                height: 60,
                child: thumbnail != null
                    ? Image.network(thumbnail,
                    fit: BoxFit.cover,
                    errorBuilder: (_, __, ___) =>
                        Container(color: const Color(0xFF252836)))
                    : Container(
                    color: const Color(0xFF252836),
                    child: const Icon(Icons.play_circle_outline,
                        color: Colors.white30)),
              ),
            ),
            const SizedBox(width: 12),
            // Info
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                          color: Colors.white,
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                          height: 1.3)),
                  const SizedBox(height: 6),
                  // Progress bar
                  ClipRRect(
                    borderRadius: BorderRadius.circular(2),
                    child: LinearProgressIndicator(
                      value: pct / 100,
                      backgroundColor: const Color(0xFF252836),
                      valueColor: AlwaysStoppedAnimation(
                          pct >= 80
                              ? const Color(0xFF4CAF50)
                              : const Color(0xFF2196F3)),
                      minHeight: 3,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Row(
                    children: [
                      Text(_formatProgress(data['completion_percentage']),
                          style: const TextStyle(
                              color: Color(0xFF6B7280), fontSize: 11)),
                      const SizedBox(width: 8),
                      Text('đã xem',
                          style: const TextStyle(
                              color: Color(0xFF6B7280), fontSize: 11)),
                      const Spacer(),
                      if (duration != null)
                        Text(_formatTime(duration),
                            style: const TextStyle(
                                color: Color(0xFF6B7280), fontSize: 11)),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            const Icon(Icons.chevron_right_rounded,
                color: Color(0xFF6B7280), size: 18),
          ],
        ),
      ),
    );
  }
}