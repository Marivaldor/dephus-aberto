import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../chat.dart';
import '../state.dart';
import '../widgets.dart';
import 'conversation.dart';

/// Conversas de um contexto.
class ChatPage extends StatefulWidget {
  const ChatPage({super.key, required this.state});

  final AppState state;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  String _context = 'pessoal';

  AppState get state => widget.state;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      await state.load(Paths.conversations(_context));
    } on ApiError {
      return; // a página mostra a cópia e o aviso
    }
  }

  Future<void> _open([Map? row]) async {
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => ConversationScreen(
          state: state,
          context: _context,
          conversation: row?['id'] as String?,
          title: row?['title'] as String?,
        ),
      ),
    );
    if (mounted && state.stage == Stage.ready) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final started = state.drafts[Draft.keyOf(_context, null)];
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
          child: Column(
            spacing: 12,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ContextField(
                state: state,
                value: _context,
                onChanged: (slug) {
                  setState(() => _context = slug);
                  unawaited(_load());
                },
              ),
              FilledButton.icon(
                onPressed: _open,
                icon: const Icon(Icons.add),
                label: Text(
                  started == null ? 'Nova conversa' : 'Continuar o rascunho',
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: CopyPage(
            state: state,
            path: Paths.conversations(_context),
            children: (data, _) => [
              if ((data as List).isEmpty)
                const Padding(
                  padding: EdgeInsets.only(top: 16),
                  child: Text('Nenhuma conversa neste contexto.'),
                ),
              for (final row in data.cast<Map>())
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(
                    row['title'] as String,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    [
                      if (state.drafts.containsKey(row['id']))
                        'Rascunho não enviado',
                      formatMoment(DateTime.parse(row['updated_at'] as String)),
                    ].join(', '),
                  ),
                  onTap: () => _open(row),
                ),
            ],
          ),
        ),
      ],
    );
  }
}
