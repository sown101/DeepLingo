import 'dart:convert';
import 'dart:io';

import 'package:integration_test/integration_test_driver_extended.dart';

Future<void> main() async {
  final adb = Platform.environment['DEEPLINGO_TEST_ADB'];
  final device = Platform.environment['DEEPLINGO_TEST_DEVICE'];
  final expected = Platform.environment['DEEPLINGO_TEST_AVD'];
  if (adb == null ||
      device == null ||
      expected == null ||
      !expected.startsWith('CodexDeepLingoGroupC')) {
    throw StateError(
      'Set explicit task-owned Android device, AVD and adb paths.',
    );
  }
  Future<ProcessResult> run(List<String> args) =>
      Process.run(adb, ['-s', device, ...args]);
  Future<void> identity() async {
    final result = await run(['emu', 'avd', 'name']);
    if (result.exitCode != 0 ||
        !const LineSplitter()
            .convert(result.stdout as String)
            .contains(expected)) {
      throw StateError('Refusing to touch a different Android emulator.');
    }
  }

  await identity();
  final captures = Directory(
    Platform.environment['DEEPLINGO_CAPTURE_DIR'] ?? 'build/group-c-captures',
  );
  await captures.create(recursive: true);
  var finished = false, saved = false;
  final monitor = () async {
    // Stop reading the screen once Save was tapped: UiAutomator turns accessibility on in the app while it runs.
    while (!finished && !saved) {
      await Future<void>.delayed(const Duration(seconds: 1));
      if (finished) break;
      await run(['shell', 'uiautomator', 'dump', '/sdcard/group-c-picker.xml']);
      if (finished) break;
      final dump = await run(['shell', 'cat', '/sdcard/group-c-picker.xml']);
      final xml = dump.stdout as String;
      for (final node in RegExp(r'<node\b[^>]*>').allMatches(xml)) {
        final attrs = {
          for (final a in RegExp(r'([\w:-]+)="([^"]*)"').allMatches(node[0]!))
            a[1]!: a[2]!,
        };
        final package = attrs['package'] ?? '';
        final text = (attrs['text'] ?? '').toUpperCase();
        if (!package.endsWith('.documentsui') ||
            !(text == 'SAVE' ||
                (text == 'REPLACE' &&
                    xml.contains('deeplingo-my-data.json')))) {
          continue;
        }
        if (attrs['enabled'] != 'true') continue;
        final bounds = RegExp(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]')
            .firstMatch(attrs['bounds'] ?? '');
        if (bounds == null) continue;
        await identity();
        final x = (int.parse(bounds[1]!) + int.parse(bounds[3]!)) ~/ 2;
        final y = (int.parse(bounds[2]!) + int.parse(bounds[4]!)) ~/ 2;
        await run(['shell', 'input', 'tap', '$x', '$y']);
        saved = true;
        break;
      }
    }
  }();
  try {
    await integrationDriver(
      onScreenshot: (name, bytes, [args]) async {
        if (!RegExp(r'^[a-z0-9-]+$').hasMatch(name)) return false;
        await File('${captures.path}/$name.png').writeAsBytes(bytes);
        return true;
      },
      responseDataCallback: (data) async {
        finished = true;
        await monitor;
        if (!saved) {
          throw StateError('The native export picker was not confirmed.');
        }
        final file = await run([
          'shell',
          'cat',
          '/sdcard/Download/deeplingo-my-data.json',
        ]);
        if (file.exitCode != 0) {
          throw StateError(
            'The native export file was not found in Downloads.',
          );
        }
        final json = jsonDecode(file.stdout as String) as Map;
        if (json['format'] != 'deeplingo-learner-export-v1') {
          throw StateError('Invalid exported fixture JSON.');
        }
        if (json['fixture_export_marker'] != data?['export_marker']) {
          throw StateError('Export belongs to an earlier fixture run.');
        }
        stdout.writeln('Native Android export JSON validated.');
      },
    );
  } finally {
    finished = true;
    await monitor;
  }
}
