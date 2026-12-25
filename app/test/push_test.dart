import 'package:dephus/push.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_server.dart';

void main() {
  late FakeServer server;
  late MemoryStore store;
  late FakePush push;
  late AppState state;

  setUp(() async {
    server = FakeServer()..options = {'projectId': 'projeto-ficticio'};
    store = MemoryStore();
    push = FakePush();
    state = await signedIn(server, store, push: push);
  });

  test('nada é registrado antes de o dono ligar', () {
    expect(push.asked, isEmpty);
    expect(server.requests.where((r) => r.contains('push')), isEmpty);
  });

  test(
    'liga, e ao reabrir atualiza o código sem pedir a permissão de novo',
    () async {
      await state.enablePush();
      expect(
        (state.pushOn, '${server.devices}', '${push.asked}'),
        (true, '{aparelho-1}', '[true]'),
      );

      push.code = 'aparelho-2';
      final again = AppState(store: store, client: server.client, push: push);
      await again.open();
      expect(again.pushOn, isTrue);
      expect(
        (server.devices.last, '${push.asked}'),
        ('aparelho-2', '[true, false]'),
      );
    },
  );

  test('sem projeto ou sem permissão, continua desligado e explica', () async {
    push.allowed = false;
    await expectLater(state.enablePush(), throwsA(isA<PushError>()));
    server.options = null;
    await expectLater(
      state.enablePush(),
      throwsA(
        isA<PushError>().having(
          (e) => e.message,
          'texto',
          contains('painel web'),
        ),
      ),
    );
    expect(
      (state.pushOn, server.devices.length, store.values['push']),
      (false, 0, null),
    );
  });

  test(
    'desligar, sair e perder a sessão apagam o registro do aparelho',
    () async {
      await state.enablePush();
      await state.disablePush();
      expect(
        (state.pushOn, server.devices.length, push.kept),
        (false, 0, null),
      );

      await state.enablePush();
      await state.logout();
      expect(
        (state.pushOn, push.kept, store.values['push']),
        (false, null, null),
      );
    },
  );

  test('aviso com o aplicativo aberto só atualiza a tela', () async {
    await state.enablePush();
    server.requests.clear();
    push.arrive();
    await pumpEventQueue();
    expect(server.requests, contains('GET ${Paths.notices}'));
  });
}
