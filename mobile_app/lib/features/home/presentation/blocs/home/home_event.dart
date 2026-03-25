part of 'home_bloc.dart';

abstract class HomeEvent extends Equatable {
  const HomeEvent();

  @override
  List<Object?> get props => [];
}

class HomeStarted extends HomeEvent {
  const HomeStarted();
}

class HomeTabChanged extends HomeEvent {
  final int index; // 0 = Featured, 1 = My Imports
  const HomeTabChanged(this.index);

  @override
  List<Object?> get props => [index];
}

class RefreshFeatured extends HomeEvent {
  const RefreshFeatured();
}

class RefreshImports extends HomeEvent {
  const RefreshImports();
}

class ImportVideoEvent extends HomeEvent {
  final String url;

  /// Ngôn ngữ mẹ đẻ của user – dùng để dịch subtitle khi import.
  /// Backend sẽ tìm caption track sẵn có, hoặc AI dịch batch.
  final String userLanguage;

  const ImportVideoEvent(this.url, {this.userLanguage = 'vi'});

  @override
  List<Object?> get props => [url, userLanguage];
}

class SearchVideosEvent extends HomeEvent {
  final String query;
  const SearchVideosEvent(this.query);

  @override
  List<Object?> get props => [query];
}