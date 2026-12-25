import 'package:dephus/api.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_server.dart';

void main() {
  late FakeServer server;
  late MemoryStore store;
  late AppState state;

  setUp(() async {
    server = FakeServer();
    store = MemoryStore();
    state = await signedIn(server, store);
  });

  test('só aceita endereço https, salvo o próprio aparelho', () {
    expect(
      serverAddress(' dephus.exemplo.com.br '),
      Uri.parse('https://dephus.exemplo.com.br'),
    );
    expect(serverAddress('https://dephus.local:8443/entrar')?.path, '');
    expect(
      serverAddress('http://localhost:8080'),
      Uri.parse('http://localhost:8080'),
    );
    for (final bad in [
      'http://dephus.exemplo.com.br',
      'ftp://a',
      '',
      'https://eu@a.com',
      '//',
    ]) {
      expect(serverAddress(bad), isNull, reason: bad);
    }
  });

  test('a senha sozinha não grava sessão no aparelho', () async {
    final empty = MemoryStore();
    final other = AppState(store: empty, client: server.client);
    await other.open();
    await expectLater(
      other.login('a.com', 'x', 'errada'),
      throwsA(isA<ApiError>()),
    );
    await other.login('a.com', 'x', 'certa');
    expect(other.stage, Stage.code);
    expect(empty.values.containsKey('token'), isFalse);
  });

  test('sem rede, o aplicativo abre com a cópia e diz que é cópia', () async {
    server.online = false;
    final again = AppState(store: store, client: server.client);
    await again.open();
    expect(again.stage, Stage.ready);
    expect(again.offline, isTrue);
    final copy = again.copies[Paths.briefing]!;
    expect(copy.live, isFalse);
    expect((copy.data as Map)['today'], isNotNull);
  });

  test(
    'tarefa criada sem rede sobrevive ao fechamento e chega uma vez',
    () async {
      server.online = false;
      await state.createTask('pessoal', 'Sem rede');
      expect(server.tasks, isEmpty);

      final again = AppState(store: store, client: server.client);
      await again.open();
      expect(again.queue.single.title, 'Sem rede');
      server
        ..online = true
        ..loseAnswer = true; // chega, mas a confirmação se perde
      await again.sync();
      expect(again.queue, hasLength(1));
      await again.sync();
      expect(again.queue, isEmpty);
      expect(server.tasks.single['title'], 'Sem rede');
    },
  );

  test('sincronizações ao mesmo tempo não repetem o envio', () async {
    server.online = false;
    await state.createTask('pessoal', 'Uma só');
    server.online = true;
    await Future.wait([
      state.sync(),
      state.sync(),
      state.createTask('pessoal', 'Outra'),
    ]);
    expect(
      server.requests.where((r) => r == 'POST ${Paths.tasks('pessoal')}'),
      hasLength(2),
    );
    expect(server.tasks, hasLength(2));
  });

  test('concluir com confirmação perdida não vira conflito', () async {
    final task = server.addTask('Ligar');
    await state.load(Paths.tasks('pessoal'));
    server.loseAnswer = true;
    await state.setDone('pessoal', state.tasks('pessoal').single, done: true);
    expect(state.queue, hasLength(1));
    await state.sync();
    expect(state.queue, isEmpty);
    expect(task['done_at'], isNotNull);
  });

  test('mudança feita em outro aparelho não é apagada', () async {
    final task = server.addTask('Ligar');
    await state.load(Paths.tasks('pessoal'));
    server.online = false;
    await state.setDone('pessoal', state.tasks('pessoal').single, done: true);
    task['updated_at'] = 'mudou na web';
    server.online = true;
    await state.sync();
    expect(task['done_at'], isNull);
    expect(state.queue.single.problem, contains('outro aparelho'));
    // Um problema não segura os próximos envios.
    await state.createTask('pessoal', 'Seguinte');
    expect(server.tasks, hasLength(2));
    await state.discard(state.queue.single);
    expect(state.queue, isEmpty);
  });

  test('desfazer antes de enviar não manda nada', () async {
    server.addTask('Ligar');
    await state.load(Paths.tasks('pessoal'));
    server.online = false;
    final task = state.tasks('pessoal').single;
    await state.setDone('pessoal', task, done: true);
    await state.setDone('pessoal', task, done: false);
    expect(state.queue, isEmpty);
  });

  test('desfazer durante o envio também vale', () async {
    final task = server.addTask('Ligar');
    await state.load(Paths.tasks('pessoal'));
    final row = state.tasks('pessoal').single;
    final first = state.setDone('pessoal', row, done: true);
    while (!server.requests.any((r) => r.startsWith('PATCH'))) {
      await Future<void>.delayed(Duration.zero);
    }
    await Future.wait([first, state.setDone('pessoal', row, done: false)]);
    expect(server.requests.where((r) => r.startsWith('PATCH')), hasLength(2));
    expect(task['done_at'], isNull);
    expect(state.queue, isEmpty);
  });

  test('sessão encerrada pela web apaga os dados do aparelho', () async {
    server.online = false;
    await state.createTask('pessoal', 'Privada');
    server
      ..online = true
      ..sessionEnded = true;
    await state.sync();
    expect(state.stage, Stage.signedOut);
    expect(state.notice, contains('terminou'));
    expect(store.values.keys, ['server']);
    expect(state.copies, isEmpty);
  });

  test('sair sem rede apaga o aparelho e avisa', () async {
    server.online = false;
    await state.logout();
    expect(store.values.keys, ['server']);
    expect(state.notice, contains('pela web'));
  });

  test('contexto sem autorização não fica gravado no aparelho', () async {
    await state.load(Paths.tasks('reservado'));
    expect(state.tasks('reservado'), hasLength(1));
    final saved = store.values['copies']!;
    expect(saved, contains('Enviar proposta'));
    expect(saved, isNot(contains('Assunto interno')));
    expect(saved, isNot(contains('Tarefa interna')));
  });

  test('acesso retirado apaga a cópia', () async {
    server.addTask('Restrita');
    await state.load(Paths.tasks('pessoal'));
    server.blocked = true;
    await state.sync();
    expect(state.copies.containsKey(Paths.tasks('pessoal')), isFalse);
    expect(store.values['copies'], isNot(contains('Restrita')));
    expect(state.refused[Paths.tasks('pessoal')], isNotEmpty);
    server.blocked = false;
    await state.sync();
    expect(state.tasks('pessoal'), hasLength(1));
    expect(state.refused, isEmpty);
  });
}
