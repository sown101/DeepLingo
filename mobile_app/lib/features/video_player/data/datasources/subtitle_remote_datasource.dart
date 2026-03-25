import 'dart:convert';
import 'package:http/http.dart' as http;
import '../../../../core/constants/api_constants.dart';
import '../models/subtitle_model.dart';
import '../../domain/entities/subtitle.dart';

abstract class SubtitleRemoteDataSource {
  Future<List<SubtitleModel>> getSubtitles(
      String videoId, {
        String? language,
      });

  /// On-demand: giải thích 1 câu khi user bấm "Giải thích"
  /// Backend: POST /subtitles/{subtitleId}/explain
  Future<SubtitleExplanation> explainSegment(
      String subtitleId, {
        String userLanguage,
        String sourceLanguage,
        String? userQuestion,
      });

  Future<List<SubtitleModel>> searchSubtitles(
      String videoId,
      String query, {
        String? language,
      });

  Future<Map<String, List<SubtitleModel>>> getLearningHighlights(
      String videoId);

  Future<List<Map<String, dynamic>>> getVocabularySummary(String videoId);

  Future<Map<String, dynamic>> getStatistics(String videoId);
}

class SubtitleRemoteDataSourceImpl implements SubtitleRemoteDataSource {
  final http.Client client;

  SubtitleRemoteDataSourceImpl({required this.client});

  @override
  Future<List<SubtitleModel>> getSubtitles(
      String videoId, {
        String? language,
      }) async {
    var uri = Uri.parse('${ApiConstants.baseUrl}/subtitles/$videoId');
    if (language != null) {
      uri = uri.replace(queryParameters: {'language': language});
    }
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        final List segments = data['segments'] ?? [];
        return segments
            .whereType<Map>()
            .map((j) => SubtitleModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      return [];
    } catch (_) {
      return [];
    }
  }

  /// Gọi API giải thích câu on-demand.
  /// - Nếu subtitle đã được AI phân tích (cache hit) → backend trả về ngay.
  /// - Nếu chưa → backend gọi AI → cache vào DB → trả về.
  @override
  Future<SubtitleExplanation> explainSegment(
      String subtitleId, {
        String userLanguage = 'vi',
        String sourceLanguage = 'en',
        String? userQuestion,
      }) async {
    final uri =
    Uri.parse('${ApiConstants.baseUrl}/subtitles/$subtitleId/explain');

    final body = <String, dynamic>{
      'user_language': userLanguage,
      'source_language': sourceLanguage,
      if (userQuestion != null && userQuestion.isNotEmpty)
        'user_question': userQuestion,
    };

    final response = await client.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(body),
    );

    if (response.statusCode == 200) {
      final data = jsonDecode(response.body) as Map<String, dynamic>;
      return SubtitleExplanationModel.fromJson(subtitleId, data);
    }

    throw Exception(
        'explainSegment failed: ${response.statusCode} ${response.body}');
  }

  @override
  Future<List<SubtitleModel>> searchSubtitles(
      String videoId,
      String query, {
        String? language,
      }) async {
    var uri =
    Uri.parse('${ApiConstants.baseUrl}/subtitles/$videoId/search');
    final params = <String, String>{'q': query};
    if (language != null) params['language'] = language;
    uri = uri.replace(queryParameters: params);
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final List data = jsonDecode(response.body);
        return data
            .whereType<Map>()
            .map((j) => SubtitleModel.fromJson(Map<String, dynamic>.from(j)))
            .toList();
      }
      return [];
    } catch (_) {
      return [];
    }
  }

  @override
  Future<Map<String, List<SubtitleModel>>> getLearningHighlights(
      String videoId) async {
    final uri =
    Uri.parse('${ApiConstants.baseUrl}/subtitles/$videoId/highlights');
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        final data = jsonDecode(response.body) as Map<String, dynamic>;
        List<SubtitleModel> parse(String key) =>
            ((data[key] as List?) ?? [])
                .whereType<Map>()
                .map((j) =>
                SubtitleModel.fromJson(Map<String, dynamic>.from(j)))
                .toList();
        return {
          'slang': parse('slang_segments'),
          'idioms': parse('idiom_segments'),
          'errors': parse('grammar_error_segments'),
        };
      }
    } catch (_) {}
    return {'slang': [], 'idioms': [], 'errors': []};
  }

  @override
  Future<List<Map<String, dynamic>>> getVocabularySummary(
      String videoId) async {
    final uri =
    Uri.parse('${ApiConstants.baseUrl}/subtitles/$videoId/vocabulary');
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        return (jsonDecode(response.body) as List).cast();
      }
    } catch (_) {}
    return [];
  }

  @override
  Future<Map<String, dynamic>> getStatistics(String videoId) async {
    final uri =
    Uri.parse('${ApiConstants.baseUrl}/subtitles/$videoId/statistics');
    try {
      final response = await client.get(uri);
      if (response.statusCode == 200) {
        return jsonDecode(response.body) as Map<String, dynamic>;
      }
    } catch (_) {}
    return {};
  }
}