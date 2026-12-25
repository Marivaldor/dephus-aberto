import 'dart:async';
import 'dart:convert';

import 'package:dephus/files.dart';
import 'package:dephus/push.dart';
import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// Servidor fictício, com as regras que o aplicativo precisa respeitar.
class FakeServer {
  /// Opções escolhidas, na ordem.
  final chosen = <int>[];

  bool online = true;
  bool sessionEnded = false;

  /// Grava, mas a resposta se perde, uma vez.
  bool loseAnswer = false;
  bool blocked = false;
  bool recentCode = false;
  String? stoppedAt;
  final look = {'color': 'buriti', 'eyes': 'redondos', 'accessory': 'nenhum'};
  int clock = 0;
  final requests = <String>[];
  final tasks = <Map<String, dynamic>>[];
  List<Map<String, dynamic>> pending = [];

  /// Conversas por código, com as mensagens.
  final conversations = <String, Map<String, dynamic>>{};
  final _sent = <String, String>{};

  /// Cada item é uma conexão de resposta em tempo real: os passos que ela traz antes de fechar.
  List<List<(String, String)>> streams = [
    [('delta', 'Resposta '), ('delta', '**pronta**'), ('done', '')],
  ];

  /// O `Last-Event-ID` de cada conexão.
  final resumed = <String?>[];
  int _event = 0;

  /// Identificação do projeto do Firebase, quando o dono já configurou.
  Map<String, String>? options;

  /// Códigos dos aparelhos registrados.
  final devices = <String>{};

  /// Situações que o servidor devolve enquanto lê um arquivo.
  List<String> readings = ['pronto'];

  late final client = MockClient((request) async {
    if (!online) throw http.ClientException('sem rede');
    requests.add('${request.method} ${request.url.path}');
    if (request.url.path.endsWith('/events')) return _events(request);
    final json =
        request.headers['content-type']?.startsWith('application/json') ??
        false;
    final (status, body) = _route(
      request,
      json ? jsonDecode(request.body) as Map<String, dynamic> : const {},
    );
    if (loseAnswer && request.method != 'GET') {
      loseAnswer = false;
      throw http.ClientException('a resposta se perdeu');
    }
    return http.Response(
      body == null ? '' : jsonEncode(body),
      status,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  });

  String _now() =>
      '2026-12-24T10:00:${'${clock++}'.padLeft(2, '0')}.000001-03:00';

  Map<String, dynamic> addTask(String title) {
    final row = {
      'id': 'tarefa-${tasks.length}',
      'title': title,
      'responsible': '',
      'due_date': null,
      'done_at': null,
      'updated_at': _now(),
    };
    tasks.add(row);
    return row;
  }

  void addRequest({bool destructive = false}) =>
      pending = [_action(destructive)];

  Map<String, dynamic> _action(bool destructive) => {
    'id': 'pedido-1',
    'context': 'Pessoal',
    'tool_label': 'Criar tarefas',
    'summary': 'Criar a tarefa Comprar etiquetas',
    'preview': ['Comprar etiquetas'],
    'fingerprint': 'abc',
    'destructive': destructive,
    'external': false,
    'expires_at': '2026-12-26T10:00:00-03:00',
    'status': 'pendente',
    'status_label': 'Aguarda aprovação',
    'result': '',
  };

  Map<String, dynamic> _message(
    String role,
    String content, {
    List<Object?> files = const [],
  }) => {
    'id': 'mensagem-${clock++}',
    'role': role,
    'status': role == 'user' ? 'done' : 'queued',
    'content': content,
    'model': '',
    'error': '',
    'attachments': [
      for (final file in files) {'document': file, 'name': 'manual.pdf'},
    ],
    'memories': <Object>[],
    'files': <Object>[],
    'tools': <Object>[],
  };

  /// Uma conversa que começou em outro aparelho.
  String addConversation(
    String title, {
    String context = 'pessoal',
    String? reply,
  }) {
    final id = 'conversa-${conversations.length}';
    conversations[id] = {
      'id': id,
      'title': title,
      'context': context,
      'updated_at': _now(),
      'messages': [
        _message('user', title),
        if (reply != null) {..._message('assistant', reply), 'status': 'done'},
      ],
    };
    return id;
  }

  /// A última resposta passa a trazer uma proposta que espera o dono.
  void propose(String conversation) {
    addRequest();
    final reply =
        (conversations[conversation]!['messages'] as List).last as Map;
    reply['tools'] = [
      {
        'label': 'Criar tarefa',
        'ok': true,
        'result': 'Aguarda.',
        'action': pending.single,
      },
    ];
  }

  /// Um pedido ambíguo, com opções à espera do dono.
  void offer(String conversation) {
    final reply =
        (conversations[conversation]!['messages'] as List).last as Map;
    reply['tools'] = [
      {
        'id': 'uso-1',
        'label': 'Remarcar compromisso',
        'ok': true,
        'result': 'Aguarda.',
        'action': null,
        'options': [
          [
            'Reunião com a Clara',
            'De 24/12/2026 09:00 para 25/12/2026 13:00 até 14:00',
          ],
          [
            'Reunião com a Clara',
            'De 24/12/2026 09:00 para 25/12/2026 15:00 até 16:00',
          ],
        ],
      },
    ];
  }

  Map<String, dynamic> get _active => conversations.values
      .expand((row) => row['messages'] as List)
      .cast<Map<String, dynamic>>()
      .firstWhere((message) => message['status'] == 'queued');

  http.Response _events(http.Request request) {
    resumed.add(request.headers['Last-Event-ID']);
    final text = StringBuffer('retry: 1000\n\n: aguardando\n\n');
    for (final (name, data)
        in streams.isEmpty ? const <(String, String)>[] : streams.removeAt(0)) {
      final reply = _active;
      if (name == 'delta') reply['content'] = '${reply['content']}$data';
      if (name == 'done') reply['status'] = 'done';
      text.write(
        'id: ${++_event}-0\nevent: $name\ndata: ${jsonEncode(data)}\n\n',
      );
    }
    return http.Response(
      '$text',
      200,
      headers: {'content-type': 'text/event-stream; charset=utf-8'},
    );
  }

  (int, Object?) _chat(http.Request request, Map<String, dynamic> body) {
    final parts = request.url.path.split('/'), method = request.method;
    if (parts[3] == 'messages') {
      _active['status'] = 'stopped';
      return (202, null);
    }
    if (parts[3] == 'contexts') {
      if (method == 'GET') {
        final rows = conversations.values.where(
          (row) => row['context'] == parts[4],
        );
        return (
          200,
          [
            for (final row in rows) {...row}..remove('messages'),
          ],
        );
      }
      final code = body['client_id'] as String;
      final id = _sent[code] ??= addConversation(
        body['content'] as String,
        context: parts[4],
      );
      final messages = conversations[id]!['messages'] as List;
      if (messages.length == 1) {
        messages
          ..clear()
          ..add(
            _message(
              'user',
              body['content'] as String,
              files: body['attachments'] as List,
            ),
          )
          ..add(_message('assistant', ''));
      }
      return (201, conversations[id]);
    }
    final row = conversations[parts[4]];
    if (row == null) return (404, {'detail': 'Não encontrado.'});
    if (method == 'DELETE') {
      conversations.remove(parts[4]);
      return (204, null);
    }
    if (method == 'POST' && !_sent.containsKey(body['client_id'])) {
      _sent[body['client_id'] as String] = parts[4];
      (row['messages'] as List)
        ..add(
          _message(
            'user',
            body['content'] as String,
            files: body['attachments'] as List,
          ),
        )
        ..add(_message('assistant', ''));
    }
    return (200, method == 'POST' ? row['messages'] : row);
  }

  (int, Object?) _route(http.Request request, Map<String, dynamic> body) {
    final path = request.url.path, method = request.method;
    const auth = '/_allauth/app/v1/auth';
    if (path == '$auth/login') {
      if (body['password'] != 'certa') {
        return (
          400,
          {
            'errors': [
              {'message': 'Senha incorreta.', 'code': 'x'},
            ],
          },
        );
      }
      return (
        401,
        {
          'data': {'flows': <Object>[]},
          'meta': {'session_token': 'parcial'},
        },
      );
    }
    if (path == '$auth/2fa/authenticate') {
      return (
        200,
        {
          'meta': {'session_token': 'sessao'},
        },
      );
    }
    if (request.headers['X-Session-Token'] != 'sessao' || sessionEnded) {
      return (401, {'detail': 'Sem sessão.', 'code': 'not_authenticated'});
    }
    if (path == '$auth/2fa/reauthenticate') {
      recentCode = true;
      return (200, {'meta': <String, Object>{}});
    }
    if (path == '$auth/session') return (401, {'meta': <String, Object>{}});
    const needsCode = {
      'detail': 'Confirme o código.',
      'code': 'reauthentication_required',
    };
    if (path == Paths.stop) {
      if (method == 'DELETE' && !recentCode) return (403, needsCode);
      stoppedAt = method == 'POST' ? _now() : null;
      return (204, null);
    }
    if (path.startsWith('${Paths.actions}/')) {
      if (pending.single['destructive'] == true && !recentCode)
        return (403, needsCode);
      pending = [];
      return (200, <String, Object>{});
    }
    if (path == Paths.choose('uso-1')) {
      chosen.add(body['option'] as int);
      for (final row in conversations.values) {
        for (final message in (row['messages'] as List).cast<Map>()) {
          for (final call in (message['tools'] as List).cast<Map>()) {
            call['options'] = <Object>[];
          }
        }
      }
      return (200, <String, Object>{});
    }
    if (path == Paths.tasks('pessoal') && blocked)
      return (404, {'detail': 'Não encontrado.'});
    if (path == Paths.tasks('pessoal') && method == 'POST') {
      final known = tasks
          .where((t) => t['client_id'] == body['client_id'])
          .firstOrNull;
      if (known != null) return (200, known);
      return (
        201,
        addTask(body['title'] as String)..['client_id'] = body['client_id'],
      );
    }
    if (path.startsWith('/api/v1/tasks/')) {
      final task = tasks
          .where((t) => path.endsWith(t['id'] as String))
          .firstOrNull;
      if (task == null) return (404, {'detail': 'Não encontrado.'});
      if (task['updated_at'] != body['seen']) {
        return (
          409,
          {
            'detail': 'A tarefa mudou em outro aparelho.',
            'code': 'task_changed',
          },
        );
      }
      task['updated_at'] = _now();
      task['done_at'] = body['done'] == true ? task['updated_at'] : null;
      return (200, task);
    }
    if (path.contains('/conversations') ||
        path.startsWith('/api/v1/messages/')) {
      return _chat(request, body);
    }
    if (path.contains('/documents')) {
      final status = readings.length > 1
          ? readings.removeAt(0)
          : readings.single;
      final error = status == 'falhou'
          ? 'O arquivo está protegido por senha.'
          : '';
      return (
        200,
        {
          'id': 'arquivo-1',
          'name': 'manual.pdf',
          'status': status,
          'error': error,
        },
      );
    }
    if (path == '/api/v1/push/device') {
      if (method == 'GET') return (200, {'options': options});
      if (method == 'PUT') devices.add(body['fid'] as String);
      if (method == 'DELETE') devices.clear();
      return (204, null);
    }
    return switch (path) {
      '/api/v1/me' => (200, {'email': 'dono@example.com'}),
      Paths.avatar => (200, look..addAll(body.cast())),
      Paths.status => (
        200,
        {'unread': 0, 'pending': pending.length, 'stopped_at': stoppedAt},
      ),
      Paths.contexts => (
        200,
        [
          {'slug': 'pessoal', 'name': 'Pessoal'},
          {
            'slug': 'reservado',
            'name': 'Reservado',
            'requires_authorization': true,
            'authorization_reference': '',
          },
        ],
      ),
      Paths.notices => (200, {'items': <Object>[], 'unread': 0, 'held': 0}),
      Paths.actions => (200, {'pending': pending, 'history': <Object>[]}),
      Paths.briefing => (
        200,
        {
          'today': {
            'generated_at': '2026-12-24T07:00:00-03:00',
            'sources': [
              {
                'label': 'GitHub',
                'state': 'indisponivel',
                'detail': 'Sem resposta.',
              },
            ],
            'sections': [
              {
                'label': 'Prazos',
                'items': [
                  {
                    'title': 'Enviar proposta',
                    'context': 'Pessoal',
                    'detail': 'Vence hoje',
                  },
                  {
                    'title': 'Assunto interno',
                    'context': 'Reservado',
                    'detail': 'Vence hoje',
                  },
                ],
              },
            ],
          },
        },
      ),
      _ when path == Paths.tasks('reservado') => (
        200,
        [
          {
            'id': 'r',
            'title': 'Tarefa interna',
            'updated_at': 'x',
            'done_at': null,
          },
        ],
      ),
      _ when path == Paths.tasks('pessoal') => (200, tasks),
      _ => (404, {'detail': 'Não encontrado.'}),
    };
  }
}

Future<AppState> signedIn(
  FakeServer server,
  Store store, {
  Picked? file,
  Push? push,
}) async {
  final state = AppState(
    store: store,
    client: server.client,
    pickFile: () async => file,
    push: push ?? FakePush(),
  );
  await state.open();
  await state.login('dephus.exemplo.com.br', 'dono@example.com', 'certa');
  await state.submitCode('123456');
  return state;
}

/// O sistema do aparelho, sem o Google.
class FakePush implements Push {
  FakePush({this.allowed = true});

  bool allowed;
  String code = 'aparelho-1';
  Map<String, dynamic>? kept;
  final asked = <bool>[];
  final _arrivals = StreamController<void>.broadcast();

  void arrive() => _arrivals.add(null);

  @override
  bool supported = true;

  @override
  Future<String> enable(
    Map<String, dynamic> options, {
    required bool ask,
  }) async {
    asked.add(ask);
    if (!allowed) throw const PushError('O Android não permitiu.');
    kept = options;
    return code;
  }

  @override
  Future<void> disable() async => kept = null;

  @override
  Stream<void> get arrived => _arrivals.stream;
}
