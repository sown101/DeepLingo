import 'package:flutter/services.dart';

/// The system picker owns the destination; no storage permission or provider key.
class DataExportSaver {
  const DataExportSaver();
  static const channel = MethodChannel('deeplingo/export');
  Future<bool> save(String json) async =>
      await channel.invokeMethod<bool>('saveExport', {
        'filename': 'deeplingo-my-data.json',
        'json': json,
      }) ??
      false;
}
