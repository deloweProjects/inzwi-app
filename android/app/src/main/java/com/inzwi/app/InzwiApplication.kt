package com.inzwi.app

import android.app.Application
import com.inzwi.core.Log

/** Starts Inzwi once per process, before any screen or the accessibility service runs. */
class InzwiApplication : Application() {
    lateinit var inzwi: Inzwi
        private set

    override fun onCreate() {
        super.onCreate()
        Log.sink = { level, tag, message ->
            when (level) {
                'E' -> android.util.Log.e(tag, message)
                'W' -> android.util.Log.w(tag, message)
                else -> android.util.Log.i(tag, message)
            }
        }
        inzwi = Inzwi(this).also { it.start() }
    }
}
