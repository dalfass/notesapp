package com.example.notesapp.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.notesapp.BuildConfig
import com.example.notesapp.data.ApiClient
import com.example.notesapp.data.AuthRequest
import com.example.notesapp.data.ErrorBody
import com.example.notesapp.data.Note
import com.example.notesapp.data.NoteRequest
import com.example.notesapp.data.PinRequest
import com.google.gson.Gson
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import retrofit2.HttpException
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.net.UnknownServiceException
import javax.net.ssl.SSLException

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

    var loggingOut by mutableStateOf(false)
        private set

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
        is IOException -> connectionMessage(e)
        else -> e.message ?: "Terjadi kesalahan"
    }

    /** Pesan spesifik supaya penyebab gagal konek langsung kelihatan (alamat yang dipakai + alasannya). */
    private fun connectionMessage(e: IOException): String {
        val reason = when (e) {
            is UnknownHostException -> "alamat server tidak ditemukan"
            is SocketTimeoutException -> "server tidak merespons (timeout)"
            is ConnectException -> "koneksi ditolak atau server tidak berjalan"
            is SSLException -> "gagal membuat koneksi aman (HTTPS/sertifikat)"
            is UnknownServiceException -> "koneksi http:// diblokir (build release wajib https://)"
            else -> e.javaClass.simpleName
        }
        val detail = e.message?.take(120)?.let { " [$it]" }.orEmpty()
        return "Tidak dapat terhubung ke ${ApiClient.baseUrl}: $reason.$detail"
    }

    private fun handleError(e: Throwable) {
        if (e is HttpException && e.code() == 401 && loggedIn) {
            clearLocalSession()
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

    /**
     * Keluar: sesi dicabut di server dulu supaya token yang sudah dikeluarkan tidak bisa
     * dipakai lagi. Kalau server tidak terjangkau, tetap keluar di perangkat ini.
     */
    fun logout() {
        if (loggingOut) return
        viewModelScope.launch {
            loggingOut = true
            val revoked = try {
                val res = withTimeoutOrNull(8_000) { ApiClient.api.logout() }
                // 401/403 = sesi sudah tidak berlaku di server, jadi hasilnya sama saja
                res != null && (res.isSuccessful || res.code() == 401 || res.code() == 403)
            } catch (e: Exception) {
                false
            }
            clearLocalSession()
            loggingOut = false
            error = if (revoked) null
            else "Kamu sudah keluar di perangkat ini, tetapi sesi di server belum bisa dicabut (tidak ada koneksi)."
        }
    }

    private fun clearLocalSession() {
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
            ?: return if (BuildConfig.DEBUG) "Alamat harus berupa URL yang valid, diawali http:// atau https://"
            else "Alamat harus berupa URL yang valid dan diawali https://"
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
