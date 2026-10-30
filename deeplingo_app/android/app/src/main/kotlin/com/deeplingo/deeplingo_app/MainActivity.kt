package com.deeplingo.deeplingo_app

import android.app.Activity
import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var exportResult: MethodChannel.Result? = null
    private var exportJson: String? = null
    private val exportRequest = 4123

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "deeplingo/export")
            .setMethodCallHandler { call, result ->
                if (call.method != "saveExport") {
                    result.notImplemented()
                    return@setMethodCallHandler
                }
                val json = call.argument<String>("json")
                if (json == null || exportResult != null) {
                    result.error("export_unavailable", "The export cannot be saved right now.", null)
                    return@setMethodCallHandler
                }
                exportResult = result
                exportJson = json
                try {
                    startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "application/json"
                        putExtra(Intent.EXTRA_TITLE, "deeplingo-my-data.json")
                    }, exportRequest)
                } catch (_: Exception) {
                    exportResult = null
                    exportJson = null
                    result.error("export_unavailable", "The save picker could not be opened.", null)
                }
            }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != exportRequest) return
        val result = exportResult ?: return
        val json = exportJson
        exportResult = null
        exportJson = null
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null || json == null) {
            result.success(false)
            return
        }
        Thread {
            try {
                val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("No export destination")
                output.use { it.write(json.toByteArray(Charsets.UTF_8)) }
                runOnUiThread { result.success(true) }
            } catch (_: Exception) {
                runOnUiThread { result.error("export_failed", "The export could not be saved.", null) }
            }
        }.start()
    }

    override fun onDestroy() {
        exportResult?.error("export_cancelled", "The save picker was closed.", null)
        exportResult = null
        exportJson = null
        super.onDestroy()
    }
}
