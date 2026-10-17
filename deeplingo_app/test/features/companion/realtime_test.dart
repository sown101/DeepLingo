import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:deeplingo_app/design_system/theme/app_theme.dart';
import 'package:deeplingo_app/features/companion/application/realtime_cubit.dart';
import 'package:deeplingo_app/features/companion/data/realtime_channel.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/domain/realtime_models.dart';
import 'package:deeplingo_app/features/companion/presentation/realtime_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';

import '../speaking/speaking_fakes.dart';

class FakeChannel implements RealtimeChannel {
  final StreamController<Object> incoming = StreamController<Object>();
  final List<Object> sent = [];
  bool closed = false;

  @override
  Stream<Object> get messages => incoming.stream;

  @override
  int? get closeCode => null;

  @override
  void sendText(String text) => sent.add(text);

  @override
  void sendBytes(Uint8List bytes) => sent.add(bytes);

  @override
  Future<void> close() async {
    closed = true;
    await incoming.close();
  }

  void receive(Map<String, Object?> event) => incoming.add(jsonEncode(event));

  List<Map<String, Object?>> get json => [
    for (final item in sent)
      if (item is String) jsonDecode(item) as Map<String, Object?>,
  ];
}

class FakePcmPlayer implements PcmStreamPlayer {
  final List<int> rates = [];
  int flushes = 0;
  int turnEnds = 0;

  @override
  void add(Uint8List pcm16, int sampleRate) => rates.add(sampleRate);

  @override
  void endOfTurn() => turnEnds++;

  @override
  Future<void> flush() async => flushes++;

  @override
  Future<void> dispose() async {}
}

RealtimeCubit buildCubit(
  FakeChannel channel,
  FakePcmPlayer player, {
  FakeRecorder? recorder,
  String? token = 'a.b.c',
  CompanionEntry entry = CompanionEntry.home,
  String? libraryItemId,
  List<Uri>? uris,
}) => RealtimeCubit(
  uri: realtimeUri(Uri.parse('https://api.example.com/api/v1/v3')),
  accessToken: () async => token,
  connect: (uri) async {
    uris?.add(uri);
    return channel;
  },
  recorders: () => recorder ?? FakeRecorder(),
  player: player,
  entry: entry,
  libraryItemId: libraryItemId,
);

void main() {
  group('realtime event parsing', () {
    test('accepts the backend events and drops malformed or unknown ones', () {
      expect(
        parseRealtimeEvent(
          jsonEncode({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'}),
        ),
        isA<RealtimeReady>(),
      );
      expect(
        (parseRealtimeEvent(
                  jsonEncode({'type': 'audio_format', 'sample_rate': 24000}),
                )!
                as RealtimeAudioFormat)
            .sampleRate,
        24000,
      );
      final hint =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'hint',
                  'frame': 'I like ___.',
                  'items': [
                    {'id': 'c1', 'text': 'tea', 'meaning': 'trà'},
                    {'id': '', 'text': 'bad'},
                  ],
                }),
              )!
              as RealtimeHint;
      expect(hint.hints.items.single.text, 'tea');
      final lookup =
          parseRealtimeEvent(
                jsonEncode({
                  'type': 'looked_up',
                  'word': 'farm',
                  'entries': [
                    {
                      'headword': 'farm',
                      'senses': [
                        {'text': 'A place for crops.'},
                      ],
                    },
                    {'headword': 'broken', 'senses': <Object>[]},
                  ],
                }),
              )!
              as RealtimeLookedUp;
      expect(lookup.words.single.headword, 'farm');
      for (final broken in [
        'not json',
        jsonEncode({'type': 'surprise'}),
        jsonEncode({'type': 'audio_format', 'sample_rate': 1}),
        jsonEncode({'type': 'correction', 'quote': 'x', 'suggestion': ''}),
        jsonEncode({'type': 'transcript', 'role': 'system', 'text': 'x'}),
        jsonEncode(['ready']),
      ]) {
        expect(parseRealtimeEvent(broken), isNull, reason: broken);
      }
    });

    test('builds the websocket URL from the API base', () {
      expect(
        realtimeUri(Uri.parse('https://api.example.com/api/v1/v3/')).toString(),
        'wss://api.example.com/api/v1/v3/learner/me/companion/realtime',
      );
      expect(
        realtimeUri(Uri.parse('http://10.0.2.2:8000')).toString(),
        'ws://10.0.2.2:8000/learner/me/companion/realtime',
      );
    });
  });

  group('RealtimeCubit', () {
    test('sends the token in the first message, never in the URL, then streams one-second frames', () async {
      final channel = FakeChannel();
      final uris = <Uri>[];
      final cubit = buildCubit(
        channel,
        FakePcmPlayer(),
        entry: CompanionEntry.video,
        libraryItemId: 'item-1',
        uris: uris,
      );
      await cubit.start();
      expect(uris.single.toString(), isNot(contains('a.b.c')));
      expect(channel.json.first, {'type': 'auth', 'token': 'a.b.c'});
      expect(channel.json[1]['entry'], 'video');
      expect(channel.json[1]['library_item_id'], 'item-1');

      channel.receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'});
      await Future<void>.delayed(const Duration(milliseconds: 150));
      expect(cubit.state.phase, RealtimePhase.live);
      final frames = channel.sent.whereType<Uint8List>().toList();
      expect(frames, isNotEmpty);
      expect(frames.every((frame) => frame.length <= 32000), isTrue);
      await cubit.close();
      expect(channel.closed, isTrue);
    });

    test(
      'relays audio, transcripts, cards, interruption and the end',
      () async {
        final channel = FakeChannel();
        final player = FakePcmPlayer();
        final recorder = FakeRecorder();
        final cubit = buildCubit(channel, player, recorder: recorder);
        await cubit.start();
        channel
          ..receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'})
          ..receive({'type': 'audio_format', 'sample_rate': 24000})
          ..incoming.add(Uint8List(4))
          ..incoming.add(Uint8List(3)) // a broken frame is dropped
          ..receive({
            'type': 'transcript',
            'role': 'companion',
            'text': 'Hi! Do ',
          })
          ..receive({'type': 'transcript', 'role': 'companion', 'text': 'you?'})
          ..receive({'type': 'turn_complete'})
          ..receive({
            'type': 'transcript',
            'role': 'learner',
            'text': 'I goed.',
          })
          ..receive({
            'type': 'correction',
            'quote': 'I goed',
            'suggestion': 'I went',
            'note': 'Thử lại nhé.',
          })
          ..receive({'type': 'interrupted'});
        await Future<void>.delayed(Duration.zero);
        expect(player.rates, [24000]);
        expect(player.turnEnds, 1);
        expect(player.flushes, greaterThan(0));
        expect(cubit.state.lines.map((line) => line.text), [
          'Hi! Do you?',
          'I goed.',
        ]);
        expect(cubit.state.cards.single, isA<RealtimeCorrection>());

        cubit.help();
        cubit.end();
        expect(channel.json.map((event) => event['type']), contains('help'));
        expect(channel.json.last, {'type': 'end'});
        channel.receive({
          'type': 'ended',
          'reason': 'learner_ended',
          'remembered': true,
          'follow_ups': <Object>[],
        });
        await Future<void>.delayed(Duration.zero);
        expect(cubit.state.phase, RealtimePhase.ended);
        expect(cubit.state.ended!.remembered, isTrue);
        expect(recorder.disposed, isTrue);
        await cubit.close();
      },
    );

    test(
      'shows the server refusal and treats a dropped connection as unavailable',
      () async {
        final refused = FakeChannel();
        final cubit = buildCubit(refused, FakePcmPlayer());
        await cubit.start();
        refused.receive({'type': 'error', 'code': 'realtime_not_available'});
        await refused.close();
        await Future<void>.delayed(Duration.zero);
        expect(cubit.state.phase, RealtimePhase.failed);
        expect(cubit.state.message, contains('not open for this account'));
        await cubit.close();

        final dropped = FakeChannel();
        final other = buildCubit(dropped, FakePcmPlayer());
        await other.start();
        await dropped.close();
        await Future<void>.delayed(Duration.zero);
        expect(other.state.message, contains('unavailable right now'));
        await other.close();
      },
    );

    test(
      'fails closed without a session or microphone, before connecting',
      () async {
        final uris = <Uri>[];
        final noToken = buildCubit(
          FakeChannel(),
          FakePcmPlayer(),
          token: null,
          uris: uris,
        );
        await noToken.start();
        expect(noToken.state.message, 'Sign in again to start.');
        await noToken.close();

        final noMic = buildCubit(
          FakeChannel(),
          FakePcmPlayer(),
          recorder: FakeRecorder(permission: false),
          uris: uris,
        );
        await noMic.start();
        expect(noMic.state.message, contains('Allow microphone access'));
        await noMic.close();
        expect(uris, isEmpty);
      },
    );
  });

  testWidgets('screen shows the live controls, cards and the end', (
    tester,
  ) async {
    final channel = FakeChannel();
    final cubit = buildCubit(channel, FakePcmPlayer());
    await tester.pumpWidget(
      BlocProvider<RealtimeCubit>.value(
        value: cubit,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const RealtimeView(),
        ),
      ),
    );
    expect(find.text('Start'), findsOneWidget);
    await tester.runAsync(cubit.start);
    channel.receive({'type': 'ready', 'max_seconds': 600, 'topic': 'Jobs'});
    channel.receive({
      'type': 'hint',
      'question': 'Bạn làm gì?',
      'frame': 'I worked at ___.',
      'model_sentence': 'I worked at a farm.',
      'items': <Object>[],
    });
    await tester.runAsync(() => Future<void>.delayed(Duration.zero));
    await tester.pump();
    expect(find.text('Topic: Jobs'), findsOneWidget);
    expect(find.text('Hint'), findsWidgets);
    expect(find.text('Example: I worked at a farm.'), findsOneWidget);
    expect(find.byKey(const Key('realtime-clock')), findsOneWidget);

    channel.receive({
      'type': 'ended',
      'reason': 'time_limit',
      'remembered': false,
      'follow_ups': <Object>[],
    });
    await tester.runAsync(() => Future<void>.delayed(Duration.zero));
    await tester.pump();
    expect(find.text('Time is up for this conversation.'), findsOneWidget);
    expect(find.text('Start again'), findsOneWidget);
    await tester.runAsync(cubit.close);
  });
}
