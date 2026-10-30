import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'quick_review_fixture.dart';

class GrammarReviewFixture extends QuickReviewFixture {
  GrammarReviewFixture() {
    mode = 'grammar';
  }
  String bankHash = 'a' * 64;
  bool approved = true;
  bool failCatalog = false;
  bool failBatch = false;
  bool malformedCatalog = false;
  bool malformedGrade = false;
  bool emptyBatch = false;
  bool forceUnsupportedBank = false;
  String? conflict;
  Completer<http.Response>? answerPending;
  final attempts = <String, Map<String, dynamic>>{};
  final owners = <String, String>{};

  String get level => language == 'zh' ? 'HSK1' : 'A1';
  String get prefix => language == 'zh' ? 'zh.hsk1' : 'en.a1';
  List<Map<String, Object?>> get questions => [
    for (var n = 1; n <= 2; n++)
      {
        'id': '$prefix.test.$n',
        'grammar_key': '$prefix.test',
        'prompt': language == 'zh'
            ? '合成语法题 $n'
            : 'Synthetic grammar question $n',
        'options': [
          for (final id in ['a', 'b', 'c', 'd'])
            {'id': id, 'text': 'Option $id'},
        ],
      },
  ];
  Map<String, Object?> catalog({bool batch = false}) {
    final available = approved && (support == 'vi' || forceUnsupportedBank);
    final own = attempts.entries
        .where((e) => owners[e.key] == session.principalId)
        .length;
    return {
      'language': language,
      'support_language': support,
      'levels': available ? [level] : <String>[],
      'bank_hash': available ? bankHash : null,
      'topics': available
          ? [
              {'key': 'sentences', 'title': 'Sentence forms'},
              {'key': 'verbs', 'title': 'Verb forms'},
            ]
          : [],
      'points': available
          ? [
              {
                'key': '$prefix.test',
                'title': 'Synthetic grammar point',
                'topic_key': 'sentences',
                'correct_count': 0,
                'incorrect_count': own,
              },
              {
                'key': '$prefix.other',
                'title': 'Other grammar point',
                'topic_key': 'verbs',
                'correct_count': 2,
                'incorrect_count': 0,
              },
            ]
          : [],
      'questions': batch && available && !emptyBatch ? questions : [],
    };
  }

  http.Response grade(Map<String, dynamic> body) => response({
    'attempt_id': malformedGrade ? reviewId(123) : body['attempt_id'],
    'question_id': body['question_id'],
    'is_correct': false,
    'correct_option_id': 'b',
    'explanation': 'Stored explanation.',
  });
  @override
  Future<http.Response> respond(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    if (path == '/learner/me/grammar-review') {
      calls.add(request);
      final batch = request.url.queryParameters.containsKey('level');
      if (failCatalog || (batch && failBatch)) return response({}, 503);
      final result = catalog(batch: batch);
      if (malformedCatalog) result['bank_hash'] = 'invalid';
      return response(result);
    }
    if (path == '/learner/me/grammar-review/answers') {
      calls.add(request);
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      const selectors = {
        'question_id',
        'selected_option_id',
        'attempt_id',
        'bank_hash',
      };
      if (body.length != 4 || !body.keys.every(selectors.contains)) {
        throw StateError('Grammar answers may only contain the four selectors');
      }
      if (conflict != null) return response({'detail': conflict}, 409);
      if (body['bank_hash'] != bankHash) {
        return response({'detail': 'bank_changed_or_unavailable'}, 409);
      }
      final id = body['attempt_id'] as String;
      if (attempts[id] != null &&
          jsonEncode(attempts[id]) != jsonEncode(body)) {
        return response({'detail': 'attempt_conflict'}, 409);
      }
      attempts.putIfAbsent(id, () => body);
      owners.putIfAbsent(id, () => session.principalId!);
      if (answerPending != null) return answerPending!.future;
      if (loseAnswer) {
        loseAnswer = false;
        throw http.ClientException('Synthetic lost response');
      }
      return grade(body);
    }
    return super.respond(request);
  }
}
