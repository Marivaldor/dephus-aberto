import 'package:dephus/main.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_server.dart';

void main() {
  late FakeServer server;

  setUp(() => server = FakeServer());

  /// Tela de celular pequeno, com letra maior que a padrão.
  Future<AppState> open(WidgetTester tester, {bool enter = true}) async {
    tester.view
      ..physicalSize = const Size(360, 640)
      ..devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    final store = MemoryStore();
    final state = enter
        ? await signedIn(server, store)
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
    expect(find.text('Enviar proposta'), findsOneWidget);
    expect(find.text('GitHub: Sem resposta.'), findsOneWidget);
  });

  testWidgets('sem rede, não deixa aprovar', (tester) async {
    server.addRequest();
    final state = await open(tester);
    await tester.tap(find.text('Aprovações').last);
    await tester.pumpAndSettle();
    FilledButton button() => tester.widget(find.widgetWithText(FilledButton, 'Aprovar'));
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
    server.online = false; // a tela de tarefas nunca foi lida: não há cópia dela
    await tester.tap(find.text('Tarefas').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Nova tarefa'), 'Comprar papel');
    await tester.tap(find.text('Criar'));
    await tester.pumpAndSettle();
    expect(find.text('Nova. Espera a conexão.'), findsOneWidget);
    server.online = true;
    await state.sync();
    await tester.pumpAndSettle();
    expect(find.text('Nova. Espera a conexão.'), findsNothing);
    expect(server.tasks.map((t) => t['title']), contains('Comprar papel'));
  });
}
