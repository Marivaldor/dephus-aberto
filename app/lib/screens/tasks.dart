import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../state.dart';
import '../widgets.dart';

/// Tarefas de um contexto. Criar e concluir funcionam sem rede e são enviadas depois.
class TasksPage extends StatefulWidget {
  const TasksPage({super.key, required this.state});

  final AppState state;

  @override
  State<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends State<TasksPage> {
  final _title = TextEditingController();
  String _context = 'pessoal';

  AppState get state => widget.state;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      await state.load(Paths.tasks(_context));
    } on ApiError {
      return; // a página mostra a cópia e o aviso
    }
  }

  void _choose(String? context) {
    setState(() => _context = context!);
    unawaited(_load());
  }

  void _create() {
    final title = _title.text.trim();
    if (title.isEmpty) return;
    _title.clear();
    unawaited(state.createTask(_context, title));
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
        child: Column(
          spacing: 12,
          children: [
            DropdownButtonFormField<String>(
              key: ValueKey(state.contexts.length),
              initialValue: _context,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Contexto'),
              items: [
                for (final row in state.contexts)
                  DropdownMenuItem(
                    value: row['slug'] as String,
                    child: Text(row['name'] as String),
                  ),
              ],
              onChanged: _choose,
            ),
            Row(
              spacing: 8,
              children: [
                Expanded(
                  child: TextField(
                    controller: _title,
                    maxLength: 200,
                    textCapitalization: TextCapitalization.sentences,
                    onSubmitted: (_) => _create(),
                    decoration: const InputDecoration(labelText: 'Nova tarefa', counterText: ''),
                  ),
                ),
                FilledButton(onPressed: _create, child: const Text('Criar')),
              ],
            ),
          ],
        ),
      ),
      Expanded(
        child: CopyPage(
          state: state,
          path: Paths.tasks(_context),
          always: _waiting(),
          children: (_, _) => _tasks(),
        ),
      ),
    ],
  );

  List<Widget> _waiting() {
    final rows = state.queue.where((row) => row.context == _context).toList();
    if (rows.isEmpty) return const [];
    return [
      const Heading('Ainda não enviadas'),
      for (final row in rows)
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(row.title),
          subtitle: Text(switch (row) {
            Pending(:final problem) when problem.isNotEmpty => 'Não foi aceita. $problem',
            Pending(task: null) => 'Nova. Espera a conexão.',
            _ =>
              row.body['done'] == true
                  ? 'Concluir. Espera a conexão.'
                  : 'Reabrir. Espera a conexão.',
          }),
          trailing: TextButton(onPressed: () => state.discard(row), child: const Text('Descartar')),
        ),
    ];
  }

  List<Widget> _tasks() {
    final waiting = {
      for (final row in state.queue)
        if (row.task != null && row.problem.isEmpty) row.task: row.body['done'] as bool,
    };
    bool done(Map task) => waiting[task['id']] ?? task['done_at'] != null;
    final rows = state.tasks(_context);
    final open = rows.where((task) => !done(task)), closed = rows.where(done);
    return [
      if (rows.isEmpty)
        const Padding(padding: EdgeInsets.only(top: 16), child: Text('Nenhuma tarefa aqui.')),
      if (open.isNotEmpty) const Heading('Em aberto'),
      for (final task in open) _tile(task, false),
      if (closed.isNotEmpty) const Heading('Concluídas'),
      for (final task in closed) _tile(task, true),
    ];
  }

  Widget _tile(Map task, bool done) {
    final details = [
      if (task['due_date'] != null) 'Prazo ${formatDay(task['due_date'] as String)}',
      if (task['responsible'] != '') 'Responsável: ${task['responsible']}',
    ];
    return CheckboxListTile(
      key: ValueKey(task['id']),
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      value: done,
      onChanged: (value) => unawaited(state.setDone(_context, task, done: value!)),
      title: Text(task['title'] as String),
      subtitle: details.isEmpty ? null : Text(sentences(details)),
    );
  }
}
