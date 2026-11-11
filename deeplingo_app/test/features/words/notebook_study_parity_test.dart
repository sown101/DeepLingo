import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/features/words/data/api_notebooks_repository.dart';
import 'package:deeplingo_app/features/words/domain/notebooks.dart';
import 'package:deeplingo_app/features/words/presentation/notebook_study_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';

import '../../core/api_client_test.dart' show FakeSession;

const _first = '00000000-0000-0000-0000-000000000001';
const _second = '00000000-0000-0000-0000-000000000002';
const _notebook = '00000000-0000-0000-0000-000000000003';

class _Repository extends ApiNotebooksRepository {
  _Repository()
    : super(
        ApiClient(
          baseUrl: 'https://test.invalid',
          session: FakeSession(),
          httpClient: MockClient(
            (_) => throw StateError('Unexpected HTTP request'),
          ),
        ),
      );
  final memory = <(String, String)>[];
  final usage = <(String, String)>[];

  @override
  Future<NotebookDetail> detail(String id) async => NotebookDetail.fromJson({
    'id': id,
    'language_code': 'en',
    'name': 'Fixture',
    'word_count': 2,
    'waiting_count': 0,
    'waiting': [],
    'words': [
      {
        'concept_id': _first,
        'text': 'cat',
        'gloss': 'feline',
        'rung': 0,
        'status': 'active',
      },
      {
        'concept_id': _second,
        'text': 'dog',
        'gloss': 'canine',
        'rung': 0,
        'status': 'active',
      },
    ],
  });

  @override
  Future<void> rateMemory(String concept, String rating) async =>
      memory.add((concept, rating));

  @override
  Future<void> rateUsage(String concept, String rating) async =>
      usage.add((concept, rating));
}

void main() {
  testWidgets(
    'flashcards keep personal usage separate and only send the final memory rating',
    (tester) async {
      final repository = _Repository();
      await tester.pumpWidget(
        RepositoryProvider<ApiNotebooksRepository>.value(
          value: repository,
          child: const MaterialApp(
            home: NotebookStudyScreen(
              id: _notebook,
              mode: NotebookStudyMode.flashcards,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Show the answer'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('On my own'));
      await tester.pumpAndSettle();
      expect(repository.usage, [(_first, 'on_my_own')]);
      expect(repository.memory, isEmpty);
      await tester.tap(find.text('Remembered'));
      await tester.pumpAndSettle();
      expect(find.text('dog'), findsOneWidget);
      expect(repository.memory, isEmpty);
      await tester.tap(find.text('Back'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Unsure'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Remembered'));
      await tester.pumpAndSettle();
      expect(repository.memory, [(_first, 'unsure'), (_second, 'remembered')]);
    },
  );
}
