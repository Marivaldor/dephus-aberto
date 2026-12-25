import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../avatar.dart';
import '../chat.dart';
import '../markdown_view.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'approvals.dart';

const _active = {'queued', 'running'};
const _maxFiles = 5;

/// Começos de conversa. Só preenchem o campo: quem envia é o dono.
const _starters = [
  'O que vence esta semana?',
  'Crie uma tarefa para ',
  'Me ajude a planejar ',
];

/// Uma conversa: histórico, resposta sendo escrita e a próxima pergunta.
class ConversationScreen extends StatefulWidget {
  const ConversationScreen({
    super.key,
    required this.state,
    required this.context,
    this.conversation,
    this.title,
  });

  final AppState state;
  final String context;

  /// Nulo enquanto a primeira pergunta não foi enviada.
  final String? conversation;
  final String? title;

  @override
  State<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends State<ConversationScreen>
    with WidgetsBindingObserver {
  late String? _conversation = widget.conversation;
  late Draft _draft = state.draft(widget.context, _conversation);
  late final _text = TextEditingController(text: _draft.text);
  LiveReply? _live;
  Timer? _saving;
  Timer? _later;
  bool _sending = false;

  /// Arquivos a caminho do servidor.
  final _uploading = <String>[];

  AppState get state => widget.state;
  String? get _path =>
      _conversation == null ? null : Paths.conversation(_conversation!);
  Map? get _data => state.copies[_path]?.data as Map?;
  List<Map> get _messages =>
      (_data?['messages'] as List?)?.cast<Map>() ?? const [];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    state.addListener(_changed);
    state.viewing = _path;
    unawaited(_load());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    state.removeListener(_changed);
    if (state.viewing == _path) state.viewing = null;
    _saving?.cancel();
    _later?.cancel();
    unawaited(state.saveDraft(_draft));
    _live?.dispose();
    _text.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState now) {
    if (now != AppLifecycleState.resumed) unawaited(state.saveDraft(_draft));
  }

  void _changed() {
    if (!mounted) return;
    if (state.stage != Stage.ready) {
      // A sessão terminou: a tela de entrada está embaixo desta.
      Navigator.of(context).popUntil((route) => route.isFirst);
      return;
    }
    _follow();
    setState(() {});
  }

  Future<void> _load() async {
    final path = _path;
    if (path == null) return;
    try {
      await state.load(path);
    } on ApiError {
      return; // a cópia e o aviso já estão na tela
    }
  }

  /// Acompanha a resposta em andamento, inclusive a que começou em outro aparelho.
  void _follow() {
    final last = _messages.lastOrNull;
    final id = last != null && _active.contains(last['status'])
        ? last['id'] as String
        : null;
    if (_live?.id == id) return;
    _live?.dispose();
    _live = id == null ? null : state.follow(id, onDone: _load);
    _live?.addListener(() => setState(() {}));
  }

  void _edited(String text) {
    _draft.edit(text: text);
    setState(() {});
    _saving?.cancel();
    _saving = Timer(
      const Duration(milliseconds: 600),
      () => unawaited(state.saveDraft(_draft)),
    );
  }

  Future<void> _attach() async {
    final file = await _tried(state.pickFile);
    if (file == null || !mounted) return;
    setState(() => _uploading.add(file.name));
    final draft = _draft;
    final stored = await _tried(() => state.attach(widget.context, file));
    if (stored != null && !draft.files.any((known) => known.id == stored.id)) {
      draft.edit(files: [...draft.files, stored]);
      await state.saveDraft(draft);
    }
    if (mounted) setState(() => _uploading.remove(file.name));
  }

  Future<T?> _tried<T>(Future<T> Function() action) async {
    T? result;
    await attempt(context, () async => result = await action());
    return result;
  }

  Future<void> _send() async {
    _saving?.cancel();
    setState(() => _sending = true);
    final id = await _tried(() => state.ask(_draft));
    if (!mounted) return;
    setState(() {
      _sending = false;
      if (id == null) return;
      _conversation = id;
      state.viewing = _path;
      _draft = state.draft(widget.context, id);
      _text.clear();
    });
    if (id != null) await _load();
  }

  Future<void> _stop() => attempt(
    context,
    () => state.now('POST', '/api/v1/messages/${_live!.id}/stop'),
  );

  /// A ação aprovada roda logo depois da decisão, em outro processo.
  void _decided() {
    unawaited(_load());
    _later?.cancel();
    _later = Timer(const Duration(seconds: 3), () => unawaited(_load()));
  }

  Future<void> _delete() async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Excluir a conversa?'),
        content: const Text(
          'As mensagens são apagadas do Dephus. Não pode ser desfeito.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Excluir'),
          ),
        ],
      ),
    );
    if (sure != true || !mounted) return;
    if (!await attempt(context, () => state.now('DELETE', _path!)) || !mounted)
      return;
    _draft.edit(text: '', files: const []);
    state.forget(_path!);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final copy = state.copies[_path], messages = _messages.reversed.toList();
    final refused = state.refused[_path];
    return Scaffold(
      body: SafeArea(
        top: false,
        child: Column(
          children: [
            StageBand(
              look: state.look,
              mood: _mood,
              title:
                  _data?['title'] as String? ?? widget.title ?? 'Nova conversa',
              note: _doing,
              leading: const BackButton(),
              action: _conversation == null
                  ? null
                  : IconButton(
                      tooltip: 'Excluir conversa',
                      onPressed: state.offline ? null : _delete,
                      icon: const Icon(Icons.delete_outline),
                    ),
            ),
            const SizedBox(height: 8),
            if (state.offline)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
                child: Notice(_offlineText(copy)),
              ),
            Expanded(
              child: _path != null && copy == null
                  ? Center(
                      child: refused != null
                          ? Text(refused)
                          : state.offline
                          ? null
                          : const CircularProgressIndicator(),
                    )
                  : _path == null
                  ? _start()
                  : ListView.builder(
                      reverse: true, // a última mensagem fica à vista
                      padding: const EdgeInsets.symmetric(
                        horizontal: 16,
                        vertical: 12,
                      ),
                      itemCount: messages.length,
                      itemBuilder: (_, index) => Padding(
                        key: ValueKey(messages[index]['id']),
                        padding: const EdgeInsets.only(bottom: 20),
                        child: _message(messages[index], copy?.live ?? false),
                      ),
                    ),
            ),
            _composer(),
          ],
        ),
      ),
    );
  }

  /// Alguma proposta desta conversa espera a decisão do dono.
  bool get _asks => _messages.any(
    (message) => (message['tools'] as List).any(
      (call) => ((call as Map)['action'] as Map?)?['status'] == 'pendente',
    ),
  );

  Mood get _mood => _live != null || _sending
      ? Mood.thinking
      : state.offline
      ? Mood.asleep
      : _draft.text.isNotEmpty
      ? Mood.attentive
      : _asks
      ? Mood.asking
      : Mood.ready;

  String get _doing => switch (_mood) {
    Mood.thinking =>
      _live?.tool.isNotEmpty ?? false ? _live!.tool : 'Pensando na resposta',
    Mood.asleep => 'Sem conexão',
    Mood.attentive => 'Acompanhando o que você escreve',
    Mood.asking => 'Espera a sua aprovação',
    Mood.ready => 'Pronto para ajudar',
  };

  Widget _start() => Center(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        spacing: 12,
        children: [
          const Text(
            'O que vamos resolver?',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontFamily: display,
              fontSize: 28,
              fontWeight: FontWeight.w600,
            ),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            alignment: WrapAlignment.center,
            children: [
              for (final text in _starters)
                OutlinedButton(
                  onPressed: _sending
                      ? null
                      : () {
                          _text.text = text;
                          _text.selection = TextSelection.collapsed(
                            offset: text.length,
                          );
                          _edited(text);
                        },
                  child: Text(text.endsWith(' ') ? '${text.trim()}…' : text),
                ),
            ],
          ),
        ],
      ),
    ),
  );

  String _offlineText(Copy? copy) {
    if (_conversation != null && copy == null) {
      return 'Sem conexão com o Dephus. Esta conversa ainda não tem cópia no aparelho.';
    }
    final read = copy == null ? '' : ' Cópia de ${formatMoment(copy.at)}.';
    final kept = state.reserved(widget.context)
        ? 'Neste contexto, o rascunho some ao fechar o aplicativo.'
        : 'O que você escrever fica guardado como rascunho.';
    return 'Sem conexão com o Dephus.$read $kept';
  }

  Widget _message(Map message, bool live) => message['role'] == 'user'
      ? _Question(message)
      : _Reply(
          state: state,
          message: message,
          live: live,
          reply: _live?.id == message['id'] ? _live : null,
          onDecided: _decided,
        );

  Widget _composer() {
    final busy = _live != null, colors = Theme.of(context).colorScheme;
    final ready =
        !state.offline &&
        !_sending &&
        _uploading.isEmpty &&
        _draft.text.trim().isNotEmpty;
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 12),
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: colors.surfaceContainer,
        border: Border.all(color: colors.outline, width: 2),
        borderRadius: BorderRadius.circular(30),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (_draft.tried && !_sending)
            const Padding(
              padding: EdgeInsets.fromLTRB(8, 0, 8, 8),
              child: Text(
                'Ainda sem confirmação. Enviar de novo não repete a pergunta.',
              ),
            ),
          for (final file in _draft.files)
            _FileRow(
              file.name,
              onRemove: _sending
                  ? null
                  : () => setState(() {
                      _draft.edit(files: [..._draft.files]..remove(file));
                      unawaited(state.saveDraft(_draft));
                    }),
            ),
          for (final name in _uploading) _FileRow('$name, enviando e lendo'),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              IconButton(
                tooltip: 'Anexar arquivo',
                onPressed:
                    state.offline ||
                        _sending ||
                        _draft.files.length + _uploading.length >= _maxFiles
                    ? null
                    : _attach,
                icon: const Icon(Icons.attach_file),
              ),
              Expanded(
                child: TextField(
                  controller: _text,
                  onChanged: _edited,
                  readOnly: _sending,
                  minLines: 1,
                  maxLines: 5,
                  maxLength: 20000,
                  textCapitalization: TextCapitalization.sentences,
                  decoration: const InputDecoration(
                    hintText: 'Mensagem',
                    counterText: '',
                    filled: false,
                    border: InputBorder.none,
                    enabledBorder: InputBorder.none,
                    contentPadding: EdgeInsets.symmetric(vertical: 12),
                  ),
                ),
              ),
              if (busy)
                IconButton.filledTonal(
                  tooltip: 'Parar',
                  onPressed: state.offline ? null : _stop,
                  icon: const Icon(Icons.stop),
                )
              else
                IconButton.filled(
                  tooltip: 'Enviar',
                  onPressed: ready ? _send : null,
                  icon: const Icon(Icons.send),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _FileRow extends StatelessWidget {
  const _FileRow(this.text, {this.onRemove});

  final String text;
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(left: 8),
    child: Row(
      children: [
        Expanded(child: Text(text)),
        if (onRemove != null)
          IconButton(
            tooltip: 'Retirar $text',
            onPressed: onRemove,
            icon: const Icon(Icons.close),
          )
        else
          const SizedBox(height: 48),
      ],
    ),
  );
}

class _Question extends StatelessWidget {
  const _Question(this.message);

  final Map message;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Align(
      alignment: Alignment.centerRight,
      child: Container(
        margin: const EdgeInsets.only(left: 40),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        decoration: BoxDecoration(
          color: colors.primary,
          borderRadius: BorderRadius.circular(22)
              .copyWith(bottomRight: const Radius.circular(6)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 6,
          children: [
            SelectableText(
              message['content'] as String,
              style: TextStyle(color: colors.onPrimary, fontSize: 16),
            ),
            for (final file in (message['attachments'] as List).cast<Map>())
              Text(
                'Anexo: ${file['name']}',
                style: TextStyle(color: colors.onPrimary, fontSize: 14),
              ),
          ],
        ),
      ),
    );
  }
}

class _Reply extends StatelessWidget {
  const _Reply({
    required this.state,
    required this.message,
    required this.live,
    required this.reply,
    required this.onDecided,
  });

  final AppState state;
  final Map message;
  final bool live;
  final LiveReply? reply;
  final VoidCallback onDecided;

  @override
  Widget build(BuildContext context) {
    final waiting = _active.contains(message['status']);
    final text = reply?.text ?? message['content'] as String;
    final tool = reply?.tool ?? '';
    final tools = (message['tools'] as List).cast<Map>();
    // Dois pedidos iguais viram uma proposta só.
    final actions = {
      for (final call in tools)
        if (call['action'] case final Map action) action['id']: action,
    };
    final files = (message['files'] as List).cast<Map>();
    final memories = (message['memories'] as List).cast<Map>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 8,
      children: [
        if (text.isNotEmpty)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            decoration: BoxDecoration(
              color: Theme.of(context).colorScheme.secondaryContainer,
              borderRadius: BorderRadius.circular(22)
                  .copyWith(topLeft: const Radius.circular(6)),
            ),
            child: SelectionArea(child: MarkdownView(text)),
          ),
        if (waiting && (tool.isNotEmpty || text.isEmpty))
          Semantics(
            liveRegion: true,
            child: Muted(
              tool.isEmpty ? 'Preparando a resposta…' : '$tool. Continuando…',
            ),
          ),
        if (message['status'] == 'failed')
          Notice(message['error'] as String, danger: true),
        if (message['status'] == 'stopped') const Muted('Interrompida'),
        if (!waiting) ...[
          for (final action in actions.values)
            action['status'] == 'pendente'
                ? RequestCard(
                    state: state,
                    action: action,
                    live: live,
                    onDecided: onDecided,
                  )
                : Text(
                    sentences([
                      action['summary'],
                      action['status_label'],
                      action['result'],
                    ]),
                  ),
          for (final call in tools)
            if (call['options'] case final List options when options.isNotEmpty)
              _Options(
                state: state,
                call: call['id'] as String,
                options: [
                  for (final option in options) (option as List).cast<String>(),
                ],
                live: live,
                onDecided: onDecided,
              ),
          if (tools.isNotEmpty)
            _Details('Ferramentas usadas: ${tools.length}', [
              for (final call in tools)
                '${call['label']}${call['ok'] == true ? '' : ', recusada'}\n${call['result']}',
            ]),
          if (files.isNotEmpty)
            _Details('Trechos de arquivos enviados ao modelo: ${files.length}', [
              for (final file in files)
                '[${file['number']}] ${file['name']}, '
                    '${file['page'] == null ? 'trecho ${file['position']}' : 'página ${file['page']}'}',
            ]),
          if (memories.isNotEmpty)
            _Details('Memórias consultadas: ${memories.length}', [
              for (final memory in memories) memory['text'] as String,
            ]),
        ],
      ],
    );
  }
}

/// Pedido com mais de um sentido: nada muda até o dono tocar em uma opção.
class _Options extends StatefulWidget {
  const _Options({
    required this.state,
    required this.call,
    required this.options,
    required this.live,
    required this.onDecided,
  });

  final AppState state;
  final String call;
  final List<List<String>> options;
  final bool live;
  final VoidCallback onDecided;

  @override
  State<_Options> createState() => _OptionsState();
}

class _OptionsState extends State<_Options> {
  bool _busy = false;

  Future<void> _choose(int option) async {
    setState(() => _busy = true);
    await attempt(
      context,
      () => widget.state.now('POST', Paths.choose(widget.call), {
        'option': option,
      }),
    );
    if (mounted) setState(() => _busy = false);
    widget.onDecided();
    await widget.state.sync();
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      const Text(
        'Qual destas opções?',
        style: TextStyle(fontWeight: FontWeight.w600),
      ),
      const Muted('Nada muda até você tocar em uma. Tocar confirma.'),
      for (final (index, lines) in widget.options.indexed)
        OutlinedButton(
          onPressed: widget.live && !_busy ? () => _choose(index) : null,
          style: OutlinedButton.styleFrom(
            alignment: Alignment.centerLeft,
            padding: const EdgeInsets.all(12),
          ),
          child: Text(lines.join('\n')),
        ),
    ],
  );
}

/// Informação recolhida, aberta com um toque.
class _Details extends StatefulWidget {
  const _Details(this.title, this.lines);

  final String title;
  final List<String> lines;

  @override
  State<_Details> createState() => _DetailsState();
}

class _DetailsState extends State<_Details> {
  bool _open = false;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Semantics(
        expanded: _open,
        child: TextButton.icon(
          style: TextButton.styleFrom(padding: EdgeInsets.zero),
          onPressed: () => setState(() => _open = !_open),
          icon: Icon(_open ? Icons.expand_less : Icons.expand_more),
          label: Text(widget.title),
        ),
      ),
      if (_open)
        for (final line in widget.lines)
          Padding(
            padding: const EdgeInsets.only(left: 12, bottom: 8),
            child: Muted(line),
          ),
    ],
  );
}
