package app.dephus.dephus

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "dephus/avisos")
            .setMethodCallHandler { call, result ->
                val app = application as DephusApplication
                when (call.method) {
                    "guardar" -> {
                        app.keep(call.arguments<Map<String, String>>().orEmpty())
                        result.success(null)
                    }
                    "apagar" -> {
                        app.keep(emptyMap())
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
    }
}
