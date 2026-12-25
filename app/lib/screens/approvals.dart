import 'package:material_ui/material_ui.dart';

import '../state.dart';
import '../theme.dart';
import '../widgets.dart';

/// Pedidos do Dephus. Decidir exige o servidor: nada é aprovado a partir da cópia.
class ApprovalsPage extends StatelessWidget {
  const ApprovalsPage({super.key, required this.state});

  final AppState state;

  @override
  Widget build(BuildContext context) => CopyPage(
    state: state,
    path: Paths.actions,
    children: (data, live) {
      final pending = ((data as Map)['pending'] as List).cast<Map>();
      final history = (data['history'] as List).cast<Map>();
      return [
        if (!live && pending.isNotEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 12),
            child: Text('Para aprovar ou recusar, espere a conexão voltar.'),
          ),
        if (pending.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 16),
            child: Text('Nada depende da sua aprovação agora.'),
          ),
        for (final action in pending)
          RequestCard(state: state, action: action, live: live),
        if (history.isNotEmpty) const Heading('Histórico'),
        for (final action in history.take(20))
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(action['summary'] as String),
            subtitle: Text(
              sentences([action['status_label'], action['result']]),
            ),
          ),
      ];
    },
  );
}

/// Um pedido, com o que será feito e os botões de decisão.
class RequestCard extends StatefulWidget {
  const RequestCard({
    super.key,
    required this.state,
    required this.action,
    required this.live,
    this.onDecided,
  });

  final AppState state;
  final Map action;
  final bool live;
  final VoidCallback? onDecided;

  @override
  State<RequestCard> createState() => _RequestCardState();
}

class _RequestCardState extends State<RequestCard> {
  bool _busy = false;

  Future<void> _decide(String verb) async {
    setState(() => _busy = true);
    final action = widget.action;
    await sensitive(
      context,
      widget.state,
      () => widget.state.now('POST', '${Paths.actions}/${action['id']}/$verb', {
        'fingerprint': action['fingerprint'],
      }),
    );
    if (mounted) setState(() => _busy = false);
    widget.onDecided?.call();
    await widget.state.sync();
  }

  @override
  Widget build(BuildContext context) {
    final action = widget.action;
    final preview = (action['preview'] as List).cast<String>();
    final enabled = widget.live && !_busy;
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 16),
      decoration: BoxDecoration(
        border: Border(
          bottom: BorderSide(color: Theme.of(context).colorScheme.outline),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 10,
        children: [
          Text(
            action['summary'] as String,
            style: const TextStyle(
              fontFamily: display,
              fontSize: 18,
              fontWeight: FontWeight.w600,
            ),
          ),
          Muted(
            '${action['context']}. ${action['tool_label']}. '
            'Expira ${formatMoment(DateTime.parse(action['expires_at'] as String))}.',
          ),
          for (final line in preview)
            if (line.startsWith('diff --git ')) _Diff(line) else Text(line),
          if (action['external'] == true)
            const Notice(
              'Sai do Dephus: estes dados vão para outro sistema, em seu nome, e outras '
              'pessoas podem ver.',
            ),
          if (action['destructive'] == true)
            const Notice('Não pode ser desfeita. Pede o segundo fator.'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton(
                onPressed: enabled ? () => _decide('approve') : null,
                child: const Text('Aprovar'),
              ),
              OutlinedButton(
                onPressed: enabled ? () => _decide('reject') : null,
                child: const Text('Recusar'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Diferenças de código, com rolagem para os lados.
class _Diff extends StatelessWidget {
  const _Diff(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Container(
    constraints: const BoxConstraints(maxHeight: 360),
    decoration: BoxDecoration(
      color: Theme.of(context).colorScheme.surfaceContainer,
      border: Border.all(color: Theme.of(context).colorScheme.outline),
      borderRadius: BorderRadius.circular(8),
    ),
    child: SingleChildScrollView(
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.all(10),
        child: Text(
          text,
          style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
        ),
      ),
    ),
  );
}
