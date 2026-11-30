package app.yume.studio.data

import android.app.Application
import android.content.Context
import android.graphics.BitmapFactory
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

data class LoraDraft(val key: Int, var name: String, var weight: Float, var triggers: String)

data class QueuedJob(
    val id: String,
    val title: String,
    var status: String,
    var progress: Float,
    var step: Int,
    var steps: Int,
    var etaSeconds: Int?,
    var error: String?,
    val retry: JSONObject,
)

data class GalleryShot(
    val id: String,
    val file: String,
    val seed: Int,
    val settings: String,
    val prompt: String,
    val clothes: String,
    val extra: String,
    val quality: String,
    val negative: String,
    var favorite: Boolean,
)

class StudioModel(app: Application) : AndroidViewModel(app) {
    private val prefs = app.getSharedPreferences("seeyee", Context.MODE_PRIVATE)
    private val api = StudioApi()
    private val pictures = File(app.filesDir, "gallery").apply { mkdirs() }
    private var poll: Job? = null

    var mode by mutableStateOf(prefs.getString("mode", "Auto") ?: "Auto")
    var idleMinutes by mutableStateOf(prefs.getInt("idle", 20).toString())
    var serverUrl by mutableStateOf(prefs.getString("url", "") ?: "")
    var apiKey by mutableStateOf(prefs.getString("key", "") ?: "")
    var prompt by mutableStateOf("")
    var clothes by mutableStateOf("")
    var extra by mutableStateOf("")
    var quality by mutableStateOf("masterpiece, best quality, amazing quality")
    var negative by mutableStateOf("bad quality, worst quality, worst detail, sketch, censor")
    var statusLabel by mutableStateOf("Offline")
    var statusDetail by mutableStateOf("Add a server URL in Settings.")
    var busy by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)
    var revision by mutableStateOf(0)
    val loras = mutableStateListOf<LoraDraft>()
    val queue = mutableStateListOf<QueuedJob>()
    val gallery = mutableStateListOf<GalleryShot>()
    var selected by mutableStateOf<GalleryShot?>(null)

    fun saveSettings() {
        prefs.edit()
            .putString("mode", mode)
            .putInt("idle", idleMinutes.toIntOrNull() ?: 20)
            .putString("url", serverUrl.trim())
            .putString("key", apiKey)
            .apply()
    }

    fun refreshHealth() {
        viewModelScope.launch {
            busy = true
            error = null
            statusLabel = "Starting"
            val result = withContext(Dispatchers.IO) {
                runCatching { api.health(serverUrl, apiKey) }
            }
            busy = false
            result.onSuccess { health ->
                statusLabel = if (health.ready) if (mode == "Cloud") "Salad" else "Home" else "Starting"
                statusDetail = listOf(health.reason, health.checkpoint, health.freeVram).filter { it.isNotBlank() }.joinToString(" · ")
            }.onFailure { caught ->
                statusLabel = "Offline"
                statusDetail = caught.message ?: "The server did not answer."
                error = statusDetail
            }
        }
    }

    fun addLora() {
        if (loras.size >= 10) {
            error = "You can use up to 10 LoRAs."
            return
        }
        loras.add(LoraDraft(loras.size + 1, "", 0.8f, ""))
    }

    fun generate() {
        error = null
        val payload = JSONObject()
            .put("prompt", prompt)
            .put("clothes", clothes)
            .put("extra", extra)
            .put("quality", quality)
            .put("negative", negative)
            .put("seed", -1)
            .put("loras", loraArray(loras))
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { api.enqueue(serverUrl, apiKey, payload) } }
            result.onSuccess { id ->
                queue.add(0, QueuedJob(id, prompt.ifBlank { "Picture" }, "queued", 0f, 0, 28, null, null, payload))
                ensurePolling()
            }.onFailure { error = it.message ?: "The job was not queued." }
        }
    }

    fun cancel(job: QueuedJob) {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { api.cancel(serverUrl, apiKey, job.id) }
        }
    }

    fun retry(job: QueuedJob) {
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { api.enqueue(serverUrl, apiKey, job.retry) } }
            result.onSuccess { id ->
                queue.add(0, job.copy(id = id, status = "queued", progress = 0f, step = 0, error = null))
                ensurePolling()
            }.onFailure { error = it.message ?: "Retry did not start." }
        }
    }

    fun toggleFavorite(shot: GalleryShot) {
        shot.favorite = !shot.favorite
        val index = gallery.indexOfFirst { it.id == shot.id }
        if (index >= 0) gallery[index] = shot.copy()
    }

    fun remix(shot: GalleryShot) {
        prompt = shot.prompt
        clothes = shot.clothes
        extra = shot.extra
        quality = shot.quality
        negative = shot.negative
        selected = null
    }

    private fun ensurePolling() {
        if (poll?.isActive == true) return
        poll = viewModelScope.launch(Dispatchers.IO) {
            while (isActive) {
                val pending = queue.filter { it.status == "queued" || it.status == "running" }
                if (pending.isEmpty()) break
                pending.forEach { card ->
                    val remote = runCatching { api.job(serverUrl, apiKey, card.id) }.getOrNull() ?: return@forEach
                    card.status = remote.status
                    card.progress = remote.progress
                    card.step = remote.step
                    card.steps = remote.steps
                    card.etaSeconds = remote.etaSeconds
                    card.error = remote.error
                    val index = queue.indexOfFirst { it.id == card.id }
                    if (index >= 0) queue[index] = card.copy()
                    revision += 1
                    if (remote.status == "done" && gallery.none { it.id == remote.id }) {
                        val bytes = runCatching { api.imagePng(serverUrl, apiKey, remote.id) }.getOrElse { caught ->
                            card.error = caught.message ?: "The picture could not be downloaded."
                            null
                        }
                        if (bytes != null) {
                            val file = File(pictures, "${remote.id}.png")
                            file.writeBytes(bytes)
                            gallery.add(0, GalleryShot(remote.id, file.absolutePath, remote.seed, remote.parameters, prompt, clothes, extra, quality, negative, false))
                        }
                    }
                }
                delay(1000)
            }
        }
    }

    fun bitmap(path: String) = BitmapFactory.decodeFile(path)
}
