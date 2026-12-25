import 'dart:typed_data';

import 'package:dephus/avatar.dart';
import 'package:dephus/main.dart';
import 'package:dephus/screens/home.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:dephus/theme.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_server.dart';

void main() {
  late FakeServer server;

  setUp(() => server = FakeServer());

  /// Tela de celular pequeno, com letra maior que a padrão.
  Future<AppState> open(
    WidgetTester tester, {
    bool enter = true,
    MemoryStore? kept,
  }) async {
    tester.view
      ..physicalSize = const Size(360, 640)
      ..devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    // O avatar que trabalha se move sem parar: com movimento reduzido, a tela chega ao repouso.
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    final store = kept ?? MemoryStore();
    final file = (name: 'manual.pdf', bytes: Uint8List(3));
    final state = enter
        ? await signedIn(server, store, file: file)
        : AppState(store: store, client: server.client);
    if (!enter) await state.open();
    await tester.pumpWidget(DephusApp(state: state));
    await tester.pumpAndSettle();
    // Tira a tela ao fim, para encerrar a atualização periódica.
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    return state;
  }

  testWidgets('entra com senha e código e mostra o resumo', (tester) async {
    await open(tester, enter: false);
    Future<void> fill(String label, String text) =>
        tester.enterText(find.widgetWithText(TextField, label), text);
    await fill('Endereço do seu Dephus', 'http://inseguro.com');
    await fill('E-mail', 'dono@example.com');
    await fill('Senha', 'certa');
    await tester.ensureVisible(find.text('Entrar'));
    await tester.tap(find.text('Entrar'));
    await tester.pumpAndSettle();
    expect(find.textContaining('https'), findsOneWidget);
    await fill('Endereço do seu Dephus', 'dephus.exemplo.com.br');
    await tester.ensureVisible(find.text('Entrar'));
    await tester.tap(find.text('Entrar'));
    await tester.pumpAndSettle();
    await fill('Código do aplicativo autenticador', '123456');
    await tester.tap(find.text('Confirmar'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('GitHub: Sem resposta.'), 100);
    expect(find.text('Enviar proposta'), findsOneWidget);
    expect(find.text('GitHub: Sem resposta.'), findsOneWidget);
  });

  testWidgets('sem rede, não deixa aprovar', (tester) async {
    server.addRequest();
    final state = await open(tester);
    await tester.tap(find.text('Aprovações').last);
    await tester.pumpAndSettle();
    FilledButton button() =>
        tester.widget(find.widgetWithText(FilledButton, 'Aprovar'));
    expect(button().onPressed, isNotNull);
    server.online = false;
    await state.createTask('pessoal', 'Outra tela descobriu a queda');
    await tester.pumpAndSettle();
    expect(button().onPressed, isNull);
    expect(find.textContaining('Sem conexão'), findsOneWidget);
    server.online = true;
    await state.sync();
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Aprovar'));
    await tester.tap(find.text('Aprovar'));
    await tester.pumpAndSettle();
    expect(server.pending, isEmpty);
    expect(find.text('Nada depende da sua aprovação agora.'), findsOneWidget);
  });

  testWidgets('ação sem volta pede o código', (tester) async {
    server.addRequest(destructive: true);
    await open(tester);
    await tester.tap(find.text('Aprovações').last);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Aprovar'));
    await tester.tap(find.text('Aprovar'));
    await tester.pumpAndSettle();
    expect(server.pending, hasLength(1));
    await tester.enterText(find.byType(TextField), '123456');
    await tester.tap(find.text('Confirmar'));
    await tester.pumpAndSettle();
    expect(server.pending, isEmpty);
  });

  testWidgets('para tudo e retoma com o código', (tester) async {
    await open(tester);
    await tester.tap(find.text('Mais'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Parar tudo'));
    await tester.pumpAndSettle();
    expect(server.stoppedAt, isNotNull);
    expect(find.textContaining('Parada geral ativa'), findsOneWidget);
    await tester.tap(find.text('Retomar'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '123456');
    await tester.tap(find.text('Confirmar'));
    await tester.pumpAndSettle();
    expect(server.stoppedAt, isNull);
  });

  testWidgets('tarefa sem rede aparece como não enviada', (tester) async {
    server.addTask('Ligar para o contador');
    final state = await open(tester);
    server.online =
        false; // a tela de tarefas nunca foi lida: não há cópia dela
    await tester.tap(find.text('Tarefas').last);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.widgetWithText(TextField, 'Nova tarefa'),
      'Comprar papel',
    );
    await tester.tap(find.text('Criar'));
    await tester.pumpAndSettle();
    expect(find.text('Nova. Espera a conexão.'), findsOneWidget);
    server.online = true;
    await state.sync();
    await tester.pumpAndSettle();
    expect(find.text('Nova. Espera a conexão.'), findsNothing);
    expect(server.tasks.map((t) => t['title']), contains('Comprar papel'));
  });

  testWidgets('notificações: liga pela tela Mais e mostra o motivo da recusa', (
    tester,
  ) async {
    final state = await open(tester);
    await tester.tap(find.text('Mais'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(find.textContaining('painel web'), findsOneWidget);
    server.options = {'projectId': 'projeto-ficticio'};
    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(state.pushOn, isTrue);
    expect(tester.widget<Switch>(find.byType(Switch)).value, isTrue);
  });

  testWidgets('visual: a escolha vale na hora e fica no servidor', (
    tester,
  ) async {
    final state = await open(tester);
    expect(find.text(greeting(DateTime.now())), findsOneWidget);
    await tester.tap(find.text('Mais'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('Mudar o visual'), 100);
    await tester.tap(find.text('Mudar o visual'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ipê'));
    await tester.pumpAndSettle();
    expect(server.look['color'], 'ipe');
    expect(state.look.color, 'ipe');
    expect(
      Theme.of(tester.element(find.text('Olhos'))).colorScheme.primary,
      dephusAccent('ipe', Brightness.light),
    );
    server.online = false;
    await state.sync();
    await tester.pumpAndSettle();
    expect(find.textContaining('espere a conexão'), findsOneWidget);
    await tester.ensureVisible(find.text('Guará'));
    await tester.tap(find.text('Guará'));
    await tester.pumpAndSettle();
    expect(server.look['color'], 'ipe');
  });

  testWidgets('avatar em todos os humores e acessórios, com movimento', (
    tester,
  ) async {
    for (final mood in Mood.values) {
      for (final accessory in [
        'nenhum',
        'broto',
        'oculos',
        'fones',
        'chapeu',
        'futuro',
      ]) {
        await tester.pumpWidget(
          MaterialApp(
            theme: dephusTheme(Brightness.light),
            home: Avatar(
              look: Look(accessory: accessory),
              mood: mood,
              width: 120,
            ),
          ),
        );
        await tester.pump(const Duration(seconds: 6)); // passa de uma piscada
        expect(tester.takeException(), isNull);
      }
    }
    await tester.pumpWidget(const SizedBox());
  });

  group('chat', () {
    final message = find.widgetWithText(TextField, 'Mensagem');
    final send = find.byTooltip('Enviar');
    bool canSend(WidgetTester tester) =>
        tester
            .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.send))
            .onPressed !=
        null;

    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    Future<AppState> chat(WidgetTester tester, {MemoryStore? kept}) async {
      final state = await open(tester, kept: kept);
      await tap(tester, find.text('Chat').last);
      return state;
    }

    testWidgets('pergunta com anexo e resposta formatada', (tester) async {
      await chat(tester);
      await tap(tester, find.text('Nova conversa'));
      expect(canSend(tester), isFalse);
      await tap(tester, find.byTooltip('Anexar arquivo'));
      expect(find.text('manual.pdf'), findsOneWidget);
      await tester.enterText(message, 'Resuma');
      await tester.pump();
      await tap(tester, send);
      expect(find.text('Resposta pronta', findRichText: true), findsOneWidget);
      expect(find.text('Anexo: manual.pdf'), findsOneWidget);
      expect(tester.widget<TextField>(message).controller!.text, isEmpty);
      final sent = server.conversations.values.single['messages'] as List;
      expect(
        ((sent.first as Map)['attachments'] as List).single['document'],
        'arquivo-1',
      );
      await tap(tester, find.byType(BackButton));
      expect(find.text('Resuma'), findsOneWidget);
    });

    testWidgets('arquivo que não pôde ser lido não entra na pergunta', (
      tester,
    ) async {
      server.readings = ['falhou'];
      await chat(tester);
      await tap(tester, find.text('Nova conversa'));
      await tap(tester, find.byTooltip('Anexar arquivo'));
      expect(find.textContaining('protegido por senha'), findsOneWidget);
      expect(find.text('manual.pdf'), findsNothing);
    });

    testWidgets('sem rede, lê a cópia e guarda o rascunho até o dono enviar', (
      tester,
    ) async {
      server.addConversation('Orçamento da sala', reply: 'São três propostas.');
      final kept = MemoryStore();
      final state = await chat(tester, kept: kept);
      await tap(tester, find.text('Orçamento da sala'));
      server.online = false;
      await state.sync();
      await tester.enterText(message, 'Qual a mais barata?');
      await tester.pumpAndSettle(const Duration(seconds: 1));
      expect(
        find.text('São três propostas.', findRichText: true),
        findsOneWidget,
      );
      expect(
        find.textContaining('fica guardado como rascunho'),
        findsOneWidget,
      );
      expect(canSend(tester), isFalse);
      expect(kept.values['drafts'], contains('mais barata'));

      server.online = true;
      await state.sync();
      await tester.pumpAndSettle();
      // A conexão voltou, e nada saiu sozinho.
      expect(
        server.requests.where(
          (r) => r.startsWith('POST') && r.endsWith('/messages'),
        ),
        isEmpty,
      );
      await tap(tester, send);
      expect(find.text('Resposta pronta', findRichText: true), findsOneWidget);
      expect(kept.values['drafts'], '[]');
    });

    testWidgets('confirmação perdida: enviar de novo não repete a pergunta', (
      tester,
    ) async {
      await chat(tester);
      await tap(tester, find.text('Nova conversa'));
      await tester.enterText(message, 'Uma vez só');
      await tester.pump();
      server.loseAnswer = true;
      await tap(tester, send);
      expect(find.textContaining('Ainda sem confirmação'), findsOneWidget);
      await tester.pumpAndSettle(
        const Duration(seconds: 31),
      ); // a sincronização periódica
      await tap(tester, send);
      expect(server.conversations, hasLength(1));
      expect(server.conversations.values.single['messages'], hasLength(2));
    });

    testWidgets('proposta dentro da conversa pode ser aprovada', (
      tester,
    ) async {
      server.propose(
        server.addConversation('Crie a tarefa', reply: 'Propus a tarefa.'),
      );
      await chat(tester);
      await tap(tester, find.text('Crie a tarefa'));
      await tester.ensureVisible(find.text('Aprovar'));
      await tap(tester, find.text('Aprovar'));
      expect(
        server.requests,
        contains('POST /api/v1/actions/pedido-1/approve'),
      );
      await tester.pumpAndSettle(const Duration(seconds: 4));
    });

    testWidgets('pedido ambíguo mostra as opções e só age com o toque', (
      tester,
    ) async {
      server.offer(
        server.addConversation('Remarque a Clara', reply: 'Qual horário?'),
      );
      await chat(tester);
      await tap(tester, find.text('Remarque a Clara'));
      expect(find.textContaining('13:00 até 14:00'), findsOneWidget);
      expect(server.chosen, isEmpty);
      final second = find.textContaining('15:00 até 16:00');
      await tester.ensureVisible(second);
      await tap(tester, second);
      expect(server.chosen, [1]);
      expect(find.text('Qual destas opções?'), findsNothing);
      await tester.pumpAndSettle(const Duration(seconds: 4));
    });

    testWidgets('sessão encerrada com a conversa aberta volta para a entrada', (
      tester,
    ) async {
      server.addConversation('Assunto', reply: 'Certo.');
      final state = await chat(tester);
      await tap(tester, find.text('Assunto'));
      server.sessionEnded = true;
      await state.sync();
      await tester.pumpAndSettle();
      expect(find.text('Entrar no Dephus'), findsOneWidget);
    });

    testWidgets('excluir pede confirmação e apaga a cópia', (tester) async {
      final id = server.addConversation('Assunto', reply: 'Certo.');
      final state = await chat(tester);
      await tap(tester, find.text('Assunto'));
      await tap(tester, find.byTooltip('Excluir conversa'));
      await tap(tester, find.text('Excluir'));
      expect(server.conversations, isEmpty);
      expect(state.copies.keys, isNot(contains(Paths.conversation(id))));
      expect(find.text('Nenhuma conversa neste contexto.'), findsOneWidget);
    });
  });
}
