import 'dart:convert';
import 'package:http/http.dart' as http;
import '../../../../core/constants/api_constants.dart';
import '../../../../core/errors/exceptions.dart';
import '../models/channel_model.dart';
import '../models/video_model.dart';
import 'home_remote_datasource.dart';

class HomeRemoteDataSourceImpl implements HomeRemoteDataSource {
  final http.Client client;

  HomeRemoteDataSourceImpl({required this.client});

  @override
  Future<List<ChannelModel>> getFeaturedChannels() async {
    final uri = Uri.parse('${ApiConstants.baseUrl}/channels/featured');
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        final List list = data['channels'] ?? [];
        return list
            .whereType<Map>()
            .map((j) => ChannelModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      throw ServerException();
    } catch (e) {
      throw ServerException();
    }
  }

  @override
  Future<List<VideoModel>> getFeaturedVideos({
    String? category,
    String? language,
  }) async {
    var uri = Uri.parse('${ApiConstants.baseUrl}/videos/featured');
    final params = <String, String>{};
    if (category != null) params['category'] = category;
    if (language != null) params['language'] = language;
    if (params.isNotEmpty) uri = uri.replace(queryParameters: params);

    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final dynamic data = jsonDecode(response.body);
        final List list = data is List
            ? data
            : (data is Map ? data['videos'] ?? [] : []);
        return list
            .whereType<Map>()
            .map((j) => VideoModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      throw ServerException();
    } catch (e) {
      throw ServerException();
    }
  }

  @override
  Future<List<VideoModel>> getMyImportedVideos() async {
    final uri = Uri.parse('${ApiConstants.baseUrl}/videos')
        .replace(queryParameters: {'source_type': 'user_import'});
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final dynamic data = jsonDecode(response.body);
        final List list = data is List
            ? data
            : (data is Map ? data['videos'] ?? [] : []);
        return list
            .whereType<Map>()
            .map((j) => VideoModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      throw ServerException();
    } catch (e) {
      throw ServerException();
    }
  }

  /// Backend nhận:
  ///   { "url": "...", "user_language": "vi" }
  ///
  /// KHÔNG dùng target_languages list nữa – backend mới chỉ dịch sang
  /// 1 ngôn ngữ của user, không generate nhiều ngôn ngữ cùng lúc.
  @override
  Future<VideoModel> importVideo(
      String url, {
        String userLanguage = 'vi',
      }) async {
    final uri = Uri.parse('${ApiConstants.baseUrl}/videos/import');
    try {
      final response = await client.post(
        uri,
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'url': url,
          'user_language': userLanguage,   // ← String, bukan List
        }),
      );
      if (response.statusCode == 200) {
        return VideoModel.fromJson(
            jsonDecode(response.body) as Map<String, dynamic>);
      }
      throw ServerException();
    } catch (e) {
      throw ServerException();
    }
  }

  @override
  Future<List<VideoModel>> searchVideos(String query) async {
    final uri = Uri.parse('${ApiConstants.baseUrl}/videos/search')
        .replace(queryParameters: {'q': query});
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final List data = jsonDecode(response.body);
        return data
            .whereType<Map>()
            .map((j) => VideoModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      throw ServerException();
    } catch (e) {
      throw ServerException();
    }
  }
}