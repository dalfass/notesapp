package com.example.notesapp.data

import android.content.Context

/**
 * Menyimpan sesi login dan alamat server.
 * File "auth.xml" dikecualikan dari backup (lihat res/xml/backup_rules.xml).
 */
class TokenStore(context: Context) {
    private val prefs = context.getSharedPreferences("auth", Context.MODE_PRIVATE)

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
}
