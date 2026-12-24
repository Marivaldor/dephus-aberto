import 'dart:convert';

import 'package:dephus/state.dart';
import 'package:dephus/store.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// Servidor fictício, com as regras que o aplicativo precisa respeitar.
class FakeServer {
  bool online = true;
  bool sessionEnded = false;

  /// Grava, mas a resposta se perde, uma vez.
  bool loseAnswer = false;
  bool blocked = false;
  bool recentCode = false;
  String? stoppedAt;
  int clock = 0;
  final requests = <String>[];
  final tasks = <Map<String, dynamic>>[];
  List<Map<String, dynamic>> pending = [];

  late final client = MockClient((request) async {
    if (!online) throw http.ClientException('sem rede');
    requests.add('${request.method} ${request.url.path}');
    final (status, body) = _route(
      request,
      request.body.isEmpty ? const {} : jsonDecode(request.body) as Map<String, dynamic>,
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

  String _now() => '2026-12-24T10:00:${'${clock++}'.padLeft(2, '0')}.000001-03:00';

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

  void addRequest({bool destructive = false}) => pending = [
    {
      'id': 'pedido-1',
      'context': 'Pessoal',
      'tool_label': 'Criar tarefas',
      'summary': 'Criar a tarefa Comprar etiquetas',
      'preview': ['Comprar etiquetas'],
      'fingerprint': 'abc',
      'destructive': destructive,
      'external': false,
      'expires_at': '2026-12-26T10:00:00-03:00',
    },
  ];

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
    const needsCode = {'detail': 'Confirme o código.', 'code': 'reauthentication_required'};
    if (path == Paths.stop) {
      if (method == 'DELETE' && !recentCode) return (403, needsCode);
      stoppedAt = method == 'POST' ? _now() : null;
      return (204, null);
    }
    if (path.startsWith('${Paths.actions}/')) {
      if (pending.single['destructive'] == true && !recentCode) return (403, needsCode);
      pending = [];
      return (200, <String, Object>{});
    }
    if (path == Paths.tasks('pessoal') && blocked) return (404, {'detail': 'Não encontrado.'});
    if (path == Paths.tasks('pessoal') && method == 'POST') {
      final known = tasks.where((t) => t['client_id'] == body['client_id']).firstOrNull;
      if (known != null) return (200, known);
      return (201, addTask(body['title'] as String)..['client_id'] = body['client_id']);
    }
    if (path.startsWith('/api/v1/tasks/')) {
      final task = tasks.where((t) => path.endsWith(t['id'] as String)).firstOrNull;
      if (task == null) return (404, {'detail': 'Não encontrado.'});
      if (task['updated_at'] != body['seen']) {
        return (409, {'detail': 'A tarefa mudou em outro aparelho.', 'code': 'task_changed'});
      }
      task['updated_at'] = _now();
      task['done_at'] = body['done'] == true ? task['updated_at'] : null;
      return (200, task);
    }
    return switch (path) {
      '/api/v1/me' => (200, {'email': 'dono@example.com'}),
      Paths.status => (200, {'unread': 0, 'pending': pending.length, 'stopped_at': stoppedAt}),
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
              {'label': 'GitHub', 'state': 'indisponivel', 'detail': 'Sem resposta.'},
            ],
            'sections': [
              {
                'label': 'Prazos',
                'items': [
                  {'title': 'Enviar proposta', 'context': 'Pessoal', 'detail': 'Vence hoje'},
                  {'title': 'Assunto interno', 'context': 'Reservado', 'detail': 'Vence hoje'},
                ],
              },
            ],
          },
        },
      ),
      _ when path == Paths.tasks('reservado') => (
        200,
        [
          {'id': 'r', 'title': 'Tarefa interna', 'updated_at': 'x', 'done_at': null},
        ],
      ),
      _ when path == Paths.tasks('pessoal') => (200, tasks),
      _ => (404, {'detail': 'Não encontrado.'}),
    };
  }
}

Future<AppState> signedIn(FakeServer server, Store store) async {
  final state = AppState(store: store, client: server.client);
  await state.open();
  await state.login('dephus.exemplo.com.br', 'dono@example.com', 'certa');
  await state.submitCode('123456');
  return state;
}
