import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:equatable/equatable.dart';

import '../../../domain/entities/channel.dart';
import '../../../domain/entities/video.dart';
import '../../../domain/repositories/home_repository.dart';

part 'home_event.dart';
part 'home_state.dart';

class HomeBloc extends Bloc<HomeEvent, HomeState> {
  final HomeRepository repository;

  HomeBloc({required this.repository}) : super(const HomeState()) {
    on<HomeStarted>(_onHomeStarted);
    on<HomeTabChanged>(_onTabChanged);
    on<RefreshFeatured>(_onRefreshFeatured);
    on<RefreshImports>(_onRefreshImports);
    on<ImportVideoEvent>(_onImportVideo);
    on<SearchVideosEvent>(_onSearchVideos);
  }

  Future<void> _onHomeStarted(
      HomeStarted event, Emitter<HomeState> emit) async {
    await _loadFeaturedIfNeeded(emit, force: false);
    await _loadImportsIfNeeded(emit, force: false);
  }

  Future<void> _onTabChanged(
      HomeTabChanged event, Emitter<HomeState> emit) async {
    final tab = event.index == 1 ? HomeTab.imports : HomeTab.featured;
    emit(state.copyWith(activeTab: tab));
    if (tab == HomeTab.featured) {
      await _loadFeaturedIfNeeded(emit, force: false);
    } else {
      await _loadImportsIfNeeded(emit, force: false);
    }
  }

  Future<void> _onRefreshFeatured(
      RefreshFeatured event, Emitter<HomeState> emit) async {
    await _loadFeaturedIfNeeded(emit, force: true);
  }

  Future<void> _onRefreshImports(
      RefreshImports event, Emitter<HomeState> emit) async {
    await _loadImportsIfNeeded(emit, force: true);
  }

  Future<void> _loadFeaturedIfNeeded(Emitter<HomeState> emit,
      {required bool force}) async {
    if (!force && state.featuredLoadedOnce) return;

    emit(state.copyWith(loadingFeatured: true, featuredError: null));

    final channelsResult = await repository.getFeaturedChannels();
    if (emit.isDone) return;

    if (channelsResult.isLeft()) {
      emit(state.copyWith(
        loadingFeatured: false,
        featuredError: 'Không tải được danh sách kênh',
      ));
      return;
    }

    final channels = channelsResult.getOrElse(() => const []);
    final videosResult = await repository.getFeaturedVideos();
    if (emit.isDone) return;

    if (videosResult.isLeft()) {
      emit(state.copyWith(
        loadingFeatured: false,
        featuredChannels: channels,
        featuredError: 'Không tải được danh sách video nổi bật',
      ));
      return;
    }

    emit(state.copyWith(
      featuredChannels: channels,
      featuredVideos: videosResult.getOrElse(() => const []),
      loadingFeatured: false,
      featuredLoadedOnce: true,
      featuredError: null,
    ));
  }

  Future<void> _loadImportsIfNeeded(Emitter<HomeState> emit,
      {required bool force}) async {
    if (!force && state.importsLoadedOnce) return;

    emit(state.copyWith(loadingImports: true, importsError: null));

    final result = await repository.getMyImportedVideos();
    if (emit.isDone) return;

    if (result.isLeft()) {
      emit(state.copyWith(
        loadingImports: false,
        importsError: 'Không tải được danh sách video đã import',
      ));
      return;
    }

    emit(state.copyWith(
      importedVideos: result.getOrElse(() => const []),
      loadingImports: false,
      importsLoadedOnce: true,
      importsError: null,
    ));
  }

  Future<void> _onImportVideo(
      ImportVideoEvent event, Emitter<HomeState> emit) async {

    emit(state.copyWith(
      importStatus: ImportStatus.importing,
      importMessage: 'Đang import video...',
      clearLastImportedVideo: true,
    ));

    // Truyền userLanguage vào repository để backend biết dịch sang ngôn ngữ nào
    final result =
    await repository.importVideo(event.url, userLanguage: event.userLanguage);
    if (emit.isDone) return;

    await result.fold(
          (failure) async {
        emit(state.copyWith(
          importStatus: ImportStatus.failure,
          importMessage: 'Không thể import video. Kiểm tra link!',
        ));
      },
          (video) async {
        emit(state.copyWith(
          importStatus: ImportStatus.success,
          importMessage: 'Import thành công!',
          lastImportedVideo: video,
        ));
        await _loadImportsIfNeeded(emit, force: true);
        emit(state.copyWith(activeTab: HomeTab.imports));
      },
    );

    // Reset về idle để tránh listener bắn lại khi rebuild
    emit(state.copyWith(importStatus: ImportStatus.idle, importMessage: null));
  }

  Future<void> _onSearchVideos(
      SearchVideosEvent event, Emitter<HomeState> emit) async {
    // TODO: Implement search
  }
}