/// Escolha de um arquivo do aparelho para anexar ao chat.
library;

import 'dart:io';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart';

import 'api.dart';

typedef Picked = ({String name, Uint8List bytes});

/// O que o Dephus sabe ler. O servidor confere de novo.
const _readable = XTypeGroup(
  label: 'Documentos',
  extensions: ['pdf', 'docx', 'md', 'txt', 'csv'],
  mimeTypes: [
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'text/markdown',
    'text/plain',
    'text/csv',
    'text/comma-separated-values',
  ],
  uniformTypeIdentifiers: [
    'com.adobe.pdf',
    'org.openxmlformats.wordprocessingml.document',
    'net.daringfireball.markdown',
    'public.plain-text',
    'public.comma-separated-values-text',
  ],
);

const _limit = 10 * 1024 * 1024;

Future<Picked?> pickFile() async {
  final file = await openFile(acceptedTypeGroups: const [_readable]);
  if (file == null) return null;
  try {
    if (await file.length() > _limit) {
      throw const ApiError(400, 'size', 'O arquivo passa de 10 MB.');
    }
    return (name: file.name, bytes: await file.readAsBytes());
  } finally {
    // O sistema entrega uma cópia sem cifra na pasta temporária do aplicativo.
    const phones = {TargetPlatform.android, TargetPlatform.iOS};
    if (!kIsWeb &&
        phones.contains(defaultTargetPlatform) &&
        file.path.isNotEmpty) {
      try {
        await File(file.path).delete();
      } on FileSystemException {
        // já não existe
      }
    }
  }
}
