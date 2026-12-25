/// O que fica no aparelho, sempre cifrado: Keystore no Android, Keychain no iPhone.
library;

import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

abstract class Store {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
  Future<void> clear();

  Future<dynamic> readJson(String key) async {
    final text = await read(key);
    try {
      return text == null ? null : jsonDecode(text);
    } on FormatException {
      return null; // gravação interrompida: vale como vazio
    }
  }

  Future<void> writeJson(String key, Object? value) =>
      write(key, jsonEncode(value));
}

class SecureStore extends Store {
  static const _storage = FlutterSecureStorage(
    // Não vai para o backup do iCloud nem para outro aparelho.
    iOptions: IOSOptions(
      accessibility: KeychainAccessibility.unlocked_this_device,
    ),
  );

  @override
  Future<String?> read(String key) => _storage.read(key: key);
  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);
  @override
  Future<void> delete(String key) => _storage.delete(key: key);
  @override
  Future<void> clear() => _storage.deleteAll();
}

/// Para testes.
class MemoryStore extends Store {
  final values = <String, String>{};

  @override
  Future<String?> read(String key) async => values[key];
  @override
  Future<void> write(String key, String value) async => values[key] = value;
  @override
  Future<void> delete(String key) async => values.remove(key);
  @override
  Future<void> clear() async => values.clear();
}
