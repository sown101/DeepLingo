import 'dart:typed_data';

import 'package:deeplingo_app/core/errors/app_failure.dart';
import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/companion/application/companion_cubit.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/domain/companion_repository.dart';
import 'package:deeplingo_app/features/companion/presentation/companion_memory_screen.dart';
import 'package:deeplingo_app/features/companion/presentation/companion_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../speaking/speaking_fakes.dart';

const _item = '11111111-1111-1111-1111-111111111111';

Map<String, Object?> turnJson({
  String? ticket = 'signed.ticket',
  bool finished = false,
  int turn = 0,
  String? transcript,
  Map<String, Object?>? correction,
  String next = 'continue',
  bool audio = true,
}) => {
  'session_ticket': ticket,
  'expires_at': ticket == null ? null : '2026-10-12T10:00:00Z',
  'turn': turn,
  'max_turns': 20,
  'finished': finished,
  'language_code': 'en',
  'support_language_code': 'vi',
  'entry': 'video',
  'library_item_id': _item,
  'topic': "Neil's difficult summer job",
  'learner_transcript': transcript,
  'reply': 'Have you ever had a difficult job?',
  'reply_support': 'Bạn đã bao giờ có một công việc khó khăn chưa?',
  'hints': {
    'question': 'Bạn có thể kể về một công việc khó.',
    'items': [
      {'id': 'c1', 'text': 'difficult', 'meaning': 'khó khăn'},
    ],
    'frame': {'frame': 'Yes, I had a ___ job.', 'reason': "Dùng 'had'."},
    'model_sentence': 'Yes, I had a difficult job.',
  },
  'correction': correction,
  'used_items': <Object?>[],
  'next': next,
  'audio': audio ? {'mime_type': 'audio/mpeg', 'base64': 'SUQz'} : null,
  'audio_status': audio ? 'ready' : 'unavailable',
};

class FakeCompanionRepository implements CompanionRepository {
  FakeCompanionRepository(this.responses);
  final List<Object> responses;
  final starts = <(CompanionEntry, String?)>[];
  final turns = <(String, int)>[];

  Future<CompanionTurn> _next() async {
    final value = responses.removeAt(0);
    if (value is Exception || value is AppFailure) throw value;
    return decodeCompanionTurn(value);
  }

  @override
  Future<CompanionTurn> start(CompanionEntry entry, {String? libraryItemId}) {
    starts.add((entry, libraryItemId));
    return _next();
  }

  @override
  Future<CompanionTurn> turn(String sessionTicket, Uint8List pcm16) {
    turns.add((sessionTicket, pcm16.length));
    return _next();
  }

  final finished = <String>[];
  final memoryCalls = <String>[];
  CompanionMemory memory = const CompanionMemory(status: MemoryStatus.ask);

  @override
  Future<void> finish(String sessionTicket) async =>
      finished.add(sessionTicket);

  @override
  Future<CompanionMemory> loadMemory() async => memory;

  @override
  Future<CompanionMemory> setMemoryEnabled(bool enabled) async {
    memoryCalls.add('enabled=$enabled');
    return memory = CompanionMemory(
      status: enabled ? MemoryStatus.on : MemoryStatus.off,
      notes: enabled ? memory.notes : const [],
    );
  }

  @override
  Future<void> editMemoryNote(String noteId, String text) async {
    memoryCalls.add('edit=$noteId:$text');
    memory = CompanionMemory(
      status: memory.status,
      notes: [
        for (final note in memory.notes)
          note.id == noteId
              ? MemoryNote(
                  id: note.id,
                  languageCode: note.languageCode,
                  kind: note.kind,
                  text: text,
                  usageCount: note.usageCount,
                  exampleQuote: note.exampleQuote,
                )
              : note,
      ],
    );
  }

  @override
  Future<void> deleteMemoryNote(String noteId) async {
    memoryCalls.add('delete=$noteId');
    memory = CompanionMemory(
      status: memory.status,
      notes: [
        for (final note in memory.notes)
          if (note.id != noteId) note,
      ],
    );
  }

  @override
  Future<void> deleteAllMemory() async {
    memoryCalls.add('delete-all');
    memory = CompanionMemory(status: memory.status);
  }
}

class FakePlayer implements CompanionReplyPlayer {
  final played = <String>[];
  bool fail = false;

  @override
  Future<void> play(CompanionAudio audio) async {
    if (fail) throw StateError('no audio');
    played.add(audio.mimeType);
  }

  @override
  Future<void> stop() async {}

  @override
  Future<void> dispose() async {}
}

CompanionCubit cubitWith(
  FakeCompanionRepository repository, {
  FakePlayer? player,
}) => CompanionCubit(
  repository: repository,
  recorders: () => FakeRecorder(bytes: 64000),
  player: player ?? FakePlayer(),
  entry: CompanionEntry.video,
  libraryItemId: _item,
);

void main() {
  group('companion turn decoding', () {
    test('accepts the backend shape and decodes reply audio', () {
      final turn = decodeCompanionTurn(turnJson());
      expect(turn.hints.levels, 4);
      expect(turn.audio!.bytes, [0x49, 0x44, 0x33]);
      expect(turn.next, CompanionNext.continueTalk);
    });

    test('decodes looked-up dictionary words (ADR-021 G2)', () {
      expect(decodeCompanionTurn(turnJson()).lookedUp, isEmpty);
      final word = {
        'word': 'farm',
        'headword': 'farm',
        'senses': [
          {'text': 'A place where crops are grown.', 'part_of_speech': 'noun'},
        ],
        'source_name': 'Wiktionary',
        'source_license': 'CC BY-SA 4.0',
        'source_url': 'https://en.wiktionary.org/wiki/farm',
      };
      final turn = decodeCompanionTurn({
        ...turnJson(),
        'looked_up': [word],
      });
      expect(turn.lookedUp.single.senses.single.partOfSpeech, 'noun');
      expect(turn.lookedUp.single.sourceLicense, 'CC BY-SA 4.0');
      for (final broken in [
        {...word, 'senses': <Object?>[]},
        {...word, 'headword': ' '},
      ]) {
        expect(
          () => decodeCompanionTurn({
            ...turnJson(),
            'looked_up': [broken],
          }),
          throwsA(isA<UnknownFailure>()),
        );
      }
    });

    test('accepts a finished, text-only turn', () {
      final turn = decodeCompanionTurn(
        turnJson(ticket: null, finished: true, audio: false, next: 'close'),
      );
      expect(turn.finished, isTrue);
      expect(turn.audio, isNull);
    });

    test('rejects inconsistent or unsafe shapes', () {
      for (final broken in <Map<String, Object?>>[
        {...turnJson(), 'finished': true},
        turnJson(ticket: null),
        {...turnJson(), 'audio': null},
        {...turnJson(), 'audio_status': 'unavailable'},
        {
          ...turnJson(),
          'audio': {'mime_type': 'text/html', 'base64': 'SUQz'},
        },
        {...turnJson(), 'entry': 'anywhere'},
        {...turnJson(), 'next': 'grade'},
        {...turnJson(), 'turn': 21},
        {...turnJson(), 'library_item_id': '../../admin'},
        {...turnJson(), 'reply': ' '},
      ]) {
        expect(
          () => decodeCompanionTurn(broken),
          throwsA(isA<UnknownFailure>()),
        );
      }
    });
  });

  group('CompanionCubit', () {
    test('starts with the entry and plays the opening reply', () async {
      final repository = FakeCompanionRepository([turnJson()]);
      final player = FakePlayer();
      final cubit = cubitWith(repository, player: player);
      await cubit.start();
      expect(repository.starts, [(CompanionEntry.video, _item)]);
      expect(cubit.state.phase, CompanionPhase.idle);
      expect(player.played, ['audio/mpeg']);
      await cubit.close();
    });

    test('a spoken turn sends the ticket and appends the reply', () async {
      final repository = FakeCompanionRepository([
        turnJson(),
        turnJson(
          turn: 1,
          transcript: 'I like fly',
          correction: {
            'quote': 'I like fly',
            'suggestion': 'I like flying',
            'note': 'Thử lại nhé.',
          },
          next: 'retry',
          ticket: 'signed.ticket.2',
        ),
      ]);
      final cubit = cubitWith(repository);
      await cubit.start();
      cubit.nextHint();
      expect(cubit.state.hintLevel, 1);
      await cubit.startRecording();
      expect(cubit.state.phase, CompanionPhase.recording);
      await cubit.stopRecording();
      expect(repository.turns.single.$1, 'signed.ticket');
      expect(cubit.state.turns, hasLength(2));
      expect(cubit.state.latest!.correction!.suggestion, 'I like flying');
      expect(cubit.state.hintLevel, 0);
      await cubit.close();
    });

    test('a failed turn keeps the session so the learner can retry', () async {
      final repository = FakeCompanionRepository([
        turnJson(),
        const ServerFailure(
          detail: {
            'detail': {'code': 'companion_turn_unavailable'},
          },
        ),
      ]);
      final cubit = cubitWith(repository);
      await cubit.start();
      await cubit.startRecording();
      await cubit.stopRecording();
      expect(cubit.state.phase, CompanionPhase.idle);
      expect(cubit.state.message, contains('could not answer'));
      expect(cubit.state.latest!.sessionTicket, 'signed.ticket');
      await cubit.close();
    });

    test('audio failure never blocks the conversation', () async {
      final player = FakePlayer()..fail = true;
      final cubit = cubitWith(
        FakeCompanionRepository([turnJson()]),
        player: player,
      );
      await cubit.start();
      expect(cubit.state.phase, CompanionPhase.idle);
      await cubit.close();
    });

    test(
      'a start failure explains why and offers a new conversation',
      () async {
        final cubit = cubitWith(
          FakeCompanionRepository([
            const ServerFailure(
              detail: {
                'detail': {'code': 'companion_no_items'},
              },
            ),
          ]),
        );
        await cubit.start();
        expect(cubit.state.phase, CompanionPhase.failed);
        expect(
          cubit.state.message,
          contains('Watch and prepare a video first'),
        );
        await cubit.close();
      },
    );
  });

  testWidgets(
    'screen shows Vietnamese on request and opens hints one level at a time',
    (tester) async {
      final repository = FakeCompanionRepository([turnJson()]);
      await tester.pumpWidget(
        RepositoryProvider<CompanionRepository>.value(
          value: repository,
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: CompanionScreen(
              entry: CompanionEntry.video,
              libraryItemId: _item,
              recorders: () => FakeRecorder(),
              player: FakePlayer(),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Have you ever had a difficult job?'), findsOneWidget);
      expect(find.byKey(const Key('companion-support')), findsNothing);
      await tester.tap(find.text('Vietnamese'));
      await tester.pump();
      expect(
        find.text('Bạn đã bao giờ có một công việc khó khăn chưa?'),
        findsOneWidget,
      );

      expect(find.text('Bạn có thể kể về một công việc khó.'), findsNothing);
      await tester.tap(find.text('Need a hint?'));
      await tester.pump();
      expect(find.text('Bạn có thể kể về một công việc khó.'), findsOneWidget);
      for (var level = 2; level <= 4; level++) {
        await tester.tap(find.text('Another hint'));
        await tester.pump();
      }
      expect(find.text('difficult — khó khăn'), findsOneWidget);
      expect(find.text('Yes, I had a ___ job.'), findsOneWidget);
      expect(find.text('Yes, I had a difficult job.'), findsOneWidget);
      expect(find.text('Another hint'), findsNothing);
      expect(find.text('Tap to speak'), findsOneWidget);
    },
  );

  testWidgets('screen shows a looked-up word with its source', (tester) async {
    final repository = FakeCompanionRepository([
      {
        ...turnJson(),
        'looked_up': [
          {
            'word': 'farm',
            'headword': 'farm',
            'senses': [
              {
                'text': 'A place where crops are grown.',
                'part_of_speech': 'noun',
              },
            ],
            'source_name': 'Wiktionary',
            'source_license': 'CC BY-SA 4.0',
            'source_url': null,
          },
        ],
      },
    ]);
    await tester.pumpWidget(
      RepositoryProvider<CompanionRepository>.value(
        value: repository,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: CompanionScreen(
            entry: CompanionEntry.video,
            libraryItemId: _item,
            recorders: () => FakeRecorder(),
            player: FakePlayer(),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('(noun) A place where crops are grown.'), findsOneWidget);
    expect(find.text('Source: Wiktionary, CC BY-SA 4.0'), findsOneWidget);
  });

  group('companion memory (ADR-018 phase 2)', () {
    test('decodes memory and refuses notes without consent', () {
      final note = {
        'id': '22222222-2222-2222-2222-222222222222',
        'language_code': 'en',
        'kind': 'recurring_error',
        'text': 'Quên thì quá khứ',
        'example_quote': 'I work in farm',
        'usage_count': 1,
        'updated_at': null,
      };
      final memory = decodeCompanionMemory({
        'status': 'on',
        'notes': [note],
      });
      expect(memory.notes.single.kind, MemoryKind.recurringError);
      expect(decodeCompanionTurn(turnJson()).memoryStatus, MemoryStatus.off);
      expect(
        decodeCompanionTurn({...turnJson(), 'memory_status': 'ask'})
            .memoryStatus,
        MemoryStatus.ask,
      );
      for (final broken in <Map<String, Object?>>[
        {
          'status': 'off',
          'notes': [note],
        },
        {'status': 'maybe', 'notes': <Object?>[]},
        {
          'status': 'on',
          'notes': [
            {...note, 'kind': 'password'},
          ],
        },
      ]) {
        expect(
          () => decodeCompanionMemory(broken),
          throwsA(isA<UnknownFailure>()),
        );
      }
    });

    test('asks for consent once and saves the choice', () async {
      final repository = FakeCompanionRepository([
        {...turnJson(), 'memory_status': 'ask'},
      ]);
      final cubit = cubitWith(repository);
      await cubit.start();
      expect(cubit.state.asksForConsent, isTrue);
      await cubit.decideMemory(true);
      expect(repository.memoryCalls, ['enabled=true']);
      expect(cubit.state.asksForConsent, isFalse);
      await cubit.close();
    });

    test('closing finishes the session only after the learner spoke', () async {
      final quiet = FakeCompanionRepository([turnJson()]);
      final quietCubit = cubitWith(quiet);
      await quietCubit.start();
      await quietCubit.close();
      expect(quiet.finished, isEmpty);

      final spoken = FakeCompanionRepository([
        turnJson(),
        turnJson(
          turn: 1,
          transcript: 'I like flying',
          ticket: 'signed.ticket.2',
        ),
      ]);
      final cubit = cubitWith(spoken);
      await cubit.start();
      await cubit.startRecording();
      await cubit.stopRecording();
      await cubit.close();
      expect(spoken.finished, ['signed.ticket.2']);
    });
  });

  test('decodes the notes the companion read (ADR-021 G3)', () {
    final turn = decodeCompanionTurn({
      ...turnJson(),
      'memory_used': [
        {
          'id': '22222222-2222-2222-2222-222222222222',
          'kind': 'interest',
          'text': 'Thích bóng đá',
        },
      ],
    });
    expect(turn.memoryUsed.single.kind, MemoryKind.interest);
    expect(
      () => decodeCompanionTurn({
        ...turnJson(),
        'memory_used': [
          {'id': 'x', 'kind': 'interest', 'text': 'a'},
        ],
      }),
      throwsA(isA<UnknownFailure>()),
    );
  });

  testWidgets('screen lists what the companion remembers', (tester) async {
    final repository = FakeCompanionRepository([
      {
        ...turnJson(),
        'memory_used': [
          {
            'id': '22222222-2222-2222-2222-222222222222',
            'kind': 'interest',
            'text': 'Thích bóng đá',
          },
        ],
      },
    ]);
    await tester.pumpWidget(
      RepositoryProvider<CompanionRepository>.value(
        value: repository,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: CompanionScreen(
            entry: CompanionEntry.video,
            libraryItemId: _item,
            recorders: () => FakeRecorder(),
            player: FakePlayer(),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Bạn đồng hành đang nhớ 1 điều về bạn'), findsOneWidget);
    await tester.tap(find.text('Bạn đồng hành đang nhớ 1 điều về bạn'));
    await tester.pumpAndSettle();
    expect(find.text('Thích bóng đá'), findsOneWidget);
  });

  testWidgets('memory screen lets the learner correct a note', (tester) async {
    final repository = FakeCompanionRepository([])
      ..memory = const CompanionMemory(
        status: MemoryStatus.on,
        notes: [
          MemoryNote(
            id: '22222222-2222-2222-2222-222222222222',
            languageCode: 'en',
            kind: MemoryKind.interest,
            text: 'Thích bóng đá',
            usageCount: 3,
          ),
          MemoryNote(
            id: '33333333-3333-3333-3333-333333333333',
            languageCode: 'en',
            kind: MemoryKind.practisedItem,
            text: 'fly',
            usageCount: 2,
          ),
        ],
      );
    await tester.pumpWidget(
      RepositoryProvider<CompanionRepository>.value(
        value: repository,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const CompanionMemoryScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Noticed 3 times'), findsOneWidget);
    expect(
      find.byTooltip('Edit note'),
      findsOneWidget,
    ); // practised words are not editable
    await tester.tap(find.byTooltip('Edit note'));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('memory-note-field')),
      'Thích xem bóng đá',
    );
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(repository.memoryCalls, [
      'edit=22222222-2222-2222-2222-222222222222:Thích xem bóng đá',
    ]);
    expect(find.text('Thích xem bóng đá'), findsOneWidget);
  });

  testWidgets('memory screen deletes notes and turns memory off', (
    tester,
  ) async {
    final repository = FakeCompanionRepository([])
      ..memory = const CompanionMemory(
        status: MemoryStatus.on,
        notes: [
          MemoryNote(
            id: '22222222-2222-2222-2222-222222222222',
            languageCode: 'en',
            kind: MemoryKind.interest,
            text: 'Thích bóng đá',
            usageCount: 1,
          ),
        ],
      );
    await tester.pumpWidget(
      RepositoryProvider<CompanionRepository>.value(
        value: repository,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const CompanionMemoryScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Thích bóng đá'), findsOneWidget);
    await tester.tap(find.byTooltip('Delete note'));
    await tester.pumpAndSettle();
    expect(find.text('Thích bóng đá'), findsNothing);
    await tester.tap(find.byKey(const Key('companion-memory-switch')));
    await tester.pumpAndSettle();
    expect(repository.memoryCalls, [
      'delete=22222222-2222-2222-2222-222222222222',
      'enabled=false',
    ]);
  });
}
