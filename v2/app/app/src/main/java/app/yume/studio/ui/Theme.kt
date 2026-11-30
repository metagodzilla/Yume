package app.yume.studio.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Navy = Color(0xFF0E1525)
val NavyCard = Color(0xFF162033)
val Sakura = Color(0xFFF4A7C1)
val Ink = Color(0xFFF4F1F4)
val Faint = Color(0xFFB7B0BC)

private val scheme = darkColorScheme(
    primary = Sakura,
    onPrimary = Navy,
    background = Navy,
    onBackground = Ink,
    surface = NavyCard,
    onSurface = Ink,
    secondary = Sakura,
    error = Color(0xFFFFB4AB),
)

@Composable
fun SeeyeeTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = scheme, content = content)
}
