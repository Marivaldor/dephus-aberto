/// O aplicativo contra um Dephus de verdade, com dados fictícios. Precisa de uma instalação
/// de teste e destas variáveis: DEPHUS_URL, DEPHUS_EMAIL, DEPHUS_PASSWORD e DEPHUS_TOTP.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:dephus/api.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

/// Rede de verdade que pode ser desligada ou perder uma resposta que já chegou.
class Network extends http.BaseClient {
  final _real = http.Client();
  bool online = true;
  bool loseAnswer = false;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (!online) throw http.ClientException('sem rede');
    final answer = await _real.send(request);
    if (!loseAnswer || request.method == 'GET') return answer;
    loseAnswer = false;
    await answer.stream.drain<void>();
    throw http.ClientException('a resposta se perdeu');
  }
}

String _env(String name) =>
    Platform.environment[name] ?? (throw StateError('Falta a variável $name.'));

int _lastStep = 0;

/// Espera um código que ainda não foi usado: o servidor recusa o repetido.
Future<String> totp() async {
  int step() => DateTime.now().millisecondsSinceEpoch ~/ 30000;
  while (step() <= _lastStep) {
    await Future<void>.delayed(const Duration(milliseconds: 500));
  }
  _lastStep = step();
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  final bits = _env('DEPHUS_TOTP')
      .split('')
      .map((c) => alphabet.indexOf(c).toRadixString(2).padLeft(5, '0'))
      .join();
  final key = [
    for (var i = 0; i + 8 <= bits.length; i += 8)
      int.parse(bits.substring(i, i + 8), radix: 2),
  ];
  final counter = Uint8List(8)..buffer.asByteData().setUint64(0, _lastStep);
  final digest = Hmac(sha1, key).convert(counter).bytes;
  final value = Uint8List.fromList(digest).buffer
      .asByteData()
      .getUint32(digest.last & 15);
  return '${(value & 0x7fffffff) % 1000000}'.padLeft(6, '0');
}

void main() {
  test('entra, trabalha sem rede e sincroniza sem repetir', () async {
    final network = Network(), store = MemoryStore();
    final state = AppState(store: store, client: network);
    final path = Paths.tasks('pessoal');
    final mark = 'Aplicativo ${Random().nextInt(1 << 30)}';
    List<Map> mine() => state
        .tasks('pessoal')
        .where((t) => '${t['title']}'.startsWith(mark))
        .toList();

    await state.open();
    await expectLater(
      state.login(_env('DEPHUS_URL'), _env('DEPHUS_EMAIL'), 'senha errada'),
      throwsA(isA<ApiError>()),
    );
    await state.login(
      _env('DEPHUS_URL'),
      _env('DEPHUS_EMAIL'),
      _env('DEPHUS_PASSWORD'),
    );
    expect(state.stage, Stage.code);
    await state.submitCode(await totp());
    expect(state.stage, Stage.ready);
    for (final read in [
      Paths.status,
      Paths.briefing,
      Paths.notices,
      Paths.actions,
    ]) {
      expect(state.copies[read]?.live, isTrue, reason: read);
    }
    expect(state.contexts, isNotEmpty);

    // Criada sem rede; na volta, a primeira confirmação se perde.
    await state.load(path);
    network.online = false;
    await state.createTask('pessoal', mark);
    expect(state.offline, isTrue);
    network
      ..online = true
      ..loseAnswer = true;
    await state.sync();
    expect(state.queue, hasLength(1));
    await state.sync();
    expect(state.queue, isEmpty);
    expect(mine(), hasLength(1));

    // Concluída com a confirmação perdida.
    network.loseAnswer = true;
    await state.setDone('pessoal', mine().single, done: true);
    await state.sync();
    expect(state.queue, isEmpty);
    expect(mine().single['done_at'], isNotNull);

    // Outra sessão muda a tarefa enquanto este aparelho está sem rede.
    final seen = mine().single;
    network.online = false;
    await state.setDone('pessoal', seen, done: false);
    final other = Api(
      http.Client(),
      server: state.server!,
      token: store.values['token']!,
    );
    await other.send('PATCH', '/api/v1/tasks/${seen['id']}', {
      'title': '$mark na web',
    });
    network.online = true;
    await state.sync();
    expect(state.queue.single.problem, isNotEmpty);
    expect(mine().single['title'], '$mark na web');
    expect(mine().single['done_at'], isNotNull);
    await state.discard(state.queue.single);

    // Conversa com anexo: a confirmação se perde, e enviar de novo não repete a pergunta.
    final file = (
      name: '$mark.txt',
      bytes: utf8.encode('$mark. A sala azul fecha às dezoito horas.'),
    );
    final attached = await state.attach('pessoal', file);
    expect((await state.attach('pessoal', file)).id, attached.id);
    final draft = state.draft('pessoal', null)
      ..edit(text: 'Resuma o $mark', files: [attached]);
    network.loseAnswer = true;
    await expectLater(state.ask(draft), throwsA(isA<ApiError>()));
    final conversation = await state.ask(draft);
    await state.load(Paths.conversations('pessoal'));
    final list = state.copies[Paths.conversations('pessoal')]!.data as List;
    expect(
      list.where((row) => '${(row as Map)['title']}'.contains(mark)),
      hasLength(1),
    );

    Future<List<Map>> messages() async {
      await state.load(Paths.conversation(conversation));
      return ((state.copies[Paths.conversation(conversation)]!.data
                  as Map)['messages']
              as List)
          .cast<Map>();
    }

    final [question, waiting] = await messages();
    expect(
      ((question['attachments'] as List).single as Map)['name'],
      file.name,
    );
    final done = Completer<void>();
    final reply = state.follow(waiting['id'] as String, onDone: done.complete);
    await done.future.timeout(const Duration(seconds: 60));
    final answered = (await messages()).last;
    expect(answered['status'], 'done', reason: '${answered['error']}');
    expect(reply.text.trim(), (answered['content'] as String).trim());
    expect(
      (answered['files'] as List).map((f) => (f as Map)['name']),
      contains(file.name),
    );
    reply.dispose();
    await state.now('DELETE', Paths.conversation(conversation));
    await state.now('DELETE', Paths.document(attached.id));

    // A parada geral vale na hora, e o código recente continua valendo na sessão guardada.
    await state.now('POST', Paths.stop);
    await state.load(Paths.status);
    expect((state.copies[Paths.status]!.data as Map)['stopped_at'], isNotNull);
    await state.confirmCode(await totp());
    final again = AppState(store: store, client: network);
    await again.open();
    expect(again.stage, Stage.ready);
    await again.now('DELETE', Paths.stop);

    await again.logout();
    expect(again.notice, isEmpty);
    expect(store.values.keys, ['server']);
    await expectLater(
      other.get(Paths.status),
      throwsA(
        isA<ApiError>().having((e) => e.ended, 'sessão encerrada', isTrue),
      ),
    );
  }, timeout: const Timeout(Duration(minutes: 3)));
}
