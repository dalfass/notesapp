package com.example.notesapp.data

import retrofit2.Call
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

interface ApiService {
    @POST("auth/register")
    suspend fun register(@Body body: AuthRequest): AuthResponse

    @POST("auth/login")
    suspend fun login(@Body body: AuthRequest): AuthResponse

    /** Mencabut sesi di server (access token dan refresh token tidak bisa dipakai lagi). */
    @POST("auth/logout")
    suspend fun logout(): Response<Unit>

    @GET("notes")
    suspend fun getNotes(): List<Note>

    @POST("notes")
    suspend fun createNote(@Body body: NoteRequest): Note

    @PUT("notes/{id}")
    suspend fun updateNote(@Path("id") id: String, @Body body: NoteRequest): Note

    @PATCH("notes/{id}")
    suspend fun setPinned(@Path("id") id: String, @Body body: PinRequest): Note

    @DELETE("notes/{id}")
    suspend fun deleteNote(@Path("id") id: String): Response<Unit>
}

/** Dipakai oleh [TokenAuthenticator]; sinkron (blocking) karena dipanggil dari thread OkHttp. */
interface RefreshApi {
    @POST("auth/refresh")
    fun refresh(@Body body: RefreshRequest): Call<AuthResponse>
}
