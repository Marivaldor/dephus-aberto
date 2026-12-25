/// Em um aparelho ou emulador: o armazenamento cifrado do sistema guarda e apaga de verdade.
/// O servidor é fictício.
library;

import 'package:dephus/main.dart';
import 'package:dephus/push.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:material_ui/material_ui.dart';

import '../test/fake_server.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  /// O armazenamento do aparelho responde fora dos quadros da tela, então cada passo é esperado.
  Future<void> appears(WidgetTester tester, Finder finder) async {
    final limit = DateTime.now().add(const Duration(seconds: 30));
    while (finder.evaluate().isEmpty && DateTime.now().isBefore(limit)) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(finder, findsWidgets);
    await tester.pumpAndSettle();
  }

  testWidgets('entra, fecha sem rede, reabre, sincroniza e sai', (
    tester,
  ) async {
    final server = FakeServer();
    Future<AppState> open() async {
      final state = AppState(store: SecureStore(), client: server.client);
      await state.open();
      await tester.pumpWidget(DephusApp(key: UniqueKey(), state: state));
      await tester.pumpAndSettle();
      return state;
    }

    await SecureStore().clear();
    await open();
    Future<void> fill(String label, String text) async {
      await appears(tester, find.widgetWithText(TextField, label));
      await tester.enterText(find.widgetWithText(TextField, label), text);
    }

    Future<void> tap(Finder button) async {
      await appears(tester, button);
      await tester.ensureVisible(button);
      await tester.tap(button);
    }

    await fill('Endereço do seu Dephus', 'dephus.exemplo.com.br');
    await fill('E-mail', 'dono@example.com');
    await fill('Senha', 'certa');
    await tap(find.text('Entrar'));
    await fill('Código do aplicativo autenticador', '123456');
    await tap(find.text('Confirmar'));
    await appears(tester, find.text('Enviar proposta'));

    await tap(find.text('Tarefas').last);
    server.online = false;
    await fill('Nova tarefa', 'Comprar papel');
    await tap(find.text('Criar'));
    await appears(tester, find.text('Nova. Espera a conexão.'));

    final again = await open();
    await appears(tester, find.text('Enviar proposta'));
    await appears(tester, find.textContaining('Sem conexão'));
    expect(again.queue.single.title, 'Comprar papel');
    server.online = true;
    await again.sync();
    expect(server.tasks.single['title'], 'Comprar papel');

    // Rascunho escrito sem rede sobrevive ao fechamento e só sai quando o dono envia.
    await tap(find.text('Chat').last);
    await tap(find.text('Nova conversa'));
    server.online = false;
    await fill('Mensagem', 'Qual o prazo?');
    await again.sync();
    await appears(tester, find.textContaining('fica guardado como rascunho'));
    await tap(find.byType(BackButton));
    await appears(tester, find.text('Continuar o rascunho'));
    server.online = true;
    final third = await open();
    await tap(find.text('Chat').last);
    await tap(find.text('Continuar o rascunho'));
    await appears(tester, find.text('Qual o prazo?'));
    await tap(find.byTooltip('Enviar'));
    await appears(tester, find.text('Resposta pronta', findRichText: true));
    expect(server.conversations, hasLength(1));

    await third.logout();
    await appears(tester, find.text('Entrar no Dephus'));
    final store = SecureStore();
    for (final key in ['token', 'copies', 'queue', 'drafts']) {
      expect(await store.read(key), isNull, reason: key);
    }
    expect(await store.read('server'), 'https://dephus.exemplo.com.br');
  });

  testWidgets('sem permissão, o Android guarda o projeto e recusa o registro', (
    tester,
  ) async {
    const options = {
      'projectId': 'projeto-ficticio',
      'messagingSenderId': '123456789012',
      'appId': '1:123456789012:android:abcdef0123456789',
      'apiKey': 'chave-publica-ficticia',
    };
    final push = FirebasePush();
    await expectLater(
      push.enable(options, ask: false),
      throwsA(
        isA<PushError>().having(
          (e) => e.message,
          'texto',
          contains('não permitiu'),
        ),
      ),
    );
    await push.disable();
  });
}
