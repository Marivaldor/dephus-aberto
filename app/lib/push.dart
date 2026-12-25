/// Notificações com o aplicativo fechado, pelo projeto do Firebase que pertence ao dono.
///
/// O aviso traz só a quantidade. O assunto é lido do servidor, com o aplicativo aberto.
library;

import 'dart:async';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/services.dart';

/// Por que não foi possível ligar. O texto é mostrado ao dono.
class PushError implements Exception {
  const PushError(this.message);

  final String message;
}

abstract class Push {
  /// No iPhone faltam a conta de desenvolvedor da Apple e a chave de notificações.
  bool get supported;

  /// Registra este aparelho no projeto e devolve o código dele. Com `ask`, pede a permissão.
  Future<String> enable(Map<String, dynamic> options, {required bool ask});

  Future<void> disable();

  /// Chegou um aviso com o aplicativo aberto, quando o sistema não mostra nada.
  Stream<void> get arrived;
}

class FirebasePush implements Push {
  static const _native = MethodChannel('dephus/avisos');
  static const _limit = Duration(seconds: 30);

  @override
  bool get supported => Platform.isAndroid;

  @override
  Future<String> enable(
    Map<String, dynamic> options, {
    required bool ask,
  }) async {
    // O Android precisa destes dados para mostrar um aviso sem abrir o aplicativo.
    await _native.invokeMethod<void>('guardar', options);
    try {
      await Firebase.initializeApp(
        options: FirebaseOptions(
          apiKey: options['apiKey'] as String,
          appId: options['appId'] as String,
          messagingSenderId: options['messagingSenderId'] as String,
          projectId: options['projectId'] as String,
        ),
      );
      final messaging = FirebaseMessaging.instance;
      final now = ask
          ? await messaging.requestPermission()
          : await messaging.getNotificationSettings();
      if (now.authorizationStatus != AuthorizationStatus.authorized) {
        throw const PushError(
          'O Android não permitiu. Libere as notificações do Dephus nos ajustes do aparelho.',
        );
      }
      final code = messaging.onRegistered.first.timeout(_limit);
      code.ignore(); // se o registro falhar antes, o erro que vale é o dele
      await messaging.register().timeout(_limit);
      return await code;
    } on TimeoutException {
      throw const PushError(
        'O Google não respondeu. Confira a internet e tente de novo.',
      );
    } on FirebaseException catch (error) {
      throw PushError(
        error.code == 'duplicate-app'
            ? 'O projeto do Firebase mudou. Feche o aplicativo e abra de novo.'
            : 'O Google não registrou este aparelho. Ele precisa do Google Play Services.',
      );
    }
  }

  @override
  Future<void> disable() async {
    if (!supported) return;
    await _native.invokeMethod<void>('apagar');
    if (Firebase.apps.isEmpty) return;
    try {
      await FirebaseMessaging.instance.unregister().timeout(_limit);
    } on Exception {
      return; // sem rede: o servidor já não envia, porque a sessão terminou
    }
  }

  @override
  Stream<void> get arrived => FirebaseMessaging.onMessage;
}
