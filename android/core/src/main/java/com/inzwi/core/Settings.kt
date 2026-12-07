package com.inzwi.core

/**
 * Saved settings (the Android version of .env + settings.json).
 *
 * Core only defines the store; the app layer backs it with SharedPreferences. Tests use [MemoryStore].
 */
interface KeyValueStore {
    fun get(key: String): String?
    fun put(key: String, value: String?)
}

class MemoryStore(private val map: MutableMap<String, String> = mutableMapOf()) : KeyValueStore {
    override fun get(key: String): String? = map[key]
    override fun put(key: String, value: String?) {
        if (value == null) map.remove(key) else map[key] = value
    }
}

/** Typed settings on top of a [KeyValueStore]. Names match the Windows .env keys where they exist. */
class InzwiSettings(val store: KeyValueStore) {
    var apiKey: String
        get() = store.get(CAIMEX_API_KEY).orEmpty()
        set(v) = store.put(CAIMEX_API_KEY, v.trim())

    var baseUrl: String
        get() = store.get(CAIMEX_BASE_URL)?.takeIf { it.isNotBlank() } ?: DEFAULT_BASE_URL
        set(v) = store.put(CAIMEX_BASE_URL, v.trim())

    var language: LanguageMode
        get() = LanguageMode.of(store.get(LANGUAGE)) ?: LanguageMode.EN
        set(v) = store.put(LANGUAGE, v.code)

    /** True = always answer in English (INZWI_SPEAK_LANGUAGE=en). */
    var englishReplies: Boolean
        get() = store.get(SPEAK_LANGUAGE) == "en"
        set(v) = store.put(SPEAK_LANGUAGE, if (v) "en" else "native")

    /** The mic opens by itself after Inzwi asks a question (INZWI_FOLLOW_UP). */
    var followUp: Boolean
        get() = store.get(FOLLOW_UP) != "0"
        set(v) = store.put(FOLLOW_UP, if (v) "1" else "0")

    var backgroundTasks: Boolean
        get() = store.get(BACKGROUND_TASKS) != "0"
        set(v) = store.put(BACKGROUND_TASKS, if (v) "1" else "0")

    var accessMode: String
        get() = store.get(ACCESS_MODE) ?: "smart"
        set(v) = store.put(ACCESS_MODE, v)

    /** The first-run setup has been finished (or skipped on purpose). */
    var setupDone: Boolean
        get() = store.get(SETUP_DONE) == "1"
        set(v) = store.put(SETUP_DONE, if (v) "1" else "0")

    /** Where the AI key came from: "account" (Inzwi account), "own" (a pasted key) or "" (none yet). */
    var keySource: String
        get() = store.get(KEY_SOURCE) ?: if (apiKey.isNotBlank()) "own" else ""
        set(v) = store.put(KEY_SOURCE, v)

    /** The Inzwi account server (docs/ACCOUNTS.md). Blank = accounts are not available in this build. */
    var accountUrl: String
        get() = store.get(ACCOUNT_URL)?.trim().orEmpty()
        set(v) = store.put(ACCOUNT_URL, v.trim())

    /** The user's own phone number (2637XXXXXXXX): their account, and the wallet top-ups come from. */
    var phone: String
        get() = store.get(PHONE).orEmpty()
        set(v) = store.put(PHONE, v)

    operator fun get(key: String): String? = store.get(key)
    operator fun set(key: String, value: String?) = store.put(key, value)

    companion object {
        const val DEFAULT_BASE_URL = "https://api.caimex.ai/v1"
        const val CAIMEX_API_KEY = "CAIMEX_API_KEY"
        const val CAIMEX_BASE_URL = "CAIMEX_BASE_URL"
        const val LANGUAGE = "INZWI_LANGUAGE"
        const val SPEAK_LANGUAGE = "INZWI_SPEAK_LANGUAGE"
        const val FOLLOW_UP = "INZWI_FOLLOW_UP"
        const val BACKGROUND_TASKS = "INZWI_BACKGROUND_TASKS"
        const val ACCESS_MODE = "INZWI_ACCESS_MODE"
        const val SETUP_DONE = "INZWI_SETUP_DONE"
        const val KEY_SOURCE = "INZWI_KEY_SOURCE"
        const val ACCOUNT_URL = "INZWI_ACCOUNT_URL"
        const val PHONE = "INZWI_PHONE"
    }
}
