package com.example.notesapp.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.notesapp.data.ApiClient
import com.example.notesapp.data.AuthRequest
import com.example.notesapp.data.ErrorBody
import com.example.notesapp.data.Note
import com.example.notesapp.data.NoteRequest
import com.example.notesapp.data.PinRequest
import com.google.gson.Gson
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.io.IOException

class AppViewModel : ViewModel() {

    // ---- Sesi ----
    var loggedIn by mutableStateOf(ApiClient.tokenStore.token != null)
        private set
    var email by mutableStateOf(ApiClient.tokenStore.email.orEmpty())
        private set

    // ---- Data catatan ----
    var notes by mutableStateOf<List<Note>>(emptyList())
        private set
    var query by mutableStateOf("")

    // ---- Status UI ----
    var loading by mutableStateOf(false)
        private set
    var refreshing by mutableStateOf(false)
        private set
    var saving by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)

    var editorOpen by mutableStateOf(false)
        private set
    var editingNote by mutableStateOf<Note?>(null)
        private set

    val serverUrl: String get() = ApiClient.baseUrl

    // Catatan disematkan di atas, lalu yang terbaru diubah
    private val noteOrder = compareByDescending<Note> { it.isPinned }
        .thenByDescending { it.updatedAt.orEmpty() }

    init {
        if (loggedIn) loadNotes()
    }

    // ---------- Error ----------
    private fun errorMessage(e: Throwable): String = when (e) {
        is HttpException -> {
            val raw = runCatching { e.response()?.errorBody()?.string() }.getOrNull()
            val detail = runCatching { Gson().fromJson(raw, ErrorBody::class.java)?.detail }.getOrNull()
            when (detail) {
                is String -> detail
                is List<*> -> "Data yang dikirim tidak valid"
                else -> "Terjadi kesalahan pada server (${e.code()})"
            }
        }
        is IOException -> "Tidak dapat terhubung ke server. Periksa koneksi dan alamat server."
        else -> e.message ?: "Terjadi kesalahan"
    }

    private fun handleError(e: Throwable) {
        if (e is HttpException && e.code() == 401 && loggedIn) {
            logout()
            error = "Sesi berakhir, silakan masuk lagi"
        } else {
            error = errorMessage(e)
        }
    }

    // ---------- Auth ----------
    fun authenticate(isRegister: Boolean, email: String, password: String) {
        if (loading) return
        viewModelScope.launch {
            loading = true
            error = null
            var success = false
            try {
                val body = AuthRequest(email.trim(), password)
                val res = if (isRegister) ApiClient.api.register(body) else ApiClient.api.login(body)
                ApiClient.tokenStore.saveSession(res)
                this@AppViewModel.email = res.email
                loggedIn = true
                success = true
            } catch (e: Exception) {
                handleError(e)
            } finally {
                loading = false
            }
            if (success) loadNotes()
        }
    }

    fun logout() {
        ApiClient.tokenStore.clearSession()
        loggedIn = false
        email = ""
        notes = emptyList()
        query = ""
        editorOpen = false
        editingNote = null
    }

    // ---------- Server ----------
    /** Mengembalikan pesan error, atau null kalau berhasil. */
    fun updateServerUrl(input: String): String? {
        val normalized = ApiClient.normalizeUrl(input)
            ?: return "Alamat harus berupa URL yang valid, diawali http:// atau https://"
        ApiClient.setBaseUrl(normalized)
        return null
    }

    fun resetServerUrl() = ApiClient.setBaseUrl(null)

    // ---------- Catatan ----------
    fun loadNotes(pull: Boolean = false) {
        viewModelScope.launch {
            if (pull) refreshing = true else loading = true
            try {
                notes = ApiClient.api.getNotes().sortedWith(noteOrder)
            } catch (e: Exception) {
                handleError(e)
            } finally {
                loading = false
                refreshing = false
            }
        }
    }

    fun openEditor(note: Note?) {
        editingNote = note
        editorOpen = true
    }

    fun closeEditor() {
        editorOpen = false
        editingNote = null
    }

    fun saveNote(title: String, content: String, pinned: Boolean) {
        if (saving) return
        viewModelScope.launch {
            saving = true
            try {
                val body = NoteRequest(title.trim(), content.trim().ifEmpty { null }, pinned)
                val id = editingNote?.id
                val saved = if (id == null) ApiClient.api.createNote(body)
                else ApiClient.api.updateNote(id, body)
                notes = upsert(saved)
                closeEditor()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                saving = false
            }
        }
    }

    fun togglePin(note: Note) {
        viewModelScope.launch {
            try {
                val saved = ApiClient.api.setPinned(note.id, PinRequest(!note.isPinned))
                notes = upsert(saved)
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun deleteNote(note: Note) {
        viewModelScope.launch {
            try {
                val res = ApiClient.api.deleteNote(note.id)
                if (res.isSuccessful || res.code() == 404) {
                    notes = notes.filterNot { it.id == note.id }
                } else {
                    throw HttpException(res)
                }
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    private fun upsert(saved: Note): List<Note> =
        (notes.filterNot { it.id == saved.id } + saved).sortedWith(noteOrder)
}
