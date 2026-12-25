import 'dart:async';

import 'package:dephus/api.dart';
import 'package:dephus/markdown_view.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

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

  test('resposta em tempo real continua do último passo recebido', () async {
    server.streams = [
      [('delta', 'Um ')],
      [],
      [('tool', 'Consultar tarefas'), ('delta', 'dois'), ('done', '')],
    ];
    final id = await state.ask(
      state.draft('pessoal', null)..edit(text: 'Conte'),
    );
    final done = Completer<void>();
    final reply = state.follow('mensagem-x', onDone: done.complete);
    await done.future.timeout(const Duration(seconds: 10));
    expect(reply.text, 'Um dois');
    expect(server.resumed, [null, '1-0', '1-0']);
    reply.dispose();
    await state.load(Paths.conversation(id));
  });

  test(
    'editar depois de um envio sem confirmação vira outra pergunta',
    () async {
      final draft = state.draft('pessoal', null)..edit(text: 'Primeira');
      final code = draft.code;
      server.loseAnswer = true;
      await expectLater(state.ask(draft), throwsA(isA<ApiError>()));

      final again = AppState(store: store, client: server.client);
      await again.open();
      final kept = again.draft('pessoal', null);
      expect((kept.text, kept.code, kept.tried), ('Primeira', code, true));
      kept.edit(text: 'Segunda');
      expect(kept.code, isNot(code));
      await again.ask(kept);
      expect(server.conversations, hasLength(2));
    },
  );

  test('chat de contexto sem autorização não fica gravado', () async {
    final id = server.addConversation(
      'Segredo interno',
      context: 'reservado',
      reply: 'Sigilo.',
    );
    await state.load(Paths.conversations('reservado'));
    await state.load(Paths.conversation(id));
    await state.saveDraft(
      state.draft('reservado', id)..edit(text: 'Rascunho sigiloso'),
    );
    await state.createTask('pessoal', 'Outra gravação');
    expect(state.drafts, hasLength(1));
    for (final word in ['Segredo', 'Sigilo', 'sigiloso']) {
      expect(store.values.values.join(), isNot(contains(word)));
    }
  });

  test('guarda só as conversas abertas mais recentemente', () async {
    for (var n = 0; n < 23; n++) {
      await state.load(
        Paths.conversation(server.addConversation('Conversa $n')),
      );
    }
    final kept = state.copies.keys.where(
      (path) => path.startsWith('/api/v1/conversations/'),
    );
    expect(kept, hasLength(20));
    expect(kept, isNot(contains(Paths.conversation('conversa-0'))));
    server.requests.clear();
    await state.sync();
    expect(
      server.requests.where((r) => r.contains('/api/v1/conversations/')),
      isEmpty,
    );
  });

  testWidgets('Markdown: tabela, lista, código, e link sempre com o endereço', (
    tester,
  ) async {
    const text =
        '# Título\n\n1. Um\n   - Dentro\n2. Dois\n\n| A | B |\n|---|---|\n| 1 | **2** |\n\n'
        '```\nx = 1\n```\n\n> Nota\n\n[clique](https://exemplo.com) ![foto](https://a.com/x.png) <b>oi</b>';
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: MarkdownView(text))),
      ),
    );
    for (final shown in ['Título', '2.', 'Dentro', 'x = 1', 'Nota']) {
      expect(
        find.text(shown, findRichText: true),
        findsOneWidget,
        reason: shown,
      );
    }
    expect(
      find.textContaining('clique (https://exemplo.com)', findRichText: true),
      findsOneWidget,
    );
    expect(find.byType(Image), findsNothing);
    expect(find.byType(Table), findsOneWidget);
  });
}
