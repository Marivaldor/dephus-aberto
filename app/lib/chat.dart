/// Rascunho de uma pergunta e acompanhamento da resposta em tempo real.
library;

import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';

import 'api.dart';
import 'state.dart';

/// Arquivo já guardado no servidor e pronto para ir com a pergunta.
typedef Attached = ({String id, String name});

/// Pergunta ainda não confirmada pelo servidor. Só sai do aparelho quando o dono toca em enviar.
class Draft {
  Draft({
    required this.context,
    this.conversation,
    this.text = '',
    this.files = const [],
    String? code,
    this.tried = false,
  }) : code = code ?? newId();

  factory Draft.fromJson(Map<String, dynamic> row) => Draft(
    context: row['context'] as String,
    conversation: row['conversation'] as String?,
    text: row['text'] as String,
    files: [
      for (final file in (row['files'] as List).cast<Map>())
        (id: file['id'] as String, name: file['name'] as String),
    ],
    code: row['code'] as String,
    tried: row['tried'] as bool,
  );

  final String context;

  /// Nulo quando a pergunta começa uma conversa.
  final String? conversation;
  String text;
  List<Attached> files;

  /// Identifica a pergunta no servidor: enviar de novo com o mesmo código não a repete.
  String code;

  /// Já saiu uma vez, sem confirmação. Pode ter chegado.
  bool tried;

  static String keyOf(String context, String? conversation) =>
      conversation ?? 'nova $context';

  String get key => keyOf(context, conversation);
  bool get isEmpty => text.trim().isEmpty && files.isEmpty;

  void edit({String? text, List<Attached>? files}) {
    if ((text ?? this.text) == this.text && files == null) return;
    this.text = text ?? this.text;
    this.files = files ?? this.files;
    if (tried) {
      code = newId(); // é outra pergunta: a anterior pode já estar na conversa
      tried = false;
    }
  }

  Map<String, dynamic> toJson() => {
    'context': context,
    'conversation': conversation,
    'text': text,
    'files': [
      for (final file in files) {'id': file.id, 'name': file.name},
    ],
    'code': code,
    'tried': tried,
  };
}

/// Resposta sendo escrita. Perdeu a conexão: volta do último trecho recebido.
class LiveReply extends ChangeNotifier {
  LiveReply({
    required this.id,
    required this._events,
    required this._onLost,
    required this._onDone,
  }) {
    unawaited(_follow());
  }

  final String id;
  final Stream<ReplyEvent> Function(String last, Future<void> stop) _events;
  final VoidCallback _onLost;
  final VoidCallback _onDone;

  String text = '';
  String tool = '';

  final _stop = Completer<void>();
  Timer? _timer;
  Completer<void>? _pause;

  Future<void> _follow() async {
    var last = '', wait = 1;
    while (!_stop.isCompleted) {
      try {
        await for (final event in _events(last, _stop.future)) {
          if (_stop.isCompleted) return;
          if (event.id.isNotEmpty) last = event.id;
          wait = 1;
          switch (event.name) {
            case 'delta':
              text += event.data;
              tool = '';
            case 'reset':
              text = tool = '';
            case 'tool':
              tool = event.data;
            case 'done':
              return _onDone();
          }
          notifyListeners();
        }
      } on ApiError catch (error) {
        if (_stop.isCompleted) return;
        if (!error.offline && error.status < 500) return _onDone();
        _onLost();
      }
      if (_stop.isCompleted) return;
      final pause = _pause = Completer<void>();
      _timer = Timer(Duration(seconds: wait), pause.complete);
      await pause.future;
      wait = min(wait * 2, 15);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    if (!_stop.isCompleted) _stop.complete();
    if (_pause case final pause? when !pause.isCompleted) pause.complete();
    super.dispose();
  }
}
