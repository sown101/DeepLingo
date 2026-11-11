import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

class ThemePreference extends ChangeNotifier {
  static const _key = 'deeplingo.theme';
  ThemeMode _mode = ThemeMode.system;
  ThemeMode get mode => _mode;
  int _revision = 0;
  bool _disposed = false;
  Future<void> _writes = Future.value();

  Future<void> load() async {
    final revision = _revision;
    try {
      final prefs = await SharedPreferences.getInstance();
      final stored = prefs.getString(_key);
      if (_disposed || revision != _revision) return;
      _mode =
          ThemeMode.values.where((mode) => mode.name == stored).firstOrNull ??
          ThemeMode.system;
      notifyListeners();
    } catch (_) {
      // The platform default works when local preferences are unavailable.
    }
  }

  Future<void> select(ThemeMode mode) async {
    if (_mode == mode) return;
    _revision++;
    _mode = mode;
    notifyListeners();
    _writes = _writes.then((_) async {
      try {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_key, mode.name);
      } catch (_) {
        // The selected theme remains usable for this session.
      }
    });
    await _writes;
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
