// lib/features/auth/presentation/pages/auth_page.dart
// Đăng nhập / Đăng ký bằng Email + Google
// Dùng supabase_flutter (đã có trong pubspec)

import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class AuthPage extends StatefulWidget {
  const AuthPage({super.key});

  @override
  State<AuthPage> createState() => _AuthPageState();
}

class _AuthPageState extends State<AuthPage>
    with SingleTickerProviderStateMixin {
  late TabController _tab;
  final _supabase = Supabase.instance.client;

  // Login form
  final _loginEmailCtrl    = TextEditingController();
  final _loginPasswordCtrl = TextEditingController();

  // Register form
  final _regEmailCtrl    = TextEditingController();
  final _regPasswordCtrl = TextEditingController();
  final _regConfirmCtrl  = TextEditingController();
  final _regNameCtrl     = TextEditingController();

  bool _loading      = false;
  bool _showLoginPw  = false;
  bool _showRegPw    = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _tab = TabController(length: 2, vsync: this);
    _tab.addListener(() => setState(() => _error = null));
  }

  @override
  void dispose() {
    _tab.dispose();
    _loginEmailCtrl.dispose();
    _loginPasswordCtrl.dispose();
    _regEmailCtrl.dispose();
    _regPasswordCtrl.dispose();
    _regConfirmCtrl.dispose();
    _regNameCtrl.dispose();
    super.dispose();
  }

  // ── Actions ────────────────────────────────────────────────────────────────

  Future<void> _login() async {
    final email    = _loginEmailCtrl.text.trim();
    final password = _loginPasswordCtrl.text;
    if (email.isEmpty || password.isEmpty) {
      setState(() => _error = 'Vui lòng nhập đầy đủ thông tin');
      return;
    }
    setState(() { _loading = true; _error = null; });
    try {
      await _supabase.auth.signInWithPassword(
          email: email, password: password);
      // AuthWrapper sẽ tự detect session change và redirect
    } on AuthException catch (e) {
      if (mounted) setState(() => _error = _authError(e.message));
    } catch (e) {
      if (mounted) setState(() => _error = 'Lỗi kết nối: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _register() async {
    final name     = _regNameCtrl.text.trim();
    final email    = _regEmailCtrl.text.trim();
    final password = _regPasswordCtrl.text;
    final confirm  = _regConfirmCtrl.text;

    if (name.isEmpty || email.isEmpty || password.isEmpty) {
      setState(() => _error = 'Vui lòng nhập đầy đủ thông tin');
      return;
    }
    if (password != confirm) {
      setState(() => _error = 'Mật khẩu xác nhận không khớp');
      return;
    }
    if (password.length < 6) {
      setState(() => _error = 'Mật khẩu phải có ít nhất 6 ký tự');
      return;
    }

    setState(() { _loading = true; _error = null; });
    try {
      await _supabase.auth.signUp(
        email: email,
        password: password,
        data: {'display_name': name},
      );
      if (mounted) {
        setState(() => _error = null);
        _showSuccessSnack('Đăng ký thành công! Kiểm tra email để xác nhận.');
        _tab.animateTo(0); // switch to login tab
      }
    } on AuthException catch (e) {
      if (mounted) setState(() => _error = _authError(e.message));
    } catch (e) {
      if (mounted) setState(() => _error = 'Lỗi kết nối: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _loginWithGoogle() async {
    setState(() { _loading = true; _error = null; });
    try {
      await _supabase.auth.signInWithOAuth(
        OAuthProvider.google,
        redirectTo: 'io.supabase.deeplingo://login-callback',
      );
    } on AuthException catch (e) {
      if (mounted) setState(() => _error = _authError(e.message));
    } catch (e) {
      if (mounted) setState(() => _error = 'Lỗi Google login: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _forgotPassword() async {
    final email = _loginEmailCtrl.text.trim();
    if (email.isEmpty) {
      setState(() => _error = 'Nhập email trước rồi bấm quên mật khẩu');
      return;
    }
    setState(() { _loading = true; _error = null; });
    try {
      await _supabase.auth.resetPasswordForEmail(email);
      if (mounted) _showSuccessSnack('Đã gửi link đặt lại mật khẩu tới $email');
    } catch (e) {
      if (mounted) setState(() => _error = 'Không thể gửi email: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _showSuccessSnack(String msg) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text(msg),
      backgroundColor: const Color(0xFF1A1D26),
      behavior: SnackBarBehavior.floating,
    ));
  }

  String _authError(String msg) {
    if (msg.contains('Invalid login credentials'))
      return 'Email hoặc mật khẩu không đúng';
    if (msg.contains('Email not confirmed'))
      return 'Email chưa được xác nhận. Kiểm tra hộp thư.';
    if (msg.contains('already registered') || msg.contains('already been registered'))
      return 'Email này đã được đăng ký';
    if (msg.contains('rate limit')) return 'Thử lại sau vài phút';
    return msg;
  }

  // ── Build ──────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0F1117),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 28),
          child: Column(
            children: [
              const SizedBox(height: 52),
              // Logo
              _buildLogo(),
              const SizedBox(height: 40),
              // Tab bar
              _buildTabBar(),
              const SizedBox(height: 28),
              // Tab content
              AnimatedSize(
                duration: const Duration(milliseconds: 250),
                child: _tab.index == 0
                    ? _buildLoginForm()
                    : _buildRegisterForm(),
              ),
              const SizedBox(height: 20),
              // Error
              if (_error != null) _buildError(),
              const SizedBox(height: 16),
              // Divider
              _buildDivider(),
              const SizedBox(height: 16),
              // Google button
              _buildGoogleButton(),
              const SizedBox(height: 32),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildLogo() {
    return Column(
      children: [
        Container(
          width: 72, height: 72,
          decoration: BoxDecoration(
            color: const Color(0xFF2196F3).withOpacity(0.15),
            borderRadius: BorderRadius.circular(20),
            border: Border.all(
                color: const Color(0xFF2196F3).withOpacity(0.3)),
          ),
          child: const Icon(Icons.school_rounded,
              color: Color(0xFF2196F3), size: 36),
        ),
        const SizedBox(height: 14),
        const Text('DeepLingo',
            style: TextStyle(
                color: Colors.white,
                fontSize: 28,
                fontWeight: FontWeight.bold,
                letterSpacing: -0.5)),
        const SizedBox(height: 4),
        Text('Học ngôn ngữ qua video',
            style: TextStyle(color: Colors.grey.shade500, fontSize: 14)),
      ],
    );
  }

  Widget _buildTabBar() {
    return Container(
      height: 44,
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(12),
      ),
      child: TabBar(
        controller: _tab,
        indicator: BoxDecoration(
          color: const Color(0xFF2196F3),
          borderRadius: BorderRadius.circular(10),
        ),
        indicatorSize: TabBarIndicatorSize.tab,
        dividerColor: Colors.transparent,
        labelColor: Colors.white,
        unselectedLabelColor: const Color(0xFF6B7280),
        labelStyle: const TextStyle(
            fontWeight: FontWeight.w600, fontSize: 14),
        padding: const EdgeInsets.all(4),
        tabs: const [
          Tab(text: 'Đăng nhập'),
          Tab(text: 'Đăng ký'),
        ],
      ),
    );
  }

  // ── Login form ─────────────────────────────────────────────────────────────

  Widget _buildLoginForm() {
    return Column(
      key: const ValueKey('login'),
      children: [
        _Field(
          controller: _loginEmailCtrl,
          hint: 'Email',
          icon: Icons.email_outlined,
          keyboardType: TextInputType.emailAddress,
        ),
        const SizedBox(height: 12),
        _Field(
          controller: _loginPasswordCtrl,
          hint: 'Mật khẩu',
          icon: Icons.lock_outline_rounded,
          obscure: !_showLoginPw,
          suffix: IconButton(
            icon: Icon(
              _showLoginPw
                  ? Icons.visibility_off_outlined
                  : Icons.visibility_outlined,
              color: const Color(0xFF6B7280), size: 18,
            ),
            onPressed: () =>
                setState(() => _showLoginPw = !_showLoginPw),
          ),
          onSubmit: (_) => _loading ? null : _login(),
        ),
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerRight,
          child: TextButton(
            onPressed: _loading ? null : _forgotPassword,
            style: TextButton.styleFrom(
                foregroundColor: const Color(0xFF64B5F6),
                padding: EdgeInsets.zero,
                minimumSize: const Size(0, 32)),
            child: const Text(
              'Quên mật khẩu?',
              style: TextStyle(fontSize: 13),
            ),
          ),
        ),
        const SizedBox(height: 8),
        _PrimaryButton(
          label: 'Đăng nhập',
          loading: _loading,
          onPressed: _login,
        ),
      ],
    );
  }

  // ── Register form ──────────────────────────────────────────────────────────

  Widget _buildRegisterForm() {
    return Column(
      key: const ValueKey('register'),
      children: [
        _Field(
          controller: _regNameCtrl,
          hint: 'Tên hiển thị',
          icon: Icons.person_outline_rounded,
          textCapitalization: TextCapitalization.words,
        ),
        const SizedBox(height: 12),
        _Field(
          controller: _regEmailCtrl,
          hint: 'Email',
          icon: Icons.email_outlined,
          keyboardType: TextInputType.emailAddress,
        ),
        const SizedBox(height: 12),
        _Field(
          controller: _regPasswordCtrl,
          hint: 'Mật khẩu (ít nhất 6 ký tự)',
          icon: Icons.lock_outline_rounded,
          obscure: !_showRegPw,
          suffix: IconButton(
            icon: Icon(
              _showRegPw
                  ? Icons.visibility_off_outlined
                  : Icons.visibility_outlined,
              color: const Color(0xFF6B7280), size: 18,
            ),
            onPressed: () => setState(() => _showRegPw = !_showRegPw),
          ),
        ),
        const SizedBox(height: 12),
        _Field(
          controller: _regConfirmCtrl,
          hint: 'Xác nhận mật khẩu',
          icon: Icons.lock_outline_rounded,
          obscure: true,
          onSubmit: (_) => _loading ? null : _register(),
        ),
        const SizedBox(height: 20),
        _PrimaryButton(
          label: 'Đăng ký',
          loading: _loading,
          onPressed: _register,
        ),
      ],
    );
  }

  Widget _buildError() {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.red.withOpacity(0.1),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: Colors.red.withOpacity(0.3)),
      ),
      child: Row(
        children: [
          const Icon(Icons.error_outline, color: Colors.red, size: 16),
          const SizedBox(width: 8),
          Expanded(
            child: Text(_error!,
                style: const TextStyle(color: Colors.red, fontSize: 13)),
          ),
        ],
      ),
    );
  }

  Widget _buildDivider() {
    return Row(
      children: [
        Expanded(
            child: Divider(color: Colors.white.withOpacity(0.1))),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Text('hoặc',
              style: TextStyle(
                  color: Colors.grey.shade600, fontSize: 13)),
        ),
        Expanded(
            child: Divider(color: Colors.white.withOpacity(0.1))),
      ],
    );
  }

  Widget _buildGoogleButton() {
    return SizedBox(
      width: double.infinity,
      child: OutlinedButton(
        onPressed: _loading ? null : _loginWithGoogle,
        style: OutlinedButton.styleFrom(
          foregroundColor: Colors.white,
          side: BorderSide(color: Colors.white.withOpacity(0.15)),
          backgroundColor: const Color(0xFF1A1D26),
          padding: const EdgeInsets.symmetric(vertical: 14),
          shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12)),
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            // Google G icon
            Container(
              width: 20, height: 20,
              decoration: const BoxDecoration(
                shape: BoxShape.circle,
                color: Colors.white,
              ),
              child: const Center(
                child: Text('G',
                    style: TextStyle(
                        color: Color(0xFF4285F4),
                        fontSize: 13,
                        fontWeight: FontWeight.bold)),
              ),
            ),
            const SizedBox(width: 10),
            const Text('Tiếp tục với Google',
                style: TextStyle(fontWeight: FontWeight.w500)),
          ],
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// AUTH WRAPPER — tự động redirect dựa trên session
// Đặt làm home trong MaterialApp thay vì AppShell
// ─────────────────────────────────────────────────────────────────────────────

class AuthWrapper extends StatefulWidget {
  final Widget child; // AppShell
  const AuthWrapper({super.key, required this.child});

  @override
  State<AuthWrapper> createState() => _AuthWrapperState();
}

class _AuthWrapperState extends State<AuthWrapper> {
  final _supabase = Supabase.instance.client;
  bool _initialized = false;
  bool _loggedIn = false;

  @override
  void initState() {
    super.initState();
    final session = _supabase.auth.currentSession;
    _loggedIn = session != null;
    _initialized = true;

    _supabase.auth.onAuthStateChange.listen((data) {
      if (!mounted) return;
      final wasLoggedIn = _loggedIn;
      final nowLoggedIn = data.session != null;

      setState(() {
        _loggedIn = nowLoggedIn;
      });

      // FIX: Khi logout, clear toàn bộ stack Navigator để
      // không còn route nào chồng lên AuthPage
      if (wasLoggedIn && !nowLoggedIn) {
        // Dùng addPostFrameCallback để tránh gọi Navigator trong build
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) {
            Navigator.of(context)
                .pushNamedAndRemoveUntil('/', (_) => false);
          }
        });
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    if (!_initialized) {
      return const Scaffold(
        backgroundColor: Color(0xFF0F1117),
        body: Center(
          child: CircularProgressIndicator(color: Color(0xFF2196F3)),
        ),
      );
    }
    return _loggedIn ? widget.child : const AuthPage();
  }
}


// ─────────────────────────────────────────────────────────────────────────────
// AUTH SERVICE — helper dùng ở các page khác để lấy user id
// ─────────────────────────────────────────────────────────────────────────────

class AuthService {
  static final _supabase = Supabase.instance.client;

  static String? get currentUserId =>
      _supabase.auth.currentUser?.id;

  static String get userId =>
      _supabase.auth.currentUser?.id ?? '';

  static String? get userEmail =>
      _supabase.auth.currentUser?.email;

  static String get displayName =>
      _supabase.auth.currentUser?.userMetadata?['display_name'] as String?
          ?? userEmail?.split('@').first
          ?? 'User';

  static Future<void> signOut() async {
    await _supabase.auth.signOut();
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SMALL WIDGETS
// ─────────────────────────────────────────────────────────────────────────────

class _Field extends StatelessWidget {
  final TextEditingController controller;
  final String hint;
  final IconData icon;
  final bool obscure;
  final Widget? suffix;
  final TextInputType? keyboardType;
  final TextCapitalization textCapitalization;
  final void Function(String)? onSubmit;

  const _Field({
    required this.controller,
    required this.hint,
    required this.icon,
    this.obscure = false,
    this.suffix,
    this.keyboardType,
    this.textCapitalization = TextCapitalization.none,
    this.onSubmit,
  });

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      obscureText: obscure,
      keyboardType: keyboardType,
      textCapitalization: textCapitalization,
      onSubmitted: onSubmit,
      style: const TextStyle(color: Colors.white, fontSize: 15),
      decoration: InputDecoration(
        hintText: hint,
        hintStyle: const TextStyle(color: Color(0xFF6B7280)),
        prefixIcon:
        Icon(icon, color: const Color(0xFF6B7280), size: 20),
        suffixIcon: suffix,
        filled: true,
        fillColor: const Color(0xFF1A1D26),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: BorderSide.none,
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: BorderSide(
              color: Colors.white.withOpacity(0.08), width: 0.5),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(
              color: Color(0xFF2196F3), width: 1.5),
        ),
        contentPadding:
        const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      ),
    );
  }
}

class _PrimaryButton extends StatelessWidget {
  final String label;
  final bool loading;
  final VoidCallback onPressed;

  const _PrimaryButton({
    required this.label,
    required this.loading,
    required this.onPressed,
  });

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: double.infinity,
      child: ElevatedButton(
        onPressed: loading ? null : onPressed,
        style: ElevatedButton.styleFrom(
          backgroundColor: const Color(0xFF2196F3),
          foregroundColor: Colors.white,
          disabledBackgroundColor:
          const Color(0xFF2196F3).withOpacity(0.4),
          padding: const EdgeInsets.symmetric(vertical: 14),
          shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12)),
          elevation: 0,
        ),
        child: loading
            ? const SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(
                strokeWidth: 2, color: Colors.white))
            : Text(label,
            style: const TextStyle(
                fontWeight: FontWeight.bold, fontSize: 15)),
      ),
    );
  }
}

// Extension để dùng fontSize trong TextButton
extension on TextButton {
  static Widget styled(
      {required VoidCallback? onPressed,
        required String text,
        double fontSize = 14}) {
    return TextButton(
      onPressed: onPressed,
      child:
      Text(text, style: TextStyle(fontSize: fontSize)),
    );
  }
}