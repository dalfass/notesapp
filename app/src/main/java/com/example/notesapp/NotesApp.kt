package com.example.notesapp

import android.app.Application
import com.example.notesapp.data.ApiClient

class NotesApp : Application() {
    override fun onCreate() {
        super.onCreate()
        ApiClient.init(this)
    }
}
