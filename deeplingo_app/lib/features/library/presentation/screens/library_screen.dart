import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router.dart';
import '../../../../core/cache/revalidate_when_visible.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../design_system/components/app_banner.dart';
import '../../../../design_system/components/app_entrance.dart';
import '../../../../design_system/components/app_bottom_sheet.dart';
import '../../../../design_system/components/app_buttons.dart';
import '../../../../design_system/components/app_card.dart';
import '../../../../design_system/components/app_empty_state.dart';
import '../../../../design_system/components/app_error_state.dart';
import '../../../../design_system/components/app_skeleton.dart';
import '../../../../design_system/theme/app_theme_extension.dart';
import '../../../../design_system/tokens/app_spacing.dart';
import '../../../../design_system/tokens/app_typography.dart';
import '../../application/library_bloc.dart';
import '../../domain/library_repository.dart';
import '../widgets/add_youtube_video_sheet.dart';
import '../widgets/library_video_card.dart';
import '../../../../design_system/components/app_tab_bar.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({super.key});

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}

class _LibraryScreenState extends State<LibraryScreen>
    with RevalidateWhenVisible {
  late final LibraryBloc _bloc;

  @override
  void revalidate() => _bloc.add(const LibraryRefreshed());

  @override
  void initState() {
    super.initState();
    _bloc = LibraryBloc(repository: context.read<LibraryRepository>())
      ..add(const LibraryStarted());
  }

  @override
  void dispose() {
    _bloc.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      BlocProvider<LibraryBloc>.value(value: _bloc, child: const LibraryView());
}

class LibraryView extends StatelessWidget {
  const LibraryView({super.key});

  void _showImport(BuildContext context) {
    final bloc = context.read<LibraryBloc>();
    AppBottomSheet.show<void>(
      context: context,
      title: 'Add a YouTube video',
      child: AddYouTubeVideoSheet(
        onSubmit: (url) => bloc.add(LibraryVideoImportRequested(url)),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(
        title: const Text('Library'),
        actions: [
          AppIconButton(
            icon: Icons.add_rounded,
            tooltip: 'Add video',
            onPressed: () => _showImport(context),
          ),
          const SizedBox(width: AppSpacing.sm),
        ],
      ),
      body: SafeArea(
        bottom: false,
        child: BlocBuilder<LibraryBloc, LibraryState>(
          builder: (context, state) {
            if (state.status == LibraryLoadStatus.loading &&
                state.items.isEmpty) {
              return const _LibrarySkeleton();
            }
            if (state.status == LibraryLoadStatus.failure &&
                state.items.isEmpty) {
              return AppErrorState(
                failure: state.failure!,
                onRetry: () =>
                    context.read<LibraryBloc>().add(const LibraryStarted()),
              );
            }
            if (state.items.isEmpty && !state.isImporting) {
              return AppEmptyState(
                title: 'No videos yet',
                message: 'Add a YouTube video to start building your learning Library.',
                icon: Icons.video_library_outlined,
                actionLabel: 'Add a YouTube video',
                onAction: () => _showImport(context),
              );
            }
            return RefreshIndicator(
              onRefresh: () async {
                final bloc = context.read<LibraryBloc>();
                bloc.add(const LibraryRefreshed());
                await bloc.stream.firstWhere((next) => !next.isRefreshing);
              },
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Your videos',
                              style: AppTypography.headlineSmall.copyWith(
                                color: theme.textPrimary,
                              ),
                            ),
                            Text(
                              'Learn from videos you choose.',
                              style: AppTypography.bodySmall.copyWith(
                                color: theme.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      AppSecondaryButton(
                        label: 'Add video',
                        icon: Icons.add_rounded,
                        fullWidth: false,
                        onPressed: state.isImporting
                            ? null
                            : () => _showImport(context),
                      ),
                    ],
                  ),
                  if (state.isImporting) ...[
                    const SizedBox(height: AppSpacing.base),
                    const AppBanner(
                      title: 'Adding your video',
                      message: 'Checking the link now. You can keep using your Library.',
                    ),
                  ],
                  if (state.actionFailure case final failure?) ...[
                    const SizedBox(height: AppSpacing.base),
                    _ActionFailureBanner(failure: failure),
                  ],
                  const SizedBox(height: AppSpacing.lg),
                  for (final (index, item) in state.items.indexed) ...[
                    AppEntrance(
                      index: index,
                      child: LibraryVideoCard(
                        video: item,
                        isRetrying: state.retryingItemIds.contains(
                          item.libraryItemId,
                        ),
                        onRetry: () => context.read<LibraryBloc>().add(
                          LibraryVideoRetryRequested(item.libraryItemId),
                        ),
                        onOpen: () => context.push(
                          AppRoutes.libraryVideoPath(item.libraryItemId),
                        ),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                  ],
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}

/// O12: why an import was refused for budget or rate reasons (server error codes), else null.
(String title, String message, IconData icon)? importLimitPresentation(
  AppFailure failure,
) {
  final detail = failure.detail;
  final nested = detail is Map ? detail['detail'] : null;
  final code = nested is Map
      ? nested['code']
      : (detail is Map ? detail['code'] : null);
  return switch (code) {
    'new_video_budget_exhausted' => (
      'Import limit reached',
      'You have reached the limit for importing new videos for now. '
          'Videos that are already prepared do not count. Please try again later.',
      Icons.hourglass_bottom_rounded,
    ),
    'import_rate_limited' => (
      'Slow down a little',
      'Too many import requests. Please wait a moment and try again.',
      Icons.speed_rounded,
    ),
    _ => null,
  };
}

class _ActionFailureBanner extends StatelessWidget {
  const _ActionFailureBanner({required this.failure});

  final AppFailure failure;

  @override
  Widget build(BuildContext context) {
    final presentation =
        importLimitPresentation(failure) ?? FailurePresenter.present(failure);
    return AppBanner(
      title: presentation.$1,
      message: presentation.$2,
      severity: AppBannerSeverity.error,
      onDismiss: () => context.read<LibraryBloc>().add(
        const LibraryActionFailureDismissed(),
      ),
    );
  }
}

class _LibrarySkeleton extends StatelessWidget {
  const _LibrarySkeleton();

  @override
  Widget build(BuildContext context) => ListView(
    padding: tabBarScrollPadding(context, AppSpacing.screenPadding),
    children: [
      const AppSkeleton(width: 150, height: 26),
      const SizedBox(height: AppSpacing.sm),
      const AppSkeleton(width: 220, height: 16),
      const SizedBox(height: AppSpacing.xl),
      for (var index = 0; index < 3; index++) ...[
        const AppCard(
          child: Row(
            children: [
              AppSkeleton(width: 112, height: 72),
              SizedBox(width: AppSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    AppSkeleton(height: 18),
                    SizedBox(height: AppSpacing.sm),
                    AppSkeleton(width: 120, height: 14),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.md),
      ],
    ],
  );
}
