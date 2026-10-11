import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/core/auth/session_manager.dart';
import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/features/concept/data/api_concept_repository.dart';
import 'package:deeplingo_app/features/concept/domain/concept_detail.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Session extends SessionManager {
  @override
  String? get accessToken => 'jwt';
  @override
  SessionStatus get status => SessionStatus.authenticated;
  @override
  Future<void> invalidate() async {}
  @override
  Future<void> restore() async {}
  @override
  Future<void> signOut() async {}
  @override
  Future<void> recoverPassword(String email) async {}
  @override
  Future<void> signIn({
    required String email,
    required String password,
  }) async {}
  @override
  Future<SessionSignUpOutcome> signUp({
    required String email,
    required String password,
  }) async => SessionSignUpOutcome.authenticated;
}

Map<String, Object?> _detail({
  String? explanation = 'Used for finance here.',
}) => {
  'library_item_id': 'item',
  'learning_object_id': 'lo-finance',
  'expression': 'bank',
  'occurrence_text': 'bank',
  'source_segment_text': 'The bank is beside the bank.',
  'start_codepoint': 4,
  'end_codepoint': 8,
  'learning_language_code': 'en',
  'support_language_code': 'vi',
  'contextual_meaning': 'a financial institution',
  'explanation': explanation,
};

const _sense = {
  'headword': '银行',
  'reading': 'yin2 hang2',
  'part_of_speech': null,
  'definition': 'bank',
  'source_name': 'CC-CEDICT',
  'source_url': 'https://www.mdbg.net/chinese/dictionary?page=cc-cedict',
  'license_name': 'CC BY-SA 4.0',
  'license_url': 'https://creativecommons.org/licenses/by-sa/4.0/',
};

void main() {
  test('meaning provenance defaults to unverified for older backends', () {
    final detail = decodeConcept(_detail());
    expect(detail.meaningProvenance, MeaningProvenance.unverified);
    expect(detail.dictionarySense, isNull);
  });

  test('dictionary meaning decodes its sense and licence credit', () {
    final detail = decodeConcept({
      ..._detail(),
      'meaning_provenance': 'dictionary',
      'dictionary_sense': _sense,
    });
    expect(detail.meaningProvenance, MeaningProvenance.dictionary);
    expect(detail.dictionarySense!.reading, 'yin2 hang2');
    expect(detail.dictionarySense!.partOfSpeech, isNull);
    expect(detail.dictionarySense!.sourceName, 'CC-CEDICT');
  });

  test('inconsistent or unsafe provenance is rejected', () {
    for (final broken in <Map<String, Object?>>[
      {..._detail(), 'meaning_provenance': 'dictionary'},
      {..._detail(), 'dictionary_sense': _sense},
      {..._detail(), 'meaning_provenance': 'verified_by_ai'},
      {
        ..._detail(),
        'meaning_provenance': 'dictionary',
        'dictionary_sense': {..._sense, 'source_url': 'javascript:alert(1)'},
      },
      {
        ..._detail(),
        'meaning_provenance': 'dictionary',
        'dictionary_sense': {..._sense, 'license_url': 'http://example.test/'},
      },
      {
        ..._detail(),
        'meaning_provenance': 'dictionary',
        'dictionary_sense': {..._sense, 'definition': ' '},
      },
    ]) {
      expect(() => decodeConcept(broken), throwsA(isA<UnknownFailure>()));
    }
  });

  test('typed Concept detail accepts optional explanation and exact span', () {
    final detail = decodeConcept(_detail(explanation: null));
    expect(detail.explanation, isNull);
    expect(detail.contextualMeaning, 'a financial institution');
    expect(
      detail.sourceSegmentText.runes
          .skip(detail.startCodepoint)
          .take(detail.endCodepoint - detail.startCodepoint)
          .toList(),
      'bank'.runes.toList(),
    );
  });

  for (final bad in [
    {..._detail(), 'contextual_meaning': null},
    {..._detail(), 'start_codepoint': -1},
    {..._detail(), 'end_codepoint': 999},
    {..._detail(), 'occurrence_text': 'river'},
    {..._detail(), 'explanation': ''},
    {..._detail(), 'support_language_code': null},
  ]) {
    test('malformed detail fails safely ${bad.toString()}', () {
      expect(() => decodeConcept(bad), throwsA(isA<UnknownFailure>()));
    });
  }

  test(
    'repository requests exact LearningObject path with authenticated JWT',
    () async {
      final api = ApiClient(
        baseUrl: 'https://api.test/api/v1/v3',
        session: _Session(),
        httpClient: MockClient((request) async {
          expect(request.headers['Authorization'], 'Bearer jwt');
          expect(
            request.url.path,
            '/api/v1/v3/learner/me/library/videos/item/'
            'learning-objects/lo-finance/concept',
          );
          expect(request.url.query, isEmpty);
          return http.Response(
            jsonEncode(_detail()),
            200,
            headers: {'content-type': 'application/json'},
          );
        }),
      );
      final detail = await ApiConceptRepository(api)
          .loadConceptForLearningObject('item', 'lo-finance');
      expect(detail.learningObjectId, 'lo-finance');
      api.close();
    },
  );

  test('repository rejects a mismatched response identity', () async {
    final api = ApiClient(
      baseUrl: 'https://api.test/api/v1/v3',
      session: _Session(),
      httpClient: MockClient(
        (_) async => http.Response(
          jsonEncode({..._detail(), 'learning_object_id': 'another'}),
          200,
        ),
      ),
    );
    await expectLater(
      ApiConceptRepository(api)
          .loadConceptForLearningObject('item', 'lo-finance'),
      throwsA(isA<UnknownFailure>()),
    );
    api.close();
  });
}
