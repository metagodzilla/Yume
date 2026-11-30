package app.yume.studio.data

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class HealthReport(
    val ready: Boolean,
    val reason: String,
    val version: String,
    val checkpoint: String,
    val freeVram: String,
)

data class RemoteJob(
    val id: String,
    val status: String,
    val progress: Float,
    val step: Int,
    val steps: Int,
    val seed: Int,
    val error: String?,
    val etaSeconds: Int?,
    val parameters: String,
)

class StudioApi {
    private val client = OkHttpClient.Builder()
        .callTimeout(20, TimeUnit.SECONDS)
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()
    private val images = client.newBuilder()
        .callTimeout(60, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    fun health(baseUrl: String, apiKey: String): HealthReport {
        val body = JSONObject(get(baseUrl, apiKey, "/health"))
        val checkpoint = body.optJSONObject("checkpoint")?.optString("name").orEmpty()
        val vram = if (body.isNull("free_vram_mb")) "unknown" else "${body.optInt("free_vram_mb")} MB free"
        return HealthReport(
            ready = body.optBoolean("ready"),
            reason = body.optString("reason").ifBlank { "The server did not say why." },
            version = body.optString("version"),
            checkpoint = checkpoint,
            freeVram = vram,
        )
    }

    fun enqueue(baseUrl: String, apiKey: String, payload: JSONObject): String {
        val raw = post(baseUrl, apiKey, "/jobs", payload)
        return JSONObject(raw).getString("id")
    }

    fun job(baseUrl: String, apiKey: String, id: String): RemoteJob {
        val body = JSONObject(get(baseUrl, apiKey, "/jobs/$id"))
        return RemoteJob(
            id = body.getString("id"),
            status = body.optString("status"),
            progress = body.optDouble("progress").toFloat(),
            step = body.optInt("step"),
            steps = body.optInt("steps"),
            seed = body.optInt("seed"),
            error = body.optString("error").ifBlank { null },
            etaSeconds = if (body.isNull("eta_seconds")) null else body.optInt("eta_seconds"),
            parameters = body.optString("parameters"),
        )
    }

    fun imagePng(baseUrl: String, apiKey: String, id: String): ByteArray {
        val request = Request.Builder().url(join(baseUrl, "/jobs/$id/image")).headers(apiKey).get().build()
        images.newCall(request).execute().use { response ->
            val bytes = response.body?.bytes() ?: byteArrayOf()
            if (!response.isSuccessful) {
                val detail = runCatching { org.json.JSONObject(bytes.toString(Charsets.UTF_8)).optString("detail") }.getOrDefault("")
                throw IllegalStateException(detail.ifBlank { "The picture download returned HTTP ${response.code}." })
            }
            return bytes
        }
    }

    fun cancel(baseUrl: String, apiKey: String, id: String) {
        post(baseUrl, apiKey, "/jobs/$id/cancel", JSONObject())
    }

    private fun get(baseUrl: String, apiKey: String, path: String): String {
        val request = Request.Builder().url(join(baseUrl, path)).headers(apiKey).get().build()
        return execute(request)
    }

    private fun post(baseUrl: String, apiKey: String, path: String, body: JSONObject): String {
        val request = Request.Builder()
            .url(join(baseUrl, path))
            .headers(apiKey)
            .post(body.toString().toRequestBody(JSON))
            .build()
        return execute(request)
    }

    private fun execute(request: Request): String {
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                val detail = runCatching { JSONObject(text).optString("detail") }.getOrDefault("")
                throw IllegalStateException(detail.ifBlank { "The server returned HTTP ${response.code}." })
            }
            return text
        }
    }

    private fun Request.Builder.headers(apiKey: String): Request.Builder {
        if (apiKey.isNotBlank()) header("X-Api-Key", apiKey)
        return this
    }

    private fun join(baseUrl: String, path: String): String {
        return baseUrl.trim().trimEnd('/') + path
    }

    companion object {
        private val JSON = "application/json".toMediaType()
    }
}

fun loraArray(cards: List<LoraDraft>): JSONArray {
    val array = JSONArray()
    cards.filter { it.name.isNotBlank() }.forEach { card ->
        array.put(
            JSONObject()
                .put("name", card.name)
                .put("filename", card.name)
                .put("weight", card.weight.toDouble())
                .put("triggers", card.triggers),
        )
    }
    return array
}
