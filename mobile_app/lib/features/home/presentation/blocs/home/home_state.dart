part of 'home_bloc.dart';

enum HomeTab { featured, imports }

enum ImportStatus { idle, importing, success, failure }

class HomeState extends Equatable {
  final HomeTab activeTab;

  // Featured data
  final List<Channel> featuredChannels;
  final List<Video> featuredVideos;
  final bool loadingFeatured;
  final String? featuredError;
  final bool featuredLoadedOnce;

  // Imports data
  final List<Video> importedVideos;
  final bool loadingImports;
  final String? importsError;
  final bool importsLoadedOnce;

  // Import action status
  final ImportStatus importStatus;
  final String? importMessage;
  final Video? lastImportedVideo;

  const HomeState({
    this.activeTab = HomeTab.featured,

    this.featuredChannels = const [],
    this.featuredVideos = const [],
    this.loadingFeatured = false,
    this.featuredError,
    this.featuredLoadedOnce = false,

    this.importedVideos = const [],
    this.loadingImports = false,
    this.importsError,
    this.importsLoadedOnce = false,

    this.importStatus = ImportStatus.idle,
    this.importMessage,
    this.lastImportedVideo,
  });

  HomeState copyWith({
    HomeTab? activeTab,

    List<Channel>? featuredChannels,
    List<Video>? featuredVideos,
    bool? loadingFeatured,
    String? featuredError,
    bool? featuredLoadedOnce,

    List<Video>? importedVideos,
    bool? loadingImports,
    String? importsError,
    bool? importsLoadedOnce,

    ImportStatus? importStatus,
    String? importMessage,
    Video? lastImportedVideo,
    bool clearLastImportedVideo = false,
  }) {
    return HomeState(
      activeTab: activeTab ?? this.activeTab,

      featuredChannels: featuredChannels ?? this.featuredChannels,
      featuredVideos: featuredVideos ?? this.featuredVideos,
      loadingFeatured: loadingFeatured ?? this.loadingFeatured,
      featuredError: featuredError,
      featuredLoadedOnce: featuredLoadedOnce ?? this.featuredLoadedOnce,

      importedVideos: importedVideos ?? this.importedVideos,
      loadingImports: loadingImports ?? this.loadingImports,
      importsError: importsError,
      importsLoadedOnce: importsLoadedOnce ?? this.importsLoadedOnce,

      importStatus: importStatus ?? this.importStatus,
      importMessage: importMessage,
      lastImportedVideo:
      clearLastImportedVideo ? null : (lastImportedVideo ?? this.lastImportedVideo),
    );
  }

  @override
  List<Object?> get props => [
    activeTab,

    featuredChannels,
    featuredVideos,
    loadingFeatured,
    featuredError,
    featuredLoadedOnce,

    importedVideos,
    loadingImports,
    importsError,
    importsLoadedOnce,

    importStatus,
    importMessage,
    lastImportedVideo,
  ];
}
