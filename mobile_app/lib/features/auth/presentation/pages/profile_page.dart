// lib/features/auth/presentation/pages/profile_page.dart

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:supabase_flutter/supabase_flutter.dart';

import '../../../../core/constants/api_constants.dart';
import 'auth_page.dart';

class ProfilePage extends StatefulWidget {
  const ProfilePage({super.key});

  @override
  State<ProfilePage> createState() => _ProfilePageState();
}

class _ProfilePageState extends State<ProfilePage> {
  final _supabase = Supabase.instance.client;
  Map<String, dynamic> _stats = {};
  bool _loadingStats = true;

  @override
  void initState() {
    super.initState();
    _loadStats();
  }

  Future<void> _loadStats() async {
    final userId = AuthService.userId;
    if (userId.isEmpty) {
      if (mounted) {
        setState(() {
          _loadingStats = false;
        });
      }
      return;
    }

    try {
      final results = await Future.wait([
        _fetchVocabCount(userId),
        _fetchVideoCount(userId),
        _fetchStreak(userId),
        _fetchReviewCount(userId),
      ]);

      if (mounted) {
        setState(() {
          _stats = {
            'vocab_count': results[0],
            'video_count': results[1],
            'streak_days': results[2],
            'review_count': results[3],
          };
          _loadingStats = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loadingStats = false);
    }
  }

  Future<int> _fetchVocabCount(String userId) async {
    try {
      final res = await _supabase
          .from('saved_words')
          .select('id')
          .eq('user_id', userId)
          .count(CountOption.exact);
      return res.count;
    } catch (_) {
      return 0;
    }
  }

  Future<int> _fetchVideoCount(String userId) async {
    try {
      final res = await _supabase
          .from('user_library')
          .select('id')
          .eq('user_id', userId)
          .count(CountOption.exact);
      return res.count;
    } catch (_) {
      return 0;
    }
  }

  Future<int> _fetchReviewCount(String userId) async {
    try {
      final res = await _supabase
          .from('flashcard_reviews')
          .select('id')
          .eq('user_id', userId)
          .count(CountOption.exact);
      return res.count;
    } catch (_) {
      return 0;
    }
  }

  Future<int> _fetchStreak(String userId) async {
    try {
      final res = await _supabase
          .from('user_practice_streaks')
          .select('practice_date')
          .eq('user_id', userId)
          .order('practice_date', ascending: false)
          .limit(30);
      if (res.isEmpty) return 0;
      int streak = 0;
      DateTime check = DateTime.now();
      for (final row in res) {
        final date = DateTime.parse(row['practice_date']);
        final diff = check.difference(date).inDays;
        if (diff <= 1) {
          streak++;
          check = date;
        } else break;
      }
      return streak;
    } catch (_) { return 0; }
  }

  Future<void> _signOut() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF1A1D26),
        title: const Text('Đăng xuất?',
            style: TextStyle(color: Colors.white)),
        content: Text('Bạn có chắc muốn đăng xuất không?',
            style: TextStyle(color: Colors.grey.shade400)),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text('Huỷ',
                style: TextStyle(color: Colors.grey.shade400)),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Đăng xuất',
                style: TextStyle(color: Colors.red)),
          ),
        ],
      ),
    );
    if (confirmed != true) return;

    await AuthService.signOut();

    // FIX: Clear toàn bộ navigation stack → về '/' (AuthWrapper sẽ show AuthPage)
    if (mounted) {
      Navigator.of(context).pushNamedAndRemoveUntil('/', (_) => false);
    }
  }

  Future<void> _changePassword() async {
    final ctrl = TextEditingController();
    final newCtrl = TextEditingController();
    final result = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom + 24,
          left: 24, right: 24, top: 20,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Đổi mật khẩu',
                style: TextStyle(color: Colors.white,
                    fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 16),
            _PassField(ctrl: ctrl, hint: 'Mật khẩu mới'),
            const SizedBox(height: 12),
            _PassField(ctrl: newCtrl, hint: 'Xác nhận mật khẩu mới'),
            const SizedBox(height: 20),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () async {
                  if (ctrl.text != newCtrl.text) {
                    ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('Mật khẩu không khớp')));
                    return;
                  }
                  try {
                    await _supabase.auth.updateUser(
                        UserAttributes(password: ctrl.text));
                    if (context.mounted) Navigator.pop(context, true);
                  } catch (e) {
                    if (context.mounted)
                      ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(content: Text('Lỗi: $e')));
                  }
                },
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color(0xFF2196F3),
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                child: const Text('Cập nhật',
                    style: TextStyle(fontWeight: FontWeight.bold)),
              ),
            ),
          ],
        ),
      ),
    );
    if (result == true && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('✅ Đổi mật khẩu thành công')));
    }
  }

  // ── BUILD ──────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    final name  = AuthService.displayName;
    final email = AuthService.userEmail ?? '';
    final initials = name.isNotEmpty ? name[0].toUpperCase() : '?';

    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      appBar: AppBar(title: const Text('Cá nhân')),
      body: RefreshIndicator(
        onRefresh: _loadStats,
        color: const Color(0xFF2196F3),
        backgroundColor: const Color(0xFF1A1D26),
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            // ── Avatar + name + email ────────────────────────────────────────
            Center(
              child: Column(
                children: [
                  Container(
                    width: 88, height: 88,
                    decoration: BoxDecoration(
                      color: const Color(0xFF2196F3).withOpacity(0.2),
                      shape: BoxShape.circle,
                      border: Border.all(
                          color: const Color(0xFF2196F3).withOpacity(0.4),
                          width: 2),
                    ),
                    child: Center(
                      child: Text(initials,
                          style: const TextStyle(
                              color: Color(0xFF2196F3),
                              fontSize: 36,
                              fontWeight: FontWeight.bold)),
                    ),
                  ),
                  const SizedBox(height: 14),
                  Text(name,
                      style: const TextStyle(
                          color: Colors.white,
                          fontSize: 22,
                          fontWeight: FontWeight.bold)),
                  const SizedBox(height: 4),
                  Text(email,
                      style: const TextStyle(
                          color: Color(0xFF6B7280), fontSize: 14)),
                ],
              ),
            ),
            const SizedBox(height: 28),

            // ── Stats ────────────────────────────────────────────────────────
            if (_loadingStats)
              const Center(
                child: Padding(
                  padding: EdgeInsets.all(16),
                  child: CircularProgressIndicator(
                      color: Color(0xFF2196F3), strokeWidth: 2),
                ),
              )
            else
              Row(
                children: [
                  _StatCard(
                    icon: Icons.local_fire_department_rounded,
                    color: const Color(0xFFFF5722),
                    value: '${_stats['streak_days'] ?? 0}',
                    label: 'Streak',
                    unit: 'ngày',
                  ),
                  const SizedBox(width: 10),
                  _StatCard(
                    icon: Icons.bookmark_rounded,
                    color: const Color(0xFF2196F3),
                    value: '${_stats['vocab_count'] ?? 0}',
                    label: 'Từ vựng',
                    unit: 'từ',
                  ),
                  const SizedBox(width: 10),
                  _StatCard(
                    icon: Icons.play_circle_rounded,
                    color: const Color(0xFF4CAF50),
                    value: '${_stats['video_count'] ?? 0}',
                    label: 'Video',
                    unit: 'đã xem',
                  ),
                  const SizedBox(width: 10),
                  _StatCard(
                    icon: Icons.psychology_rounded,
                    color: const Color(0xFF9C27B0),
                    value: '${_stats['review_count'] ?? 0}',
                    label: 'Ôn tập',
                    unit: 'lần',
                  ),
                ],
              ),
            const SizedBox(height: 24),

            // ── Settings section ─────────────────────────────────────────────
            _SectionLabel('Cài đặt'),
            _SettingsTile(
              icon: Icons.lock_outline_rounded,
              iconColor: const Color(0xFF2196F3),
              title: 'Đổi mật khẩu',
              onTap: _changePassword,
            ),
            _SettingsTile(
              icon: Icons.notifications_outlined,
              iconColor: const Color(0xFFFFC107),
              title: 'Thông báo nhắc ôn tập',
              trailing: Switch(
                value: true,
                onChanged: (_) {},
                activeColor: const Color(0xFF2196F3),
              ),
            ),
            const SizedBox(height: 16),

            // ── App section ──────────────────────────────────────────────────
            _SectionLabel('Ứng dụng'),
            _SettingsTile(
              icon: Icons.info_outline_rounded,
              iconColor: const Color(0xFF6B7280),
              title: 'Phiên bản',
              trailing: Text('1.0.0',
                  style: TextStyle(
                      color: Colors.grey.shade600, fontSize: 13)),
            ),
            const SizedBox(height: 16),

            // ── Sign out ─────────────────────────────────────────────────────
            _SectionLabel('Tài khoản'),
            _SettingsTile(
              icon: Icons.logout_rounded,
              iconColor: Colors.red,
              title: 'Đăng xuất',
              titleColor: Colors.red,
              showArrow: false,
              onTap: _signOut,
            ),
            const SizedBox(height: 40),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _StatCard extends StatelessWidget {
  final IconData icon;
  final Color color;
  final String value;
  final String label;
  final String unit;

  const _StatCard({
    required this.icon,
    required this.color,
    required this.value,
    required this.label,
    required this.unit,
  });

  @override
  Widget build(BuildContext context) => Expanded(
    child: Container(
      padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 8),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white.withOpacity(0.05)),
      ),
      child: Column(
        children: [
          Icon(icon, color: color, size: 22),
          const SizedBox(height: 6),
          Text(value,
              style: TextStyle(
                  color: color,
                  fontSize: 20,
                  fontWeight: FontWeight.bold)),
          const SizedBox(height: 2),
          Text(label,
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 11,
                  fontWeight: FontWeight.w500)),
          Text(unit,
              style: const TextStyle(
                  color: Color(0xFF6B7280), fontSize: 10)),
        ],
      ),
    ),
  );
}

class _SectionLabel extends StatelessWidget {
  final String text;
  const _SectionLabel(this.text);

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Text(text,
        style: const TextStyle(
            color: Color(0xFF6B7280),
            fontSize: 12,
            fontWeight: FontWeight.w500,
            letterSpacing: 0.5)),
  );
}

class _SettingsTile extends StatelessWidget {
  final IconData icon;
  final Color iconColor;
  final String title;
  final Color? titleColor;
  final Widget? trailing;
  final bool showArrow;
  final VoidCallback? onTap;

  const _SettingsTile({
    required this.icon,
    required this.iconColor,
    required this.title,
    this.titleColor,
    this.trailing,
    this.showArrow = true,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) => GestureDetector(
    onTap: onTap,
    child: Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Colors.white.withOpacity(0.05)),
      ),
      child: Row(
        children: [
          Container(
            width: 34, height: 34,
            decoration: BoxDecoration(
              color: iconColor.withOpacity(0.12),
              borderRadius: BorderRadius.circular(9),
            ),
            child: Icon(icon, color: iconColor, size: 18),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Text(title,
                style: TextStyle(
                    color: titleColor ?? Colors.white,
                    fontSize: 15,
                    fontWeight: FontWeight.w500)),
          ),
          trailing ??
              (showArrow
                  ? Icon(Icons.chevron_right_rounded,
                  color: Colors.grey.shade700, size: 20)
                  : const SizedBox.shrink()),
        ],
      ),
    ),
  );
}

class _PassField extends StatefulWidget {
  final TextEditingController ctrl;
  final String hint;
  const _PassField({required this.ctrl, required this.hint});

  @override
  State<_PassField> createState() => _PassFieldState();
}

class _PassFieldState extends State<_PassField> {
  bool _show = false;

  @override
  Widget build(BuildContext context) => TextField(
    controller: widget.ctrl,
    obscureText: !_show,
    style: const TextStyle(color: Colors.white),
    decoration: InputDecoration(
      hintText: widget.hint,
      hintStyle: const TextStyle(color: Color(0xFF6B7280)),
      filled: true,
      fillColor: const Color(0xFF252836),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide.none,
      ),
      suffixIcon: IconButton(
        icon: Icon(
          _show ? Icons.visibility_off_outlined : Icons.visibility_outlined,
          color: const Color(0xFF6B7280), size: 18,
        ),
        onPressed: () => setState(() => _show = !_show),
      ),
    ),
  );
}