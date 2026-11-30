package app.yume.studio.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import app.yume.studio.data.GalleryShot
import app.yume.studio.data.QueuedJob
import app.yume.studio.data.StudioModel

private val tabs = listOf("create" to "Create", "queue" to "Queue", "gallery" to "Gallery", "characters" to "Characters", "settings" to "Settings")

@Composable
fun SeeyeeApp(model: StudioModel = viewModel()) {
    val nav = rememberNavController()
    val current = nav.currentBackStackEntryAsState().value?.destination?.route
    Scaffold(
        containerColor = Navy,
        bottomBar = {
            NavigationBar(containerColor = NavyCard) {
                tabs.forEach { (route, label) ->
                    NavigationBarItem(
                        selected = current == route,
                        onClick = {
                            nav.navigate(route) {
                                popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        },
                        label = { Text(label) },
                        icon = {},
                    )
                }
            }
        },
    ) { padding ->
        NavHost(nav, startDestination = "create", modifier = Modifier.padding(padding)) {
            composable("create") { CreateScreen(model) { nav.navigate("queue") } }
            composable("queue") { QueueScreen(model) }
            composable("gallery") { GalleryScreen(model) }
            composable("characters") { CharactersScreen() }
            composable("settings") { SettingsScreen(model) }
        }
    }
}

@Composable
private fun CreateScreen(model: StudioModel, onQueued: () -> Unit) {
    val tick = model.revision
    LaunchedEffect(model.serverUrl) { if (model.serverUrl.isNotBlank()) model.refreshHealth() }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Seeyee Anime Studio", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        StatusChip(model)
        if (model.error != null) {
            Text(model.error ?: "", color = MaterialTheme.colorScheme.error)
            TextButton(onClick = { model.refreshHealth() }) { Text("Retry") }
        }
        Field("Prompt", model.prompt) { model.prompt = it }
        Field("Clothes", model.clothes) { model.clothes = it }
        Field("Extra", model.extra) { model.extra = it }
        Disclosure("Quality", model.quality) { model.quality = it }
        Disclosure("Negative", model.negative) { model.negative = it }
        Text("LoRAs ${model.loras.size}/10", color = if (tick >= 0) Faint else Faint)
        model.loras.forEachIndexed { index, card ->
            Column(Modifier.fillMaxWidth().background(NavyCard, RoundedCornerShape(16.dp)).padding(12.dp)) {
                Field("LoRA file", card.name) { card.name = it; model.revision += 1 }
                Text("Weight ${"%.2f".format(card.weight)}")
                Slider(value = card.weight, onValueChange = { card.weight = it; model.revision += 1 }, valueRange = 0f..1.5f)
                Field("Trigger words", card.triggers) { card.triggers = it }
                TextButton(onClick = { model.loras.removeAt(index) }) { Text("Remove") }
            }
        }
        TextButton(onClick = { model.addLora() }) { Text("Add LoRA") }
        Button(onClick = { model.generate(); onQueued() }, modifier = Modifier.fillMaxWidth()) { Text("Generate") }
    }
}

@Composable
private fun StatusChip(model: StudioModel) {
    Row(
        Modifier.background(NavyCard, RoundedCornerShape(999.dp)).clickable { model.refreshHealth() }.padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(model.statusLabel, color = Sakura, fontWeight = FontWeight.Bold)
        Spacer(Modifier.padding(4.dp))
        Text(model.statusDetail, color = Faint)
    }
}

@Composable
private fun QueueScreen(model: StudioModel) {
    val revision = model.revision
    if (model.queue.isEmpty()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("No jobs yet.", color = Faint) }
        return
    }
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        items(model.queue, key = { "${it.id}-$revision" }) { job -> JobCard(job, model) }
    }
}

@Composable
private fun JobCard(job: QueuedJob, model: StudioModel) {
    Column(Modifier.fillMaxWidth().background(NavyCard, RoundedCornerShape(16.dp)).padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(job.title, fontWeight = FontWeight.Bold)
        Text(job.status.replaceFirstChar { it.uppercase() }, color = Sakura)
        LinearProgressIndicator(progress = { job.progress.coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth(), color = Sakura)
        val eta = job.etaSeconds?.let { "About ${it}s left" } ?: "Step ${job.step}/${job.steps}"
        Text(eta, color = Faint)
        if (job.error != null) Text(job.error ?: "", color = MaterialTheme.colorScheme.error)
        Row {
            if (job.status == "queued" || job.status == "running") TextButton(onClick = { model.cancel(job) }) { Text("Cancel") }
            if (job.status == "failed" || job.status == "cancelled") TextButton(onClick = { model.retry(job) }) { Text("Retry") }
        }
    }
}

@Composable
private fun GalleryScreen(model: StudioModel) {
    var favorites by remember { mutableStateOf(false) }
    val shots = if (favorites) model.gallery.filter { it.favorite } else model.gallery
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Row {
            FilterChip(selected = !favorites, onClick = { favorites = false }, label = { Text("All") })
            Spacer(Modifier.padding(4.dp))
            FilterChip(selected = favorites, onClick = { favorites = true }, label = { Text("Favorites") })
        }
        if (shots.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text(if (favorites) "No favorites yet." else "Pictures you generate show up here.", color = Faint) }
        } else {
            LazyVerticalGrid(columns = GridCells.Adaptive(140.dp), verticalArrangement = Arrangement.spacedBy(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(shots, key = { it.id }) { shot ->
                    val bitmap = remember(shot.file) { model.bitmap(shot.file) }
                    Box(Modifier.height(180.dp).background(NavyCard, RoundedCornerShape(12.dp)).clickable { model.selected = shot }) {
                        if (bitmap != null) Image(bitmap.asImageBitmap(), null, Modifier.fillMaxSize())
                    }
                }
            }
        }
    }
    val selected = model.selected
    if (selected != null) Detail(selected, model)
}

@Composable
private fun Detail(shot: GalleryShot, model: StudioModel) {
    val context = LocalContext.current
    Column(Modifier.fillMaxSize().background(Navy).padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        val bitmap = remember(shot.file) { model.bitmap(shot.file) }
        if (bitmap != null) Image(bitmap.asImageBitmap(), null, Modifier.fillMaxWidth().height(360.dp))
        Text("Seed ${shot.seed}", fontWeight = FontWeight.Bold)
        Text(shot.settings, color = Faint)
        Row {
            TextButton(onClick = { model.toggleFavorite(shot) }) {
                androidx.compose.material3.Icon(if (shot.favorite) Icons.Filled.Favorite else Icons.Outlined.FavoriteBorder, null, tint = Sakura)
                Text(if (shot.favorite) "Favorited" else "Favorite")
            }
            TextButton(onClick = {
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("settings", shot.settings))
            }) { Text("Copy settings") }
            TextButton(onClick = { model.remix(shot) }) { Text("Remix") }
        }
        TextButton(onClick = { model.selected = null }) { Text("Close") }
    }
}

@Composable
private fun CharactersScreen() {
    Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Characters", style = MaterialTheme.typography.headlineSmall)
        Text("Coming soon. Named characters you can call with @Name will live here.", color = Faint)
    }
}

@Composable
private fun SettingsScreen(model: StudioModel) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Settings", style = MaterialTheme.typography.headlineSmall)
        Text("Server mode", color = Faint)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("Home", "Cloud", "Auto").forEach { choice ->
                FilterChip(selected = model.mode == choice, onClick = { model.mode = choice; model.saveSettings(); model.refreshHealth() }, label = { Text(choice) })
            }
        }
        Field("Idle shutdown (minutes)", model.idleMinutes) { model.idleMinutes = it.filter { ch -> ch.isDigit() } }
        Field("Server URL", model.serverUrl) { model.serverUrl = it }
        Field("API key", model.apiKey) { model.apiKey = it }
        Button(onClick = { model.saveSettings(); model.refreshHealth() }) { Text("Save and check") }
        if (model.error != null) {
            Text(model.error ?: "", color = MaterialTheme.colorScheme.error)
            TextButton(onClick = { model.refreshHealth() }) { Text("Retry") }
        }
        Text("About", fontWeight = FontWeight.Bold)
        Text("Seeyee Anime Studio", color = Sakura)
        Text("Version 2.0.0-m0 · versionCode 100", color = Faint)
        Text("Image generation only. The phone sends a job and waits for the picture. It does not draw on the device.", color = Faint)
    }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit) {
    OutlinedTextField(value = value, onValueChange = onChange, label = { Text(label) }, modifier = Modifier.fillMaxWidth())
}

@Composable
private fun Disclosure(label: String, value: String, onChange: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    TextButton(onClick = { open = !open }) { Text(if (open) "Hide $label" else label) }
    if (open) Field(label, value, onChange)
}
