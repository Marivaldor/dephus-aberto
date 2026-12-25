import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'state.dart';

String formatMoment(DateTime moment) {
  final local = moment.toLocal(), now = DateTime.now();
  final time = '${_two(local.hour)}:${_two(local.minute)}';
  final today = local.year == now.year && local.month == now.month && local.day == now.day;
  return today ? 'hoje às $time' : '${_two(local.day)}/${_two(local.month)} às $time';
}

String formatDay(String day) {
  final [year, month, date] = day.split('-');
  return '$date/$month/$year';
}

/// Junta trechos em uma linha, sem repetir a pontuação de quem já termina com ela.
String sentences(Iterable<Object?> parts) {
  final texts = [
    for (final part in parts)
      if (part != null && part != '') '$part',
  ];
  return [
    for (final (index, text) in texts.indexed)
      index == texts.length - 1 || RegExp(r'[.!?:]$').hasMatch(text) ? text : '$text.',
  ].join(' ');
}

String _two(int value) => '$value'.padLeft(2, '0');

/// Aviso em destaque, dentro da página.
class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.danger = false});

  final String text;
  final bool danger;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: danger,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: danger ? null : colors.tertiaryContainer,
          border: danger ? Border.all(color: colors.error) : null,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Text(
          text,
          style: TextStyle(color: danger ? colors.error : colors.onTertiaryContainer),
        ),
      ),
    );
  }
}

class Heading extends StatelessWidget {
  const Heading(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 24, bottom: 8),
    child: Semantics(
      header: true,
      child: Text(text, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
    ),
  );
}

class Muted extends StatelessWidget {
  const Muted(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Text(
    text,
    style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant, fontSize: 14),
  );
}

/// Escolha do contexto, no alto de uma tela.
class ContextField extends StatelessWidget {
  const ContextField({
    super.key,
    required this.state,
    required this.value,
    required this.onChanged,
  });

  final AppState state;
  final String value;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => DropdownButtonFormField<String>(
    key: ValueKey(state.contexts.length),
    initialValue: value,
    isExpanded: true,
    decoration: const InputDecoration(labelText: 'Contexto'),
    items: [
      for (final row in state.contexts)
        DropdownMenuItem(value: row['slug'] as String, child: Text(row['name'] as String)),
    ],
    onChanged: (slug) => onChanged(slug!),
  );
}

/// Página que lê um endereço, mostra a cópia sem rede e atualiza ao puxar.
class CopyPage extends StatelessWidget {
  const CopyPage({
    super.key,
    required this.state,
    required this.path,
    required this.children,
    this.always = const [],
  });

  final AppState state;
  final String path;

  /// Recebe o conteúdo e se ele veio do servidor agora.
  final List<Widget> Function(dynamic data, bool live) children;

  /// O que aparece mesmo sem cópia, como a fila de envios.
  final List<Widget> always;

  @override
  Widget build(BuildContext context) {
    final copy = state.copies[path];
    return RefreshIndicator(
      onRefresh: state.sync,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
        children: [
          if (state.offline)
            Notice(
              copy == null
                  ? 'Sem conexão com o Dephus. Ainda não há cópia desta tela no aparelho.'
                  : 'Sem conexão com o Dephus. Cópia de ${formatMoment(copy.at)}.',
            ),
          ...always,
          if (copy != null)
            ...children(copy.data, copy.live)
          else if (state.refused[path] case final reason?)
            Padding(padding: const EdgeInsets.only(top: 16), child: Text(reason))
          else if (!state.offline)
            const Padding(
              padding: EdgeInsets.all(48),
              child: Center(child: CircularProgressIndicator()),
            ),
        ],
      ),
    );
  }
}

/// Roda uma ação e mostra o erro, se houver. Devolve se deu certo.
Future<bool> attempt(BuildContext context, Future<void> Function() action) async {
  final messenger = ScaffoldMessenger.of(context);
  try {
    await action();
    return true;
  } on ApiError catch (error) {
    messenger
      ..clearSnackBars()
      ..showSnackBar(SnackBar(content: Text(error.message)));
    return false;
  }
}

/// Repete a ação depois do código, quando o servidor pede o segundo fator recente.
Future<bool> sensitive(BuildContext context, AppState state, Future<void> Function() action) =>
    attempt(context, () async {
      try {
        await action();
      } on ApiError catch (error) {
        if (!error.needsCode || !context.mounted) rethrow;
        final confirmed = await showDialog<bool>(
          context: context,
          builder: (_) => _CodeDialog(state: state),
        );
        if (confirmed != true) throw const ApiError(400, 'cancelled', 'Nada foi alterado.');
        await action();
      }
    });

class _CodeDialog extends StatefulWidget {
  const _CodeDialog({required this.state});

  final AppState state;

  @override
  State<_CodeDialog> createState() => _CodeDialogState();
}

class _CodeDialogState extends State<_CodeDialog> {
  final _code = TextEditingController();
  String _error = '';
  bool _busy = false;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _confirm() async {
    setState(() => _busy = true);
    try {
      await widget.state.confirmCode(_code.text.trim());
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = error.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Confirme que é você'),
    content: CodeField(controller: _code, error: _error, onSubmitted: _confirm),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancelar')),
      FilledButton(onPressed: _busy ? null : _confirm, child: const Text('Confirmar')),
    ],
  );
}

class CodeField extends StatelessWidget {
  const CodeField({
    super.key,
    required this.controller,
    required this.onSubmitted,
    this.error = '',
  });

  final TextEditingController controller;
  final String error;
  final VoidCallback onSubmitted;

  @override
  Widget build(BuildContext context) => TextField(
    controller: controller,
    autofocus: true,
    keyboardType: TextInputType.number,
    autofillHints: const [AutofillHints.oneTimeCode],
    onSubmitted: (_) => onSubmitted(),
    decoration: InputDecoration(
      labelText: 'Código do aplicativo autenticador',
      errorText: error.isEmpty ? null : error,
      errorMaxLines: 3,
    ),
  );
}
