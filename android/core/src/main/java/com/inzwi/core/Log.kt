package com.inzwi.core

/** Logging every module uses. The app layer points [sink] at android.util.Log; tests print. */
object Log {
    @Volatile var sink: (level: Char, tag: String, message: String) -> Unit =
        { level, tag, message -> println("$level/$tag: $message") }

    fun i(tag: String, message: String) = sink('I', tag, message)
    fun w(tag: String, message: String) = sink('W', tag, message)
    fun e(tag: String, message: String, error: Throwable? = null) =
        sink('E', tag, if (error == null) message else "$message: ${error.message}")
}
