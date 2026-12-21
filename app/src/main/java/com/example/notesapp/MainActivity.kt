package com.example.notesapp

import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import com.example.notesapp.ui.AppViewModel
import com.example.notesapp.ui.AuthScreen
import com.example.notesapp.ui.NoteEditorScreen
import com.example.notesapp.ui.NotesScreen
import com.example.notesapp.ui.theme.NotesappTheme

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // FLAG_SECURE: blokir screenshot, screen recording/cast, dan thumbnail di recent apps.
        // Semua layar aplikasi ini memuat data sensitif (password, isi catatan), jadi dipasang di level Activity.
        // Dialog dan menu Compose ikut terlindungi (securePolicy bawaan = Inherit).
        if (BuildConfig.SECURE_SCREENS) {
            window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        }
        enableEdgeToEdge()
        setContent {
            NotesappTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    when {
                        !vm.loggedIn -> AuthScreen(vm)
                        vm.editorOpen -> NoteEditorScreen(vm)
                        else -> NotesScreen(vm)
                    }
                }
            }
        }
    }
}
