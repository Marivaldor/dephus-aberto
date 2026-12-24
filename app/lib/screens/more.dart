import 'package:material_ui/material_ui.dart';

import '../state.dart';
import '../widgets.dart';

class MorePage extends StatelessWidget {
  const MorePage({super.key, required this.state});

  final AppState state;

  @override
  Widget build(BuildContext context) => CopyPage(
    state: state,
    path: Paths.status,
    children: (data, live) {
      final stopped = (data as Map)['stopped_at'] != null;
      return [
        const Heading('Parada geral'),
        Text(
          stopped
              ? 'O Dephus está parado. Retomar pede o segundo fator.'
              : 'Suspende automações, avisos e ações até você retomar.',
        ),
        const SizedBox(height: 12),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            // Parar é tentado mesmo que a última leitura tenha falhado.
            onPressed: live || !stopped
                ? () => sensitive(context, state, () async {
                    await state.now(stopped ? 'DELETE' : 'POST', Paths.stop);
                    await state.load(Paths.status);
                  })
                : null,
            child: Text(stopped ? 'Retomar' : 'Parar tudo'),
          ),
        ),
        const Heading('Este aparelho'),
        Text('Conectado a ${state.server?.host}.'),
        const SizedBox(height: 4),
        const Muted('Sair apaga deste aparelho as cópias e o que ainda não foi enviado.'),
        const SizedBox(height: 12),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(onPressed: () => _leave(context), child: const Text('Sair')),
        ),
      ];
    },
  );

  Future<void> _leave(BuildContext context) async {
    final waiting = state.queue.length;
    if (waiting > 0) {
      final sure = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Sair sem enviar?'),
          content: Text(
            waiting == 1
                ? 'Há 1 alteração que ainda não foi enviada e será perdida.'
                : 'Há $waiting alterações que ainda não foram enviadas e serão perdidas.',
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Ficar')),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Sair')),
          ],
        ),
      );
      if (sure != true) return;
    }
    await state.logout();
  }
}
