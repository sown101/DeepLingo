import 'dart:io';

import 'package:deeplingo_app/design_system/components/app_icon.dart';
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('every web icon keeps its original path and drawing attributes', () {
    final pathEntry = RegExp(r'^  (\w+): "([^"]+)",$', multiLine: true);
    final expected = {
      for (final name in ['Icon.tsx', 'notebookIcons.tsx'])
        for (final match in pathEntry.allMatches(
          File('../deeplingo_web/src/design/$name').readAsStringSync(),
        ))
          match[1]!: match[2]!,
    };
    expect({
      for (final icon in WebIconName.values) icon.name: icon.path,
    }, expected);
    for (final icon in WebIconName.values) {
      expect(icon.svg, contains('viewBox="0 0 24 24"'));
      expect(icon.svg, contains('fill-rule="evenodd"'));
      if (const {'home', 'library', 'notebook', 'review'}.contains(icon.name)) {
        expect(icon.svg, contains('fill="#000"'));
        expect(icon.svg, isNot(contains('stroke-width')));
      } else {
        expect(icon.svg, contains('fill="none"'));
        expect(icon.svg, contains('stroke-width="1.8"'));
        expect(icon.svg, contains('stroke-linecap="round"'));
        expect(icon.svg, contains('stroke-linejoin="round"'));
      }
    }
  });

  testWidgets('named glyphs size and tint through light and dark IconTheme', (
    tester,
  ) async {
    for (final brightness in Brightness.values) {
      final theme = ThemeData(brightness: brightness);
      final ink = theme.colorScheme.onSurface;
      await tester.pumpWidget(
        MaterialApp(
          theme: theme,
          home: Scaffold(
            body: IconTheme(
              data: IconThemeData(color: ink),
              child: Wrap(
                children: [
                  for (final name in WebIconName.values) AppIcon.named(name),
                  const AppIcon.named(
                    WebIconName.close,
                    size: 16,
                    color: Colors.red,
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final pictures = tester
          .widgetList<SvgPicture>(find.byType(SvgPicture))
          .toList();
      expect(pictures, hasLength(WebIconName.values.length + 1));
      for (final picture in pictures.take(WebIconName.values.length)) {
        expect(picture.width, 20);
        expect(picture.height, 20);
        expect(picture.colorFilter, ColorFilter.mode(ink, BlendMode.srcIn));
      }
      expect(pictures.last.width, 16);
      expect(pictures.last.height, 16);
      expect(
        pictures.last.colorFilter,
        const ColorFilter.mode(Colors.red, BlendMode.srcIn),
      );
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('an icon swap preserves its control and Material-only icons', (
    tester,
  ) async {
    var tapped = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Row(
            children: [
              IconButton(
                onPressed: () => tapped = true,
                tooltip: 'Close',
                icon: const AppIcon(Icons.close_rounded),
              ),
              const AppIcon(Icons.lock_outline_rounded),
            ],
          ),
        ),
      ),
    );
    final button = find.byTooltip('Close');
    expect(
      tester.getSize(find.byType(IconButton)).shortestSide,
      greaterThanOrEqualTo(48),
    );
    expect(find.byIcon(Icons.close_rounded), findsOneWidget);
    expect(find.byType(SvgPicture), findsOneWidget);
    expect(find.byIcon(Icons.lock_outline_rounded), findsOneWidget);
    await tester.tap(button);
    expect(tapped, isTrue);
  });
}
