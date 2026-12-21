package com.example.notesapp.data

import okhttp3.Authenticator
import okhttp3.Request
import okhttp3.Response
import okhttp3.Route
import java.io.IOException

/**
 * Dipanggil OkHttp saat server membalas 401. Access token Supabase hanya berlaku
 * sekitar 1 jam, jadi di sini token diperbarui memakai refresh token lalu request
 * diulang otomatis. Kalau refresh gagal, 401 diteruskan dan aplikasi kembali ke login.
 */
class TokenAuthenticator(
    private val store: TokenStore,
    private val refreshApi: RefreshApi
) : Authenticator {

    override fun authenticate(route: Route?, response: Response): Request? {
        val request = response.request
        val path = request.url.encodedPath
        // Endpoint tanpa token (atau yang justru dipakai untuk refresh) tidak perlu di-refresh
        if (path.endsWith("/auth/login") || path.endsWith("/auth/register") || path.endsWith("/auth/refresh")) {
            return null
        }
        val sentToken = request.header("Authorization")?.removePrefix("Bearer ") ?: return null
        if (responseCount(response) >= 2) return null // sudah pernah diulang

        synchronized(this) {
            // Thread lain mungkin sudah memperbarui token saat kita menunggu giliran
            val current = store.token
            if (current != null && current != sentToken) {
                return request.newBuilder().header("Authorization", "Bearer $current").build()
            }

            val refreshToken = store.refreshToken ?: return null
            val result = try {
                refreshApi.refresh(RefreshRequest(refreshToken)).execute()
            } catch (e: IOException) {
                return null
            }
            val body = result.body()
            if (!result.isSuccessful || body == null) return null

            store.saveSession(body)
            return request.newBuilder()
                .header("Authorization", "Bearer ${body.accessToken}")
                .build()
        }
    }

    private fun responseCount(response: Response): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) {
            count++
            prior = prior.priorResponse
        }
        return count
    }
}
