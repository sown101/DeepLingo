import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'app_locale_fixture.dart';
import 'quick_review_fixture.dart';

class NotebooksProfileFixture extends AppLocaleFixture {
  final exportMarker = "fixture-${DateTime.now().microsecondsSinceEpoch}";
  bool failProfileReadAfterSave = false, profileSaved = false;
  String? createErrorCode;
  String? level = 'A2';
  String consent = 'ask';
  String wordStatus = 'active';
  bool failImport = false,
      failApply = false,
      failDelete = false,
      failSettings = false;
  Completer<http.Response>? delayedConsent, delayedExport;
  int imported = 0;
  bool importFull = false;
  bool requireLevelAck = false;
  final groups = <Map<String, Object?>>[];
  final signals = <Map<String, Object?>>[
    {
      'id': reviewId(801),
      'language_code': 'en',
      'kind': 'topic',
      'code': 'travel',
      'usage_count': 2,
    },
    {
      'id': reviewId(802),
      'language_code': 'en',
      'kind': 'error_type',
      'code': 'verb_tense',
      'usage_count': 2,
    },
  ];
  List<Map<String, Object?>>? proposal;
  bool waiting = true, member = true;
  Map<String, Object?> get summary => {
    'id': reviewId(700),
    'language_code': language,
    'name': 'Travel',
    'description': null,
    'word_count': member ? 1 : 0,
    'waiting_count': waiting ? 2 : 0,
  };
  Map<String, Object?> get listWord => {
    'concept_id': reviewId(20),
    'text': 'tea',
    'gloss': 'trà',
    'status': wordStatus,
    'rung': 3,
    'level_label': 'A2',
    'above_level': false,
  };
  List<http.Request> requests(String method, String suffix) => calls
      .where((r) => r.method == method && r.url.path.endsWith(suffix))
      .toList();
  @override
  Future<http.Response> respond(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1/v3', '');
    final body = request.body.isEmpty
        ? <String, dynamic>{}
        : jsonDecode(request.body) as Map<String, dynamic>;
    Object? result;
    calls.add(request);
    if (path == '/learner/me/language-profile') {
      if (request.method == 'GET' && failProfileReadAfterSave && profileSaved) {
        return response({'detail': 'fixture read failure'}, 503);
      }
      if (request.method == 'PUT') {
        profileSaved = true;
        language = body['learning_language'] as String;
        support = body['support_language'] as String;
        level = body.containsKey('declared_level')
            ? (body['declared_level'] == ''
                  ? null
                  : body['declared_level'] as String)
            : null;
      }
      result = {
        'learning_language': language,
        'support_language': support,
        'declared_level': level,
        'is_complete': true,
      };
    } else if (path == '/learner/me/initialize') {
      result = {'user_id': reviewId(999), 'profile_status': 'reused'};
    } else if (path == '/learner/me/agent/consent') {
      if (request.method == 'GET' && delayedConsent != null) {
        return delayedConsent!.future;
      }
      if (failSettings) return response({'detail': 'unavailable'}, 503);
      if (request.method == 'PUT') {
        consent = body['granted'] == true ? 'granted' : 'revoked';
      }
      result = {'status': consent, 'decided_at': null};
    } else if (path.startsWith('/learner/me/agent/signals')) {
      if (request.method == 'DELETE') {
        path.endsWith('/signals')
            ? signals.clear()
            : signals.removeWhere((s) => s['id'] == path.split('/').last);
        return http.Response('', 204);
      }
      result = {'signals': List.of(signals)};
    } else if (path == '/learner/me/export') {
      if (delayedExport != null) return delayedExport!.future;
      result = {
        'format': 'deeplingo-learner-export-v1',
        'fixture_export_marker': exportMarker,
        'signals': List.of(signals),
        'consent': consent,
      };
    } else if (path == '/learner/me/account/delete') {
      if (failDelete) {
        failDelete = false;
        return response({
          'detail': {'code': 'account_deletion_unavailable'},
        }, 503);
      }
      return http.Response('', 204);
    } else if (path == '/learner/me/dictionary/search') {
      result = [
        {
          'entry_id': reviewId(720),
          'headword': 'tea',
          'level': 'B2',
          'senses': [
            {'sense_id': 'sense-tea', 'text': 'A drink.', 'meaning': 'trà'},
          ],
        },
      ];
    } else if (path == '/learner/me/words') {
      if (request.method == 'POST' &&
          requireLevelAck &&
          body['acknowledge_above_level'] != true) {
        return response({
          'detail': {
            'code': 'above_level',
            'level': 'B2',
            'declared_level': 'A2',
          },
        }, 409);
      }
      final word = {
        ...listWord,
        'language_code': language,
        'kind': 'word',
        'list': 'saved',
        'saved': true,
        'explicit': true,
      };
      result = request.method == 'POST'
          ? word
          : {
              'words': [word],
            };
    } else if (path.endsWith('/words/${reviewId(20)}/status')) {
      wordStatus = body['status'] as String;
      result = {
        ...listWord,
        'language_code': language,
        'kind': 'word',
        'list': 'saved',
        'saved': true,
      };
    } else if (path == '/learner/me/lists/topic-proposals') {
      result = {
        'groups':
            proposal ??
            [
              {
                'name': 'Food',
                'concept_ids': [reviewId(20)],
              },
              {
                'name': 'Travel',
                'concept_ids': [reviewId(20)],
              },
            ],
      };
    } else if (path == '/learner/me/lists/apply-topic-proposal') {
      if (failApply) {
        failApply = false;
        throw http.ClientException('Lost fixture response');
      }
      result = {
        'group_id': reviewId(700),
        'name': body['name'],
        'added_count': 1,
      };
    } else if (path == '/learner/me/lists') {
      if (request.method == 'POST' && createErrorCode != null) {
        return response({
          'detail': {'code': createErrorCode},
        }, 409);
      }
      if (request.method == 'POST') {
        groups.add({...summary, 'name': body['name']});
      }
      result = request.method == 'POST' ? groups.last : [summary, ...groups];
    } else if (path == '/learner/me/lists/${reviewId(700)}') {
      if (request.method == 'DELETE') return http.Response('', 204);
      result = {
        ...summary,
        'words': member ? [listWord] : [],
        'waiting': waiting
            ? [
                {
                  'id': reviewId(710),
                  'text': 'bank',
                  'gloss': null,
                  'resolution': 'ambiguous',
                  'candidates': [
                    {
                      'entry_id': reviewId(720),
                      'sense_id': 'sense-bank',
                      'headword': 'bank',
                      'text': 'A financial institution.',
                      'part_of_speech': 'noun',
                    },
                  ],
                },
                {
                  'id': reviewId(711),
                  'text': 'unresolved',
                  'gloss': 'my note',
                  'resolution': 'unresolved',
                  'candidates': [],
                },
              ]
            : [],
      };
    } else if (path.endsWith('/import')) {
      if (failImport) {
        failImport = false;
        return response({'detail': 'fixture failure'}, 503);
      }
      final count = (body['text'] as String).split('\n').length;
      imported += count;
      result = {
        'matched': count,
        'ambiguous': 0,
        'unresolved': 0,
        'already_in_list': 0,
        'duplicates': 0,
        'too_long': 0,
        'over_limit': 0,
        'above_level': 0,
        'list_full': importFull,
      };
    } else if (path.contains('/lists/') && path.contains('/lines/')) {
      waiting = false;
      if (request.method == 'DELETE') return http.Response('', 204);
      result = listWord;
    } else if (path.contains('/lists/') && path.contains('/words/')) {
      member = false;
      return http.Response('', 204);
    } else {
      calls.removeLast();
      return super.respond(request);
    }
    return response(result);
  }
}
