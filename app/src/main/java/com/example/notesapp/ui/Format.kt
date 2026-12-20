package com.example.notesapp.ui

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val dateFormatter: DateTimeFormatter =
    DateTimeFormatter.ofPattern("d MMM yyyy, HH:mm", Locale.forLanguageTag("id-ID"))

/** Mengubah timestamp ISO-8601 dari Supabase menjadi teks waktu lokal, mis. "20 Des 2026, 21:05". */
fun formatDate(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    return try {
        OffsetDateTime.parse(iso).atZoneSameInstant(ZoneId.systemDefault()).format(dateFormatter)
    } catch (e: Exception) {
        ""
    }
}
