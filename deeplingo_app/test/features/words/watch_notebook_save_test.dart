import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/features/words/data/api_notebooks_repository.dart';
import 'package:deeplingo_app/features/words/data/api_words_repository.dart';
import 'package:deeplingo_app/features/words/domain/words.dart';
import 'package:deeplingo_app/features/words/presentation/word_actions.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../../core/api_client_test.dart' show FakeSession;

const _selected = '00000000-0000-0000-0000-000000000001';
const _unselected = '00000000-0000-0000-0000-000000000002';
const _word = '00000000-0000-0000-0000-000000000003';

void main() {
  testWidgets('saving a looked-up phrase adds it only to the chosen notebook', (
    tester,
  ) async {
    final writes = <(String, String)>[];
    final api = ApiClient(
      baseUrl: 'https://test.invalid',
      session: FakeSession(),
      httpClient: MockClient((request) async {
        final path = request.url.path;
        if (request.method == 'GET' && path.endsWith('/lists')) {
          expect(request.url.queryParameters['language_code'], 'en');
          return http.Response(
            jsonEncode([
              for (final (id, name) in [
                (_selected, 'Travel'),
                (_unselected, 'Work'),
              ])
                {
                  'id': id,
                  'name': name,
                  'language_code': 'en',
                  'word_count': 0,
                  'waiting_count': 0,
                },
            ]),
            200,
          );
        }
        writes.add((request.method, path));
        if (request.method == 'POST' && path.endsWith('/words')) {
          expect(jsonDecode(request.body)['sense_id'], 'fixture:sense');
          return http.Response(
            jsonEncode({
              'concept_id': _word,
              'language_code': 'en',
              'text': 'give up',
              'kind': 'phrase',
              'list': 'saved',
              'saved': true,
            }),
            200,
          );
        }
        return http.Response('', 204);
      }),
    );
    await tester.pumpWidget(
      MultiRepositoryProvider(
        providers: [
          RepositoryProvider<WordsRepository>.value(
            value: ApiWordsRepository(api),
          ),
          RepositoryProvider<ApiNotebooksRepository>.value(
            value: ApiNotebooksRepository(api),
          ),
        ],
        child: const MaterialApp(
          home: Scaffold(
            body: WordActions(
              notebookLanguage: 'en',
              notebookPicker: true,
              request: SaveFromLookup(
                libraryItemId: _selected,
                segmentId: _unselected,
                start: 0,
                end: 7,
                senseId: 'fixture:sense',
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save word to notebook'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Travel'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Done'));
    await tester.pumpAndSettle();
    expect(writes, [
      ('POST', '/learner/me/words'),
      ('PUT', '/learner/me/lists/$_selected/words/$_word'),
    ]);
    expect(find.text('Also added to 1 notebooks.'), findsOneWidget);
  });
}
