/// Conversa com o servidor do Dephus. A sessão é a mesma da web, mas o código dela vai em um
/// cabeçalho, porque o aplicativo não usa cookies.
library;

import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

class ApiError implements Exception {
  const ApiError(this.status, this.code, this.message);

  /// Zero quando o servidor não respondeu.
  final int status;
  final String code;
  final String message;

  bool get offline => status == 0;
  bool get ended => status == 401 || status == 410;
  bool get needsCode => code == 'reauthentication_required';

  @override
  String toString() => message;
}

/// Confere o endereço digitado. Sem HTTPS, só o próprio aparelho ou o emulador.
Uri? serverAddress(String text) {
  final typed = text.trim();
  final uri = Uri.tryParse(typed.contains('://') ? typed : 'https://$typed');
  if (uri == null || uri.host.isEmpty || uri.userInfo.isNotEmpty) return null;
  final here = {'localhost', '127.0.0.1', '10.0.2.2'}.contains(uri.host);
  if (uri.scheme != 'https' && !(uri.scheme == 'http' && here)) return null;
  return Uri(scheme: uri.scheme, host: uri.host, port: uri.hasPort ? uri.port : null);
}

class Api {
  Api(this.client, {required this.server, this.token = ''});

  static const _auth = '/_allauth/app/v1';
  static const _timeout = Duration(seconds: 20);

  final http.Client client;
  final Uri server;
  String token;

  Future<dynamic> get(String path) => send('GET', path);

  Future<dynamic> send(String method, String path, [Object? body]) async {
    final request = http.Request(method, server.replace(path: path))
      ..followRedirects = false
      ..headers.addAll({
        'Accept': 'application/json',
        'User-Agent': 'Dephus aplicativo',
        if (token.isNotEmpty) 'X-Session-Token': token,
      });
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    final http.Response answer;
    try {
      answer = await http.Response.fromStream(await client.send(request).timeout(_timeout))
          .timeout(_timeout);
    } on Exception {
      throw const ApiError(0, 'network', 'Sem conexão com o Dephus.');
    }
    final data = _decode(answer);
    if (data case {'meta': {'session_token': final String fresh}}) {
      token = fresh;
    }
    if (answer.statusCode >= 200 && answer.statusCode < 300) return data;
    throw _error(answer.statusCode, data);
  }

  static dynamic _decode(http.Response answer) {
    try {
      return jsonDecode(utf8.decode(answer.bodyBytes));
    } on FormatException {
      return null;
    }
  }

  static ApiError _error(int status, dynamic data) {
    var code = '', text = 'Não foi possível concluir. Tente novamente.';
    if (status == 429) {
      text = 'Muitas tentativas. Aguarde alguns minutos.';
    } else if (data case {'errors': [{'message': final String found}, ...]}) {
      text = found;
    } else if (data case {'detail': final String found}) {
      text = found;
    } else if (data is Map) {
      for (final value in data.values) {
        if (value case [final String found, ...]) {
          text = found;
          break;
        }
      }
    }
    if (data case {'code': final String found}) code = found;
    if (status >= 500) text = 'O Dephus não conseguiu responder. Tente em instantes.';
    return ApiError(status, code, text);
  }

  /// Verdadeiro quando ainda falta o código do segundo fator.
  Future<bool> login(String email, String password) async {
    token = '';
    try {
      await send('POST', '$_auth/auth/login', {'email': email, 'password': password});
      return false;
    } on ApiError catch (error) {
      if (error.status == 401 && token.isNotEmpty) return true;
      rethrow;
    }
  }

  Future<void> submitCode(String code) =>
      send('POST', '$_auth/auth/2fa/authenticate', {'code': code});

  /// Prova recente do segundo fator, pedida antes de uma alteração sensível.
  Future<void> confirmCode(String code) =>
      send('POST', '$_auth/auth/2fa/reauthenticate', {'code': code});

  Future<void> logout() async {
    try {
      await send('DELETE', '$_auth/auth/session');
    } on ApiError catch (error) {
      if (!error.ended) rethrow; // é assim que o servidor confirma a saída
    }
  }
}
