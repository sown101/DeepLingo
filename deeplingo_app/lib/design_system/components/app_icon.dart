import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

/// Paths from the web design system's Icon.tsx and notebookIcons.tsx.
enum WebIconName {
  home(
    'M12 3.2 3 10.4V20a1 1 0 0 0 1 1h5.5v-6h5v6H20a1 1 0 0 0 1-1v-9.6z',
    filled: true,
  ),
  library(
    'M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zm6 4v6l5-3z',
    filled: true,
  ),
  notebook(
    'M5 3h14v18H5a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3Zm1 2v12h11V5Zm-1 14a1 1 0 0 0 0 2h12v-2Z',
    filled: true,
  ),
  review(
    'M8 3h11a2 2 0 0 1 2 2v11h-2V5H8zM5.5 7h9A2.5 2.5 0 0 1 17 9.5v9a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 3 18.5v-9A2.5 2.5 0 0 1 5.5 7z',
    filled: true,
  ),
  chart('M4 20V10m6 10V4m6 16v-7m4 7H3'),
  back('m14 6-6 6 6 6'),
  chevron('m9 6 6 6-6 6'),
  close('m6 6 12 12M6 18 18 6'),
  profile('M20 21v-2a8 8 0 0 0-16 0v2M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z'),
  settings('M4 7h16M4 17h16M8 4v6M16 14v6'),
  logout('M9 4H4v16h5M9 12h11m-4-4 4 4-4 4'),
  search('m20 20-5-5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z'),
  plus('M12 5v14M5 12h14'),
  flame(
    'M12 3c1 3 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 1-3-1-6 1-9z',
  ),
  calendar('M4 6h16v14H4zM4 10h16M8 3v4M16 3v4'),
  check('m5 12 5 5 9-10'),
  analyze('M4 5h16M4 10h10M4 15h6m5-1-3 3 3 3m3-6 3 3-3 3'),
  subtitles('M4 5h16v14H4zM7 10h4M7 14h4M14 10h3M14 14h3'),
  scissors(
    'm8 8 12 12M8 16 20 4M9 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  ),
  dictation('M4 5h10M4 10h7M4 15h4m4 4 2-5 5-5 3 3-5 5-5 2Z'),
  mic(
    'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8',
  ),
  questions('M4 4h16v13H9l-5 4zM9 8a3 3 0 1 1 4 3v1M13 14h.01'),
  more('M5 12h.01M12 12h.01M19 12h.01'),
  refresh('M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 14 6M4 12a8 8 0 0 0 14 6'),
  book('M4 4h16v16H4zM8 4v16M12 8h4M12 12h4'),
  pause('M8 5v14M16 5v14'),
  play('m8 5 11 7-11 7z'),
  trash('M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7'),
  filter('M4 7h16M7 12h10M10 17h4'),
  donut('M21 12a9 9 0 1 1-9-9v9z'),
  dots('M12 5h.01M12 12h.01M12 19h.01'),
  edit('M4 20h4L19 9l-4-4L4 16zM14 6l4 4'),
  move(
    'M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3',
  ),
  sound('M4 10v4h3l4 4V6L7 10zM15 9a4 4 0 0 1 0 6M18 7a7 7 0 0 1 0 10'),
  note('M5 4h14v12l-4 4H5zM15 20v-4h4M8 9h8M8 13h5'),
  image('M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15 9h.01'),
  list('M5 7h14M5 12h14M5 17h14'),
  heart('M12 20s-7-4.6-9-9a5 5 0 0 1 9-3 5 5 0 0 1 9 3c-2 4.4-9 9-9 9z'),
  stop('M7 7h10v10H7z'),
  hint(
    'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10z',
  ),
  folder('M3 7h6l2 2h10v10H3z'),
  cards('M8 4h11v13M5 7h11v13H5z'),
  pen('M4 20l1-4L16 5l3 3L8 19zM14 7l3 3'),
  paste('M9 4h6v3H9zM6 5h3M15 5h3v15H6V5M9 12h6M9 16h6'),
  undo('M9 7L4 12l5 5M4 12h11a5 5 0 0 1 0 10h-3'),
  question('M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 18h.01'),
  eye(
    'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  ),
  erase('M8 20l-5-5L14 4l7 7-9 9zM8 20h13'),
  turtle('M4 15a6 6 0 0 1 12 0zM16 13h3a2 2 0 0 0 0-4h-2M6 15v3M14 15v3');

  const WebIconName(this.path, {this.filled = false});

  final String path;
  final bool filled;

  String get svg =>
      '<svg viewBox="0 0 24 24" fill="${filled ? '#000' : 'none'}" '
      '${filled ? '' : 'stroke="#000" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '}>'
      '<path d="$path" fill-rule="evenodd"/></svg>';
}

/// Renders web glyphs in the same IconTheme as existing Flutter controls.
/// The IconData constructor also accepts Material-only glyphs.
class AppIcon extends Icon {
  const AppIcon(
    super.icon, {
    super.key,
    super.size,
    super.color,
    super.semanticLabel,
    super.textDirection,
    super.applyTextScaling,
  }) : name = null;

  const AppIcon.named(
    WebIconName this.name, {
    super.key,
    double size = 20,
    super.color,
    super.semanticLabel,
    super.textDirection,
    super.applyTextScaling,
  }) : super(null, size: size);

  final WebIconName? name;

  @override
  Widget build(BuildContext context) {
    final glyph = name ?? _webGlyph(icon);
    if (glyph == null) return super.build(context);

    final theme = IconTheme.of(context);
    final nominalSize = size ?? theme.size ?? 24;
    final extent = (applyTextScaling ?? theme.applyTextScaling ?? false)
        ? MediaQuery.textScalerOf(context).scale(nominalSize)
        : nominalSize;
    final base =
        color ?? theme.color ?? Theme.of(context).colorScheme.onSurface;
    final opacity = theme.opacity ?? 1.0;
    final ink = opacity == 1.0
        ? base
        : base.withValues(alpha: base.a * opacity);
    return Semantics(
      label: semanticLabel,
      child: SvgPicture.string(
        glyph.svg,
        width: extent,
        height: extent,
        colorFilter: ColorFilter.mode(ink, BlendMode.srcIn),
        excludeFromSemantics: true,
      ),
    );
  }

  static WebIconName? _webGlyph(IconData? icon) => switch (icon) {
    Icons.home_outlined || Icons.home_rounded => WebIconName.home,
    Icons.book_outlined ||
    Icons.book_rounded ||
    Icons.bookmark_border_rounded ||
    Icons.bookmark_add_outlined => WebIconName.notebook,
    Icons.bar_chart_outlined || Icons.bar_chart_rounded => WebIconName.chart,
    Icons.ondemand_video_rounded ||
    Icons.ondemand_video_outlined ||
    Icons.video_library_outlined => WebIconName.library,
    Icons.menu_book_outlined || Icons.auto_stories_rounded => WebIconName.book,
    Icons.style_outlined => WebIconName.review,
    Icons.close ||
    Icons.close_rounded ||
    Icons.clear_rounded => WebIconName.close,
    Icons.chevron_left || Icons.chevron_left_rounded => WebIconName.back,
    Icons.chevron_right ||
    Icons.chevron_right_rounded ||
    Icons.arrow_forward_rounded => WebIconName.chevron,
    Icons.person_rounded => WebIconName.profile,
    Icons.search_rounded => WebIconName.search,
    Icons.add_rounded => WebIconName.plus,
    Icons.check ||
    Icons.check_circle_rounded ||
    Icons.check_circle_outline_rounded ||
    Icons.task_alt_rounded ||
    Icons.bookmark_added_rounded => WebIconName.check,
    Icons.mic_rounded || Icons.mic_none_rounded => WebIconName.mic,
    Icons.refresh_rounded ||
    Icons.sync_rounded ||
    Icons.replay_rounded => WebIconName.refresh,
    Icons.subtitles_rounded => WebIconName.subtitles,
    Icons.forum_rounded => WebIconName.questions,
    Icons.play_arrow_rounded || Icons.play_circle_outline => WebIconName.play,
    Icons.pause_rounded => WebIconName.pause,
    Icons.delete_outline_rounded => WebIconName.trash,
    Icons.stop_rounded => WebIconName.stop,
    Icons.volume_up_rounded => WebIconName.sound,
    Icons.help_rounded || Icons.help_outline_rounded => WebIconName.question,
    Icons.lightbulb_outline_rounded => WebIconName.hint,
    Icons.edit_note_rounded => WebIconName.note,
    Icons.visibility_outlined => WebIconName.eye,
    _ => null,
  };
}
