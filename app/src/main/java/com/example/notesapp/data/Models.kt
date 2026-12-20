package com.example.notesapp.data

import com.google.gson.annotations.SerializedName

data class AuthRequest(val email: String, val password: String)

data class RefreshRequest(
    @SerializedName("refresh_token") val refreshToken: String
)

data class AuthResponse(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("refresh_token") val refreshToken: String?,
    @SerializedName("user_id") val userId: String,
    val email: String
)

data class Note(
    val id: String,
    val title: String,
    val content: String?,
    @SerializedName("is_pinned") val isPinned: Boolean,
    @SerializedName("created_at") val createdAt: String?,
    @SerializedName("updated_at") val updatedAt: String?
)

/** Body untuk POST dan PUT /notes. */
data class NoteRequest(
    val title: String,
    val content: String?,
    @SerializedName("is_pinned") val isPinned: Boolean
)

/** Body untuk PATCH /notes/{id} (hanya mengubah status sematan). */
data class PinRequest(
    @SerializedName("is_pinned") val isPinned: Boolean
)

/** Error dari FastAPI: `detail` bisa String atau List (error validasi). */
data class ErrorBody(val detail: Any?)
