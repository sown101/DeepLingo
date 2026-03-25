import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';

import 'injection_container.dart' as di;
import 'features/home/domain/entities/video.dart';
import 'features/home/presentation/pages/home_page.dart';
import 'features/video_player/presentation/pages/video_player_page.dart';
import 'features/dictionary/presentation/pages/dictionary_standalone_page.dart';
import 'features/vocabulary/presentation/pages/vocabulary_page.dart';
import 'features/auth/presentation/pages/auth_page.dart';
import 'features/auth/presentation/pages/profile_page.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: Brightness.light,
  ));

  // Load .env
  await dotenv.load(fileName: '.env');

  // Init Supabase
  await Supabase.initialize(
    url: dotenv.env['SUPABASE_URL'] ?? '',
    anonKey: dotenv.env['SUPABASE_KEY'] ?? '',
  );

  await di.init();
  runApp(const DeepLingoApp());
}

class DeepLingoApp extends StatelessWidget {
  const DeepLingoApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'DeepLingo',
      debugShowCheckedModeBanner: false,
      theme: _buildDarkTheme(),
      // AuthWrapper tự động show AuthPage hoặc AppShell
      home: const AuthWrapper(child: AppShell()),
      onGenerateRoute: (settings) {
        if (settings.name == '/video-player') {
          final args = settings.arguments;
          if (args is Video) {
            return MaterialPageRoute(
              builder: (_) =>
                  VideoPlayerPage(videoId: args.videoId, video: args),
            );
          }
          if (args is String) {
            return MaterialPageRoute(
              builder: (_) => VideoPlayerPage(videoId: args),
            );
          }
        }
        return null;
      },
    );
  }

  ThemeData _buildDarkTheme() {
    const bg      = Color(0xFF0F1117);
    const surface = Color(0xFF1A1D26);
    const card    = Color(0xFF21253A);
    const primary = Color(0xFF2196F3);
    const accent  = Color(0xFF64B5F6);

    return ThemeData(
      brightness: Brightness.dark,
      scaffoldBackgroundColor: bg,
      primaryColor: primary,
      useMaterial3: true,
      colorScheme: const ColorScheme.dark(
        primary: primary,
        secondary: accent,
        surface: surface,
        background: bg,
        onPrimary: Colors.white,
        onSurface: Colors.white,
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: bg,
        foregroundColor: Colors.white,
        elevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
            color: Colors.white, fontSize: 20, fontWeight: FontWeight.bold),
      ),
      cardTheme: CardThemeData(
        color: card,
        elevation: 0,
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14)),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: surface,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: BorderSide.none,
        ),
        hintStyle: const TextStyle(color: Color(0xFF6B7280)),
      ),
      textTheme: const TextTheme(
        headlineLarge: TextStyle(
            color: Colors.white, fontWeight: FontWeight.bold),
        bodyLarge: TextStyle(color: Colors.white),
        bodyMedium: TextStyle(color: Color(0xFFB0B8C8)),
        bodySmall: TextStyle(color: Color(0xFF6B7280)),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// APP SHELL — Bottom Navigation
// ─────────────────────────────────────────────────────────────────────────────

class AppShell extends StatefulWidget {
  const AppShell({super.key});

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  int _currentIndex = 0;

  final _pages = const [
    HomePage(),
    DictionaryStandalonePage(),
    VocabularyPage(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(index: _currentIndex, children: _pages),
      bottomNavigationBar: _buildBottomNav(),
    );
  }

  Widget _buildBottomNav() {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        border: Border(
          top: BorderSide(
              color: Colors.white.withOpacity(0.07), width: 0.5),
        ),
      ),
      child: SafeArea(
        child: SizedBox(
          height: 62,
          child: Row(
            children: [
              _NavItem(icon: Icons.home_rounded,
                  label: 'Trang chủ', index: 0,
                  current: _currentIndex, onTap: _onTap),
              _NavItem(icon: Icons.menu_book_rounded,
                  label: 'Từ điển', index: 1,
                  current: _currentIndex, onTap: _onTap),
              _NavItem(icon: Icons.bookmark_rounded,
                  label: 'Từ vựng', index: 2,
                  current: _currentIndex, onTap: _onTap),

            ],
          ),
        ),
      ),
    );
  }

  void _onTap(int i) => setState(() => _currentIndex = i);
}

class _NavItem extends StatelessWidget {
  final IconData icon;
  final String label;
  final int index;
  final int current;
  final void Function(int) onTap;

  const _NavItem({
    required this.icon, required this.label,
    required this.index, required this.current, required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final active = index == current;
    const primary = Color(0xFF2196F3);
    return Expanded(
      child: GestureDetector(
        onTap: () => onTap(index),
        behavior: HitTestBehavior.opaque,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            AnimatedContainer(
              duration: const Duration(milliseconds: 200),
              padding: const EdgeInsets.symmetric(
                  horizontal: 16, vertical: 4),
              decoration: BoxDecoration(
                color: active
                    ? primary.withOpacity(0.15)
                    : Colors.transparent,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Icon(icon,
                  size: 22,
                  color: active ? primary : const Color(0xFF6B7280)),
            ),
            const SizedBox(height: 2),
            Text(label,
                style: TextStyle(
                    fontSize: 10,
                    fontWeight: active
                        ? FontWeight.w600
                        : FontWeight.normal,
                    color: active
                        ? primary
                        : const Color(0xFF6B7280))),
          ],
        ),
      ),
    );
  }
}