package app.yume.studio

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import app.yume.studio.ui.SeeyeeApp
import app.yume.studio.ui.SeeyeeTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            SeeyeeTheme {
                SeeyeeApp()
            }
        }
    }
}
