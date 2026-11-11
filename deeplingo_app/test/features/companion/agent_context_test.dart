import 'dart:convert';

import 'package:deeplingo_app/core/api/api_client.dart';
import 'package:deeplingo_app/features/companion/application/realtime_cubit.dart';
import 'package:deeplingo_app/features/companion/data/api_companion_repository.dart';
import 'package:deeplingo_app/features/companion/domain/agent_context.dart';
import 'package:deeplingo_app/features/companion/domain/companion_models.dart';
import 'package:deeplingo_app/features/companion/domain/roleplay.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../../core/api_client_test.dart' show FakeSession;
import '../speaking/speaking_fakes.dart';
import 'realtime_test.dart' show FakeChannel, FakePcmPlayer;
import 'companion_test.dart' show turnJson;

void main() {
  test('both voice transports carry only the same context selectors', () async {
    const context = AgentContext(
      segmentId: 'segment',
      scenarioId: 'hotel',
      swapRoles: true,
      topicId: 'notebook',
    );
    final session = FakeSession();
    Map<String, dynamic>? body;
    final api = ApiClient(
      baseUrl: 'https://fixture.invalid/api/v1/v3',
      session: session,
      httpClient: MockClient((request) async {
        body = jsonDecode(request.body);
        return http.Response(
          jsonEncode(turnJson()),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    await ApiCompanionRepository(
      api,
      context: context,
    ).start(CompanionEntry.video, libraryItemId: 'video');
    expect(body, containsPair('segment_id', 'segment'));
    expect(body, containsPair('scenario_id', 'hotel'));
    expect(body, containsPair('swap_roles', true));
    expect(body, containsPair('topic_id', 'notebook'));
    final channel = FakeChannel();
    final recorder = FakeRecorder();
    final cubit = RealtimeCubit(
      uri: Uri.parse('wss://fixture.invalid/live'),
      accessToken: () async => 'test.jwt',
      connect: (_) async => channel,
      recorders: () => recorder,
      player: FakePcmPlayer(),
      entry: CompanionEntry.video,
      libraryItemId: 'video',
      context: context,
    );
    expect(channel.sent, isEmpty);
    await cubit.start();
    final start = channel.json.singleWhere((v) => v['type'] == 'start');
    for (final item in context.toJson().entries) {
      expect(start[item.key], body![item.key]);
    }
    await cubit.close();
    session.dispose();
  });
  test(
    'scenario parser rejects incomplete roles, duplicates and missing goals',
    () {
      final raw = {
        'id': 'hotel',
        'title': 'Hotel',
        'context': 'A missing room',
        'roles': ['Guest', 'Host'],
        'goals': ['Find room', 'Help guest'],
      };
      expect(RoleplayScenario.parse([raw]).single.roles, ['Guest', 'Host']);
      for (final invalid in [
        [raw, raw],
        [
          {
            ...raw,
            'roles': ['Guest'],
          },
        ],
        [
          {...raw, 'goals': null},
        ],
        [null],
      ]) {
        expect(() => RoleplayScenario.parse(invalid), throwsFormatException);
      }
    },
  );
}
