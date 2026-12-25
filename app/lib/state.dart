/// Situação do aplicativo: sessão, cópia para ler sem rede e fila de envios.
library;

import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'api.dart';
import 'avatar.dart';
import 'chat.dart';
import 'files.dart' as files;
import 'push.dart';
import 'store.dart';

enum Stage { opening, signedOut, code, ready }

/// Última resposta de um endereço. `live` diz se ela veio nesta conexão ou só da cópia.
class Copy {
  const Copy(this.data, this.at, {required this.live});

  final dynamic data;
  final DateTime at;
  final bool live;
}

/// Alteração de tarefa ainda não confirmada pelo servidor.
class Pending {
  Pending({
    required this.id,
    required this.context,
    required this.title,
    required this.body,
    this.task,
    this.problem = '',
  });

  factory Pending.fromJson(Map<String, dynamic> row) => Pending(
    id: row['id'] as String,
    context: row['context'] as String,
    title: row['title'] as String,
    body: (row['body'] as Map).cast<String, dynamic>(),
    task: row['task'] as String?,
    problem: row['problem'] as String? ?? '',
  );

  final String id;
  final String context;
  final String title;
  final Map<String, dynamic> body;

  /// A tarefa alterada, ou nulo quando ela ainda vai ser criada.
  final String? task;

  /// Por que não foi aceita. Vazio enquanto só espera a rede.
  String problem;

  Map<String, dynamic> toJson() => {
    'id': id,
    'context': context,
    'title': title,
    'body': body,
    'task': task,
    'problem': problem,
  };
}

/// Identificador aleatório, no formato que o servidor espera.
String newId([Random? random]) {
  final source = random ?? Random.secure();
  final bytes = List.generate(16, (_) => source.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return [
    hex.substring(0, 8),
    hex.substring(8, 12),
    hex.substring(12, 16),
    hex.substring(16, 20),
    hex.substring(20),
  ].join('-');
}

abstract final class Paths {
  static const status = '/api/v1/status';
  static const briefing = '/api/v1/briefing';
  static const notices = '/api/v1/notifications';
  static const actions = '/api/v1/actions';
  static String choose(String call) => '/api/v1/tool-calls/$call/choose';
  static const contexts = '/api/v1/contexts';
  static const avatar = '/api/v1/avatar';
  static const stop = '/api/v1/stop';
  static const device = '/api/v1/push/device';
  static String tasks(String context) => '/api/v1/contexts/$context/tasks';
  static String conversations(String context) =>
      '/api/v1/contexts/$context/conversations';
  static String documents(String context) =>
      '/api/v1/contexts/$context/documents';
  static String document(String id) => '/api/v1/documents/$id';
  static const _conversation = '/api/v1/conversations/';
  static String conversation(String id) => '$_conversation$id';
}

class AppState extends ChangeNotifier {
  AppState({
    required this.store,
    http.Client? client,
    this.pickFile = files.pickFile,
    Push? push,
  }) : _client = client ?? http.Client(),
       push = push ?? FirebasePush();

  /// Conversas guardadas no aparelho para ler sem rede: as abertas mais recentemente.
  static const _keptConversations = 20;

  final Store store;
  final Future<files.Picked?> Function() pickFile;
  final Push push;
  final http.Client _client;

  Stage stage = Stage.opening;
  Uri? server;

  /// Por que a sessão terminou, mostrado na tela de entrada.
  String notice = '';
  bool offline = false;
  final copies = <String, Copy>{};
  List<Pending> queue = [];
  final drafts = <String, Draft>{};

  /// O dono ligou as notificações neste aparelho.
  bool pushOn = false;
  StreamSubscription<void>? _arrivals;

  /// A conversa na tela, a única relida a cada sincronização.
  String? viewing;

  /// O que alguma tela já pediu, mesmo que ainda não tenha sido lido.
  final _asked = <String>{};

  /// Leitura recusada pelo servidor, com o motivo.
  final refused = <String, String>{};

  Api? _api;
  Future<void>? _syncing;

  /// Muda a cada entrada e saída: o que uma sessão pediu não pode gravar na seguinte.
  int _session = 0;

  Future<void> open() async {
    server = serverAddress(await store.read('server') ?? '');
    final token = await store.read('token');
    if (server == null || token == null) {
      stage = Stage.signedOut;
      notifyListeners();
      return;
    }
    _api = Api(_client, server: server!, token: token);
    if (await store.readJson('copies') case final Map saved) {
      for (final MapEntry(:key, :value) in saved.entries) {
        if (value case {'data': final data, 'at': final String at}) {
          copies[key as String] = Copy(data, DateTime.parse(at), live: false);
        }
      }
    }
    if (await store.readJson('queue') case final List rows) {
      queue = [for (final row in rows) Pending.fromJson((row as Map).cast())];
    }
    if (await store.readJson('drafts') case final List rows) {
      for (final row in rows) {
        final draft = Draft.fromJson((row as Map).cast());
        drafts[draft.key] = draft;
      }
    }
    pushOn = await store.read('push') != null;
    stage = Stage.ready;
    notifyListeners();
    await sync();
    if (pushOn) await _refreshPush();
  }

  // Sessão

  Future<void> login(String address, String email, String password) async {
    final found = serverAddress(address);
    if (found == null) {
      throw const ApiError(
        400,
        'server',
        'Confira o endereço. Ele precisa usar https.',
      );
    }
    final api = Api(_client, server: found);
    final code = await api.login(email.trim(), password);
    _api = api;
    server = found;
    notice = '';
    await store.write('server', '$found');
    if (code) {
      stage = Stage.code;
      notifyListeners();
    } else {
      await _enter(api);
    }
  }

  Future<void> submitCode(String code) async {
    final api = _api!;
    await api.submitCode(code);
    await _enter(api);
  }

  Future<void> _enter(Api api) async {
    await api.get(
      '/api/v1/me',
    ); // recusa a conta que ainda não ligou o segundo fator
    await store.write('token', api.token);
    _session++;
    stage = Stage.ready;
    notifyListeners();
    await sync();
  }

  void backToLogin() {
    _api = null;
    stage = Stage.signedOut;
    notifyListeners();
  }

  Future<void> logout() async {
    var text = '';
    try {
      await _api?.logout();
    } on ApiError {
      text =
          'Os dados saíram deste aparelho, mas o servidor não respondeu. '
          'Encerre a sessão pela web, em Sessões.';
    }
    await _forget(text);
  }

  /// Apaga tudo do aparelho, menos o endereço do servidor.
  Future<void> _forget(String text) async {
    _session++;
    _api = null;
    copies.clear();
    _asked.clear();
    refused.clear();
    queue = [];
    drafts.clear();
    viewing = null;
    if (pushOn) unawaited(_silence());
    offline = false;
    notice = text;
    stage = Stage.signedOut;
    notifyListeners();
    await store.clear();
    if (server != null) await store.write('server', '$server');
  }

  // Notificações com o aplicativo fechado

  Future<void> enablePush() async {
    final session = _session;
    await _register(ask: true);
    if (session != _session) return;
    await store.write('push', 'sim');
    pushOn = true;
    notifyListeners();
  }

  Future<void> _register({required bool ask}) async {
    final options = (await now('GET', Paths.device) as Map)['options'];
    if (options == null) {
      throw const PushError(
        'Antes, configure o Firebase no painel web, em Celular.',
      );
    }
    final code = await push.enable((options as Map).cast(), ask: ask);
    await now('PUT', Paths.device, {'fid': code, 'name': 'Celular Android'});
    _arrivals ??= push.arrived.listen((_) => unawaited(sync()));
  }

  /// O código do aparelho pode mudar, e o projeto também. Sem rede, fica para a próxima abertura.
  Future<void> _refreshPush() async {
    try {
      await _register(ask: false);
    } on ApiError {
      return;
    } on PushError {
      return; // a permissão foi retirada: o Android já não mostra nada
    }
  }

  Future<void> disablePush() async {
    await now('DELETE', Paths.device);
    await store.delete('push');
    await _silence();
    notifyListeners();
  }

  Future<void> _silence() async {
    pushOn = false;
    unawaited(_arrivals?.cancel());
    _arrivals = null;
    await push.disable();
  }

  // Leitura

  /// Lê um endereço e guarda a resposta. Sem rede, a cópia anterior continua na tela.
  Future<void> load(String path) async {
    final session = _session, api = _api;
    if (api == null) return;
    _asked.add(path);
    try {
      final data = await api.get(path);
      if (session != _session) return;
      copies[path] = Copy(data, DateTime.now(), live: true);
      if (path.startsWith(Paths._conversation)) _dropOldConversations();
      refused.remove(path);
      offline = false;
    } on ApiError catch (error) {
      if (session != _session) return;
      if (error.ended) return _forget('Sua sessão terminou. Entre de novo.');
      if (error.offline || error.status >= 500) {
        _disconnected();
      } else {
        refused[path] = error.message;
        copies.remove(path); // acesso retirado: a cópia também sai
      }
      notifyListeners();
      rethrow;
    } finally {
      if (session == _session) await _saveCopies();
    }
    notifyListeners();
  }

  /// Tira do aparelho o que acabou de ser excluído no servidor.
  void forget(String path) {
    copies.remove(path);
    _asked.remove(path);
    unawaited(_saveCopies());
  }

  void _dropOldConversations() {
    final kept =
        copies.keys
            .where((path) => path.startsWith(Paths._conversation))
            .toList()
          ..sort((a, b) => copies[b]!.at.compareTo(copies[a]!.at));
    kept.skip(_keptConversations).forEach(copies.remove);
  }

  void _disconnected() {
    offline = true;
    copies.updateAll((_, copy) => Copy(copy.data, copy.at, live: false));
  }

  Future<void> _saveCopies() => store.writeJson('copies', {
    for (final MapEntry(:key, :value) in copies.entries)
      if (_keep(key, value.data) case final data?)
        key: {'data': data, 'at': value.at.toIso8601String()},
  });

  /// O que pode ficar gravado no aparelho. Um contexto que espera autorização formal só aparece
  /// com o servidor respondendo.
  dynamic _keep(String path, dynamic data) {
    if (path == Paths.status || path == Paths.contexts) return data;
    if (copies[Paths.contexts] == null) return null;
    final blocked = {
      for (final row in contexts)
        if (row['slug'] case final String slug when reserved(slug)) ...[
          row['name'],
          slug,
          Paths.tasks(slug),
          Paths.conversations(slug),
        ],
    };
    if (blocked.contains(path) ||
        (data is Map && blocked.contains(data['context'])))
      return null;
    return _without(blocked, data);
  }

  /// O contexto espera autorização formal, ou ainda não se sabe: nada dele fica no aparelho.
  bool reserved(String context) {
    final row = contexts.where((row) => row['slug'] == context).firstOrNull;
    return row == null ||
        row['requires_authorization'] == true &&
            row['authorization_reference'] == '';
  }

  static dynamic _without(Set<Object?> blocked, dynamic data) => switch (data) {
    final List rows => [
      for (final row in rows)
        if (row is! Map || !blocked.contains(row['context']))
          _without(blocked, row),
    ],
    final Map fields => fields.map(
      (key, value) => MapEntry(key, _without(blocked, value)),
    ),
    _ => data,
  };

  Look get look => Look.from(copies[Paths.avatar]?.data);

  /// A mudança vale também na web, por isso só acontece com o servidor respondendo.
  Future<void> changeLook(String part, String value) async {
    await now('PATCH', Paths.avatar, {part: value});
    await load(Paths.avatar);
  }

  List<Map> get contexts => _list(copies[Paths.contexts]?.data);

  List<Map> tasks(String context) => _list(copies[Paths.tasks(context)]?.data);

  static List<Map> _list(dynamic data) =>
      data is List ? data.cast<Map>() : const [];

  Map? _find(String context, Object? id) =>
      tasks(context).where((task) => task['id'] == id).firstOrNull;

  /// Envia o que esperava a rede e relê o que já estava na tela.
  Future<void> sync() =>
      _syncing ??= _sync().whenComplete(() => _syncing = null);

  Future<void> _sync() async {
    final session = _session;
    try {
      await load(Paths.status);
      await _flush();
      final paths = {
        Paths.avatar, // um servidor mais antigo não tem este endereço, e vale a cara padrão
        Paths.briefing,
        Paths.notices,
        Paths.actions,
        Paths.contexts,
        ...copies.keys,
        ..._asked,
      }..removeWhere(_rests);
      for (final path in paths) {
        if (session != _session) return;
        try {
          await load(path);
        } on ApiError catch (error) {
          if (error.offline) return;
        }
      }
    } on ApiError {
      return; // a situação já está na tela
    }
  }

  /// O que a sincronização não relê: a situação, que já veio, e conversas fora da tela.
  bool _rests(String path) =>
      path == Paths.status ||
      path.startsWith(Paths._conversation) && path != viewing;

  // Alterações

  /// Faz algo que só vale com o servidor respondendo, como aprovar.
  Future<dynamic> now(String method, String path, [Object? body]) =>
      _live((api) => api.send(method, path, body));

  Future<dynamic> _live(Future<dynamic> Function(Api api) action) async {
    final session = _session;
    try {
      return await action(_api!);
    } on ApiError catch (error) {
      if (error.ended && session == _session) {
        await _forget('Sua sessão terminou. Entre de novo.');
      }
      if (error.offline && session == _session) {
        _disconnected();
        notifyListeners();
      }
      rethrow;
    }
  }

  Future<void> confirmCode(String code) => _api!.confirmCode(code);

  Future<void> createTask(String context, String title) {
    final id = newId();
    return _add(
      Pending(
        id: id,
        context: context,
        title: title,
        body: {'title': title, 'client_id': id},
      ),
    );
  }

  Future<void> setDone(String context, Map shown, {required bool done}) async {
    // A tela pode estar um quadro atrás da cópia.
    final task = _find(context, shown['id']) ?? shown;
    final waiting = queue.where((row) => row.task == task['id']).firstOrNull;
    if (waiting != null && identical(waiting, _sending)) {
      // Já está saindo: a volta atrás vale sobre o que o servidor responder.
      try {
        await _flushing;
        await load(Paths.tasks(context));
      } on ApiError {
        return;
      }
      final now = _find(context, task['id']);
      return now == null ? null : setDone(context, now, done: done);
    }
    if (waiting != null) await discard(waiting); // voltou atrás antes de enviar
    if (done == (task['done_at'] != null)) return;
    await _add(
      Pending(
        id: newId(),
        context: context,
        title: task['title'] as String,
        task: task['id'] as String,
        body: {'done': done, 'seen': task['updated_at']},
      ),
    );
  }

  Future<void> discard(Pending row) async {
    queue = [...queue]..remove(row);
    notifyListeners();
    await _saveQueue();
  }

  Future<void> _add(Pending row) async {
    queue = [...queue, row];
    await _saveQueue(); // antes de enviar: fechar o aplicativo não perde a alteração
    notifyListeners();
    try {
      await _flush();
      await load(Paths.tasks(row.context));
    } on ApiError {
      return; // continua na fila, e a tela mostra
    }
  }

  Future<void> _saveQueue() => store.writeJson('queue', [
    for (final row in queue)
      if (!reserved(row.context)) row.toJson(),
  ]);

  Future<void>? _flushing;
  Pending? _sending;

  Future<void> _flush() =>
      _flushing ??= _send().whenComplete(() => _flushing = null);

  Future<void> _send() async {
    final session = _session;
    while (session == _session) {
      final row = queue.where((r) => r.problem.isEmpty).firstOrNull;
      if (row == null) return;
      _sending = row;
      try {
        if (row.task == null) {
          await now('POST', Paths.tasks(row.context), row.body);
        } else {
          final fresh = await now(
            'PATCH',
            '/api/v1/tasks/${row.task}',
            row.body,
          );
          if (session == _session) _replace(row.context, fresh as Map);
        }
      } on ApiError catch (error) {
        // Situação passageira: a ordem é mantida e o envio continua depois.
        if (error.offline ||
            error.ended ||
            error.status == 429 ||
            error.status >= 500)
          rethrow;
        if (error.status == 409 && await _already(row)) {
          await discard(row);
          continue;
        }
        row.problem = error.status == 404
            ? 'A tarefa não existe mais.'
            : error.message;
        await _saveQueue();
        notifyListeners();
        continue;
      } finally {
        _sending = null;
      }
      if (session == _session) await discard(row);
    }
  }

  /// Põe na cópia a tarefa que o servidor acabou de devolver.
  void _replace(String context, Map fresh) {
    final path = Paths.tasks(context), copy = copies[path];
    if (copy == null) return;
    copies[path] = Copy(
      [
        for (final task in tasks(context))
          task['id'] == fresh['id'] ? fresh : task,
      ],
      copy.at,
      live: copy.live,
    );
  }

  /// A confirmação de um envio anterior pode ter se perdido: a tarefa já está como pedido.
  Future<bool> _already(Pending row) async {
    if (row.task == null) return false;
    await load(Paths.tasks(row.context));
    final task = _find(row.context, row.task);
    return task != null && (task['done_at'] != null) == row.body['done'];
  }

  // Chat

  Draft draft(String context, String? conversation) =>
      drafts[Draft.keyOf(context, conversation)] ??
      Draft(context: context, conversation: conversation);

  Future<void> saveDraft(Draft draft) {
    if (stage != Stage.ready)
      return Future.value(); // a tela fechou porque a sessão terminou
    draft.isEmpty ? drafts.remove(draft.key) : drafts[draft.key] = draft;
    return _saveDrafts();
  }

  Future<void> _saveDrafts() => store.writeJson('drafts', [
    for (final draft in drafts.values)
      if (!reserved(draft.context)) draft.toJson(),
  ]);

  /// Envia a pergunta e devolve a conversa. Se a confirmação se perder, o rascunho continua, e
  /// enviar de novo não repete a pergunta.
  Future<String> ask(Draft draft) async {
    final session = _session, conversation = draft.conversation;
    draft.tried = true;
    await saveDraft(draft);
    final body = {
      'content': draft.text,
      'attachments': [for (final file in draft.files) file.id],
      'client_id': draft.code,
    };
    final String id;
    if (conversation == null) {
      final created = await now(
        'POST',
        Paths.conversations(draft.context),
        body,
      );
      id = (created as Map)['id'] as String;
    } else {
      await now('POST', '${Paths.conversation(conversation)}/messages', body);
      id = conversation;
    }
    if (session == _session) {
      drafts.remove(draft.key);
      await _saveDrafts();
      notifyListeners();
    }
    return id;
  }

  /// Guarda o arquivo no contexto e espera o servidor terminar de ler.
  Future<Attached> attach(String context, files.Picked file) async {
    var stored = await _live(
      (api) => api.upload(Paths.documents(context), file.name, file.bytes, {
        'reuse': 'true',
      }),
    ) as Map;
    while (stored['status'] != 'pronto') {
      if (stored['status'] == 'falhou') {
        throw ApiError(400, 'unreadable', stored['error'] as String);
      }
      await Future<void>.delayed(const Duration(milliseconds: 1500));
      stored = await now('GET', Paths.document(stored['id'] as String)) as Map;
    }
    return (id: stored['id'] as String, name: stored['name'] as String);
  }

  LiveReply follow(String message, {required VoidCallback onDone}) => LiveReply(
    id: message,
    events: (last, stop) => _api!.events(
      '/api/v1/messages/$message/events',
      last: last,
      stop: stop,
    ),
    onLost: () {
      _disconnected();
      notifyListeners();
    },
    onDone: onDone,
  );

  @override
  void dispose() {
    unawaited(_arrivals?.cancel());
    _client.close();
    super.dispose();
  }
}
