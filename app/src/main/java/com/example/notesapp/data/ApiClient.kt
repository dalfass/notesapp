package com.example.notesapp.data

import android.content.Context
import com.example.notesapp.BuildConfig
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object ApiClient {
    lateinit var tokenStore: TokenStore
        private set
    lateinit var api: ApiService
        private set

    @Volatile
    private var initialized = false

    /** Alamat server yang sedang dipakai (pengaturan pengguna, atau default dari build.gradle). */
    val baseUrl: String
        get() = tokenStore.baseUrl ?: BuildConfig.BASE_URL

    fun init(context: Context) {
        if (initialized) return
        tokenStore = TokenStore(context.applicationContext)
        rebuild()
        initialized = true
    }

    /** Ubah alamat server (null = kembali ke default) dan bangun ulang Retrofit. */
    fun setBaseUrl(url: String?) {
        tokenStore.baseUrl = url
        rebuild()
    }

    /** Mengembalikan URL yang valid dan berakhiran "/", atau null kalau tidak valid. */
    fun normalizeUrl(input: String): String? {
        val trimmed = input.trim()
        if (!trimmed.startsWith("http://", ignoreCase = true) &&
            !trimmed.startsWith("https://", ignoreCase = true)
        ) return null
        val withSlash = if (trimmed.endsWith("/")) trimmed else "$trimmed/"
        return withSlash.toHttpUrlOrNull()?.toString()
    }

    private fun rebuild() {
        val base = baseUrl
        val plainClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .build()

        val refreshApi = Retrofit.Builder()
            .baseUrl(base)
            .client(plainClient)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(RefreshApi::class.java)

        val client = plainClient.newBuilder()
            .addInterceptor { chain ->
                val token = tokenStore.token
                val original = chain.request()
                val request = if (token != null && original.header("Authorization") == null) {
                    original.newBuilder().header("Authorization", "Bearer $token").build()
                } else original
                chain.proceed(request)
            }
            .authenticator(TokenAuthenticator(tokenStore, refreshApi))
            .apply {
                if (BuildConfig.DEBUG) {
                    // BASIC: hanya method, URL, status (body berisi password, jadi tidak dicatat)
                    addInterceptor(HttpLoggingInterceptor().apply {
                        level = HttpLoggingInterceptor.Level.BASIC
                        redactHeader("Authorization")
                    })
                }
            }
            .build()

        api = Retrofit.Builder()
            .baseUrl(base)
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(ApiService::class.java)
    }
}
