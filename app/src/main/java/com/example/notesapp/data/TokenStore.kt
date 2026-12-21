package com.example.notesapp.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore

/**
 * Menyimpan sesi login (access token, refresh token, email) dan alamat server di
 * EncryptedSharedPreferences: kunci dan nilai dienkripsi (AES-256), master key disimpan
 * di Android Keystore. File "auth_secure.xml" dikecualikan dari backup karena master key
 * tidak ikut terbackup (lihat res/xml/backup_rules.xml).
 */
class TokenStore(private val context: Context) {
    private val prefs: SharedPreferences = openEncrypted()

    init {
        migrateLegacyPlaintext()
    }

    val token: String? get() = prefs.getString("token", null)
    val refreshToken: String? get() = prefs.getString("refresh_token", null)
    val email: String? get() = prefs.getString("email", null)

    /** Alamat server buatan pengguna; null = pakai BuildConfig.BASE_URL. */
    var baseUrl: String?
        get() = prefs.getString("base_url", null)
        set(value) = prefs.edit().putString("base_url", value).apply()

    fun saveSession(res: AuthResponse) {
        val editor = prefs.edit()
        editor.putString("token", res.accessToken)
        res.refreshToken?.let { editor.putString("refresh_token", it) }
        editor.putString("email", res.email)
        editor.apply()
    }

    fun clearSession() {
        prefs.edit().remove("token").remove("refresh_token").remove("email").apply()
    }

    // ---------- internal ----------
    private fun openEncrypted(): SharedPreferences = try {
        createEncrypted()
    } catch (e: GeneralSecurityException) {
        resetAndCreate()
    } catch (e: IOException) {
        resetAndCreate()
    }

    private fun createEncrypted(): SharedPreferences {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        return EncryptedSharedPreferences.create(
            context,
            FILE_NAME,
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    /** Keystore/berkas rusak (mis. setelah restore perangkat): mulai bersih, pengguna cukup login ulang. */
    private fun resetAndCreate(): SharedPreferences {
        context.deleteSharedPreferences(FILE_NAME)
        try {
            val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            keyStore.deleteEntry(MasterKey.DEFAULT_MASTER_KEY_ALIAS)
        } catch (_: Exception) {
            // abaikan; createEncrypted() akan melapor kalau memang masih gagal
        }
        return createEncrypted()
    }

    /** Pindahkan sesi dari penyimpanan lama (plaintext, versi sebelumnya) lalu hapus berkas lamanya. */
    private fun migrateLegacyPlaintext() {
        val legacy = context.getSharedPreferences(LEGACY_FILE_NAME, Context.MODE_PRIVATE)
        val entries = legacy.all
        if (entries.isEmpty()) return
        val editor = prefs.edit()
        for ((key, value) in entries) {
            if (value is String) editor.putString(key, value)
        }
        editor.apply()
        legacy.edit().clear().apply()
        context.deleteSharedPreferences(LEGACY_FILE_NAME)
    }

    private companion object {
        const val FILE_NAME = "auth_secure"
        const val LEGACY_FILE_NAME = "auth"
    }
}
