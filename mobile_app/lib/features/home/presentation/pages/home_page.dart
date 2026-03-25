import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../injection_container.dart';
import '../../../../widgets/loading_indicator.dart';
import '../../../../widgets/error_view.dart';
import '../../domain/entities/video.dart';
import '../blocs/home/home_bloc.dart';
import '../widgets/video_grid.dart';
import '../widgets/search_bar_widget.dart';
import '../../../../features/auth/presentation/pages/auth_page.dart';
import '../../../../features/auth/presentation/pages/profile_page.dart';

class HomePage extends StatelessWidget {
  const HomePage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => sl<HomeBloc>()..add(const HomeStarted()),
      child: const _HomeView(),
    );
  }
}

class _HomeView extends StatefulWidget {
  const _HomeView();

  @override
  State<_HomeView> createState() => _HomeViewState();
}

class _HomeViewState extends State<_HomeView> {
  final TextEditingController _searchController = TextEditingController();
  bool _showSearch = false;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  void _onSearch(String query) {
    if (query.isNotEmpty) {
      context.read<HomeBloc>().add(SearchVideosEvent(query));
    }
  }

  void _navigateToVideo(Video video) {
    Navigator.pushNamed(context, '/video-player', arguments: video);
  }

  void _onImportVideo() => _showImportDialog(context);

  @override
  Widget build(BuildContext context) {
    return BlocListener<HomeBloc, HomeState>(
      listenWhen: (p, c) => p.importStatus != c.importStatus,
      listener: (context, state) {
        if (state.importStatus == ImportStatus.importing) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Row(children: [
              const SizedBox(width: 20, height: 20,
                child: CircularProgressIndicator(strokeWidth: 2,
                    valueColor: AlwaysStoppedAnimation(Colors.white)),
              ),
              const SizedBox(width: 12),
              Text(state.importMessage ?? 'Đang import...'),
            ]),
            backgroundColor: const Color(0xFF1A1D26),
            duration: const Duration(seconds: 30),
          ));
        }
        if (state.importStatus == ImportStatus.success) {
          ScaffoldMessenger.of(context).hideCurrentSnackBar();
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text('✅ ${state.lastImportedVideo?.title ?? 'Import thành công'}'),
            backgroundColor: const Color(0xFF1A1D26),
            duration: const Duration(seconds: 3),
          ));
        }
        if (state.importStatus == ImportStatus.failure) {
          ScaffoldMessenger.of(context).hideCurrentSnackBar();
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(state.importMessage ?? 'Import thất bại'),
            backgroundColor: Colors.red.shade900,
            duration: const Duration(seconds: 3),
          ));
        }
      },
      child: Scaffold(
        backgroundColor: const Color(0xFF0F1117),
        body: CustomScrollView(
          slivers: [
            _buildAppBar(),
            if (_showSearch) _buildSearchBar(),
            _buildFeaturedSection(),
            _buildImportsSection(),
            const SliverToBoxAdapter(child: SizedBox(height: 24)),
          ],
        ),
      ),
    );
  }

  // ── App Bar ────────────────────────────────────────────────────────────────

  Widget _buildAppBar() {
    return SliverAppBar(
      backgroundColor: const Color(0xFF0F1117),
      floating: true,
      snap: true,
      title: const Text('DeepLingo',
          style: TextStyle(
              color: Colors.white, fontSize: 24, fontWeight: FontWeight.bold)),
      actions: [
        IconButton(
          icon: Icon(_showSearch ? Icons.close : Icons.search,
              color: Colors.white),
          onPressed: () => setState(() {
            _showSearch = !_showSearch;
            if (!_showSearch) _searchController.clear();
          }),
        ),
        IconButton(
          icon: const Icon(Icons.add_circle_outline, color: Colors.white),
          tooltip: 'Import video',
          onPressed: _onImportVideo,
        ),
        // Avatar button → Profile page
        _AvatarButton(),
      ],
    );
  }

  Widget _buildSearchBar() {
    return SliverToBoxAdapter(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
        child: SearchBarWidget(
          controller: _searchController,
          onSearch: _onSearch,
        ),
      ),
    );
  }

  // ── Featured Videos ────────────────────────────────────────────────────────

  Widget _buildFeaturedSection() {
    return BlocBuilder<HomeBloc, HomeState>(
      buildWhen: (p, c) =>
      p.loadingFeatured != c.loadingFeatured ||
          p.featuredVideos != c.featuredVideos ||
          p.featuredError != c.featuredError,
      builder: (context, state) {
        if (state.loadingFeatured && state.featuredVideos.isEmpty) {
          return const SliverToBoxAdapter(
              child: Padding(
                  padding: EdgeInsets.all(32),
                  child: Center(child: CircularProgressIndicator())));
        }
        if (state.featuredVideos.isEmpty) return const SliverToBoxAdapter(child: SizedBox.shrink());

        return SliverToBoxAdapter(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _SectionHeader(
                title: 'Nổi bật',
                onSeeAll: () {},
              ),
              // Horizontal scroll — featured videos
              SizedBox(
                height: 220,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  itemCount: state.featuredVideos.length,
                  separatorBuilder: (_, __) => const SizedBox(width: 12),
                  itemBuilder: (_, i) => _FeaturedVideoCard(
                    video: state.featuredVideos[i],
                    onTap: _navigateToVideo,
                  ),
                ),
              ),
            ],
          ),
        );
      },
    );
  }

  // ── My Imports ─────────────────────────────────────────────────────────────

  Widget _buildImportsSection() {
    return BlocBuilder<HomeBloc, HomeState>(
      buildWhen: (p, c) =>
      p.loadingImports != c.loadingImports ||
          p.importedVideos != c.importedVideos,
      builder: (context, state) {
        return SliverToBoxAdapter(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _SectionHeader(
                title: 'Video của tôi',
                subtitle: state.importedVideos.isNotEmpty
                    ? '${state.importedVideos.length} video'
                    : null,
                trailing: IconButton(
                  icon: const Icon(Icons.add_rounded, color: Color(0xFF2196F3)),
                  onPressed: _onImportVideo,
                ),
              ),
              if (state.loadingImports && state.importedVideos.isEmpty)
                const Padding(
                    padding: EdgeInsets.all(24),
                    child: Center(child: CircularProgressIndicator()))
              else if (state.importedVideos.isEmpty)
                _buildEmptyImports()
              else
                VideoGrid(videos: state.importedVideos, onVideoTap: _navigateToVideo),
            ],
          ),
        );
      },
    );
  }

  Widget _buildEmptyImports() {
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      padding: const EdgeInsets.all(28),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1D26),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white.withOpacity(0.06)),
      ),
      child: Column(
        children: [
          const Icon(Icons.video_library_outlined,
              size: 48, color: Color(0xFF2196F3)),
          const SizedBox(height: 12),
          const Text('Chưa có video nào',
              style: TextStyle(
                  color: Colors.white,
                  fontSize: 16,
                  fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Text('Nhấn + để import video YouTube đầu tiên',
              textAlign: TextAlign.center,
              style: TextStyle(color: Colors.grey.shade500, fontSize: 13)),
          const SizedBox(height: 20),
          ElevatedButton.icon(
            onPressed: _onImportVideo,
            icon: const Icon(Icons.add, size: 16),
            label: const Text('Import Video'),
            style: ElevatedButton.styleFrom(
              backgroundColor: const Color(0xFF2196F3),
              foregroundColor: Colors.white,
              padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 12),
              shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10)),
            ),
          ),
        ],
      ),
    );
  }

  // ── Import Dialog ──────────────────────────────────────────────────────────

  void _showImportDialog(BuildContext context) {
    final bloc = context.read<HomeBloc>();
    final urlCtrl = TextEditingController();
    String selectedLang = 'vi';

    final languages = [
      ['vi', '🇻🇳', 'Tiếng Việt'],
      ['en', '🇺🇸', 'English'],
      ['zh', '🇨🇳', '中文'],
      ['ja', '🇯🇵', '日本語'],
      ['ko', '🇰🇷', '한국어'],
      ['fr', '🇫🇷', 'Français'],
      ['de', '🇩🇪', 'Deutsch'],
    ];

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF1A1D26),
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setS) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.of(ctx).viewInsets.bottom + 24,
            left: 24, right: 24, top: 20,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Handle
              Center(
                child: Container(
                  width: 40, height: 4,
                  decoration: BoxDecoration(
                    color: Colors.grey.shade700,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
              ),
              const SizedBox(height: 20),
              const Text('Import YouTube Video',
                  style: TextStyle(color: Colors.white, fontSize: 18,
                      fontWeight: FontWeight.bold)),
              const SizedBox(height: 16),
              TextField(
                controller: urlCtrl,
                autofocus: true,
                style: const TextStyle(color: Colors.white),
                decoration: InputDecoration(
                  hintText: 'Paste YouTube URL...',
                  prefixIcon: const Icon(Icons.link, color: Color(0xFF6B7280)),
                  filled: true,
                  fillColor: const Color(0xFF252836),
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),
                    borderSide: BorderSide.none,
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Text('Ngôn ngữ dịch',
                  style: TextStyle(color: Colors.grey.shade400, fontSize: 13)),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8, runSpacing: 8,
                children: languages.map((l) {
                  final code = l[0];
                  final flag = l[1];
                  final name = l[2];
                  final sel = selectedLang == code;
                  return GestureDetector(
                    onTap: () => setS(() => selectedLang = code),
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 12, vertical: 6),
                      decoration: BoxDecoration(
                        color: sel
                            ? const Color(0xFF2196F3)
                            : const Color(0xFF252836),
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(flag),
                          const SizedBox(width: 4),
                          Text(name,
                              style: TextStyle(
                                fontSize: 13,
                                color: sel ? Colors.white : Colors.grey.shade400,
                              )),
                        ],
                      ),
                    ),
                  );
                }).toList(),
              ),
              const SizedBox(height: 20),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton.icon(
                  icon: const Icon(Icons.download_rounded, size: 18),
                  label: const Text('Import',
                      style: TextStyle(fontWeight: FontWeight.bold)),
                  style: ElevatedButton.styleFrom(
                    backgroundColor: const Color(0xFF2196F3),
                    foregroundColor: Colors.white,
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12)),
                  ),
                  onPressed: () {
                    final url = urlCtrl.text.trim();
                    if (url.isEmpty) return;
                    Navigator.pop(ctx);
                    bloc.add(ImportVideoEvent(url, userLanguage: selectedLang));
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// FEATURED VIDEO CARD (horizontal scroll)
// ─────────────────────────────────────────────────────────────────────────────

class _FeaturedVideoCard extends StatelessWidget {
  final Video video;
  final void Function(Video) onTap;

  const _FeaturedVideoCard({required this.video, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: () => onTap(video),
      child: SizedBox(
        width: 180,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // Thumbnail
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: Stack(
                children: [
                  AspectRatio(
                    aspectRatio: 16 / 9,
                    child: video.thumbnailUrl != null
                        ? Image.network(video.thumbnailUrl!,
                        fit: BoxFit.cover,
                        errorBuilder: (_, __, ___) =>
                            Container(color: const Color(0xFF252836)))
                        : Container(color: const Color(0xFF252836)),
                  ),
                  // Duration badge
                  if (video.duration > 0)
                    Positioned(
                      bottom: 6, right: 6,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 6, vertical: 2),
                        decoration: BoxDecoration(
                          color: Colors.black.withOpacity(0.8),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Text(
                          _formatDuration(video.duration),
                          style: const TextStyle(
                              color: Colors.white, fontSize: 11),
                        ),
                      ),
                    ),
                  // Language badge
                  Positioned(
                    top: 6, left: 6,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 6, vertical: 2),
                      decoration: BoxDecoration(
                        color: const Color(0xFF2196F3).withOpacity(0.9),
                        borderRadius: BorderRadius.circular(4),
                      ),
                      child: Text(
                        video.languageInfo?.flagEmoji ?? '🌐',
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            Text(
              video.title,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 13,
                  fontWeight: FontWeight.w500,
                  height: 1.3),
            ),
            const SizedBox(height: 4),
            Text(
              video.channelName ?? '',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Color(0xFF6B7280), fontSize: 11),
            ),
          ],
        ),
      ),
    );
  }

  String _formatDuration(int seconds) {
    final m = seconds ~/ 60;
    final s = (seconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// AVATAR BUTTON
// ─────────────────────────────────────────────────────────────────────────────

class _AvatarButton extends StatelessWidget {
  const _AvatarButton();

  @override
  Widget build(BuildContext context) {
    final name = AuthService.displayName;
    final initial = name.isNotEmpty ? name[0].toUpperCase() : '?';
    return GestureDetector(
      onTap: () => Navigator.push(
        context,
        MaterialPageRoute(builder: (_) => const ProfilePage()),
      ),
      child: Padding(
        padding: const EdgeInsets.only(right: 12),
        child: Container(
          width: 34, height: 34,
          decoration: BoxDecoration(
            color: const Color(0xFF2196F3).withOpacity(0.2),
            shape: BoxShape.circle,
            border: Border.all(
                color: const Color(0xFF2196F3).withOpacity(0.5), width: 1.5),
          ),
          child: Center(
            child: Text(initial,
                style: const TextStyle(
                    color: Color(0xFF2196F3),
                    fontSize: 14,
                    fontWeight: FontWeight.bold)),
          ),
        ),
      ),
    );
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// SECTION HEADER
// ─────────────────────────────────────────────────────────────────────────────

class _SectionHeader extends StatelessWidget {
  final String title;
  final String? subtitle;
  final VoidCallback? onSeeAll;
  final Widget? trailing;

  const _SectionHeader({
    required this.title,
    this.subtitle,
    this.onSeeAll,
    this.trailing,
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 20, 16, 12),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title,
                    style: const TextStyle(
                        color: Colors.white,
                        fontSize: 18,
                        fontWeight: FontWeight.bold)),
                if (subtitle != null)
                  Text(subtitle!,
                      style: const TextStyle(
                          color: Color(0xFF6B7280), fontSize: 12)),
              ],
            ),
          ),
          if (trailing != null) trailing!
          else if (onSeeAll != null)
            TextButton(
              onPressed: onSeeAll,
              child: const Text('Xem tất cả',
                  style: TextStyle(color: Color(0xFF2196F3), fontSize: 13)),
            ),
        ],
      ),
    );
  }
}