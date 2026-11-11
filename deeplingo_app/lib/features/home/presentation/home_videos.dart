import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router.dart';
import '../../../core/cache/revalidate_when_visible.dart';
import '../../../core/l10n/review_strings.dart';
import '../../../design_system/components/app_buttons.dart';
import '../../../design_system/components/app_text_field.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';
import '../../library/application/library_bloc.dart';
import '../../library/domain/library_repository.dart';
import '../../library/presentation/widgets/library_video_card.dart';

/// Home owns the video list and import form, using the existing polling and retry pipeline.
class HomeVideos extends StatefulWidget {
  const HomeVideos({
    required this.repository,
    this.refreshRevision = 0,
    super.key,
  });
  final LibraryRepository repository;
  final int refreshRevision;

  @override
  State<HomeVideos> createState() => _HomeVideosState();
}

class _HomeVideosState extends State<HomeVideos> with RevalidateWhenVisible {
  late final LibraryBloc _bloc;
  final _url = TextEditingController();
  String? _error;
  String? _submittedUrl;

  @override
  void initState() {
    super.initState();
    _bloc = LibraryBloc(repository: widget.repository)
      ..add(const LibraryStarted());
  }

  @override
  void revalidate() => _bloc.add(const LibraryRefreshed());

  @override
  void didUpdateWidget(HomeVideos oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.refreshRevision != widget.refreshRevision) revalidate();
  }

  void _submit() {
    if (_bloc.state.isImporting) return;
    final value = _url.text.trim();
    final uri = Uri.tryParse(value);
    if (value.length > 2048 ||
        uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        ![
          'youtube.com',
          'www.youtube.com',
          'm.youtube.com',
          'youtu.be',
        ].contains(uri.host.toLowerCase())) {
      setState(() => _error = 'That link is not a valid YouTube URL.');
      return;
    }
    setState(() => _error = null);
    _submittedUrl = value;
    _bloc.add(LibraryVideoImportRequested(value));
  }

  @override
  void dispose() {
    _bloc.close();
    _url.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ReviewStrings.of(context);
    return BlocConsumer<LibraryBloc, LibraryState>(
      bloc: _bloc,
      listenWhen: (previous, current) =>
          previous.isImporting && !current.isImporting,
      listener: (_, state) {
        if (state.actionFailure == null && _url.text.trim() == _submittedUrl) {
          _url.clear();
        }
      },
      builder: (context, state) => Column(
        key: const Key('home-videos'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(s.t('Your videos'), style: AppTypography.headlineSmall),
          const SizedBox(height: AppSpacing.sm),
          AppTextField(
            key: const Key('home-video-url'),
            controller: _url,
            label: s.t('Paste a YouTube link'),
            keyboardType: TextInputType.url,
            textInputAction: TextInputAction.done,
            autocorrect: false,
            errorText: _error == null ? null : s.t(_error!),
            onChanged: (_) {
              if (_error != null) setState(() => _error = null);
            },
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.sm),
          AppPrimaryButton(
            key: const Key('home-video-add'),
            label: s.t(state.isImporting ? 'Adding…' : 'Add'),
            isLoading: state.isImporting,
            onPressed: state.isImporting ? null : _submit,
          ),
          if (state.actionFailure != null) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(s.t('The video could not be imported. Please try again.')),
          ],
          if (state.status == LibraryLoadStatus.failure) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(s.t('Your videos could not be loaded.')),
            AppTextButton(label: s.t('Retry'), onPressed: revalidate),
          ],
          if (state.status == LibraryLoadStatus.loading && state.items.isEmpty)
            Padding(padding: AppSpacing.insetMd, child: Text(s.t('Loading…'))),
          if (state.status == LibraryLoadStatus.loaded && state.items.isEmpty)
            Padding(
              padding: AppSpacing.insetMd,
              child: Text(
                s.t('Paste a YouTube link to start learning from it.'),
              ),
            ),
          for (final video in state.items) ...[
            const SizedBox(height: AppSpacing.md),
            LibraryVideoCard(
              video: video,
              onOpen: () =>
                  context.push(AppRoutes.libraryWatchPath(video.libraryItemId)),
              onRetry: () =>
                  _bloc.add(LibraryVideoRetryRequested(video.libraryItemId)),
              isRetrying: state.retryingItemIds.contains(video.libraryItemId),
            ),
          ],
        ],
      ),
    );
  }
}
