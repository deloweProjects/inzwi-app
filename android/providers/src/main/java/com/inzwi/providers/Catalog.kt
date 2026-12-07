package com.inzwi.providers

import com.inzwi.core.InzwiSettings
import org.json.JSONObject

/**
 * Which AI model does each job, and through which provider (port of windows/src/providers).
 *
 * `auto` (default): CAIMEx with one key picks the models. `custom`: a provider and model per task,
 * saved as JSON under the PROVIDERS_JSON setting (same shape as providers.example.json on Windows).
 * A bad setting falls back to CAIMEx. Nobody else reads CAIMEX_* settings or opens a connection.
 */
enum class Task(val code: String, val spoken: String) {
    CHAT_FAST("chat_fast", "quick chat"),
    CHAT_DEEP("chat_deep", "deep thinking"),
    VISION("vision", "seeing"),
    STT("stt", "listening"),
    TTS("tts", "speaking"),
    TRANSLATE("translate", "translating"),
    SEARCH("search", "web search");

    companion object {
        private val ALIASES = mapOf(
            "chat" to CHAT_FAST, "talking" to CHAT_FAST, "thinking" to CHAT_DEEP, "reasoning" to CHAT_DEEP,
            "eyes" to VISION, "sight" to VISION, "pictures" to VISION, "hearing" to STT, "voice" to TTS,
            "translation" to TRANSLATE, "shona" to TRANSLATE, "searching" to SEARCH, "news" to SEARCH,
        )

        fun parse(name: String?): Task? {
            val n = (name ?: "").trim().lowercase().replace('-', '_').replace(' ', '_')
            return entries.firstOrNull { n == it.code || n == it.name.lowercase() || n == it.spoken.replace(' ', '_') }
                ?: ALIASES[n]
        }
    }
}

data class ProviderSpec(
    val name: String,
    val baseUrl: String,
    val keySetting: String = "",
    val tasks: Set<Task> = Task.entries.toSet(),
    val router: Boolean = false,      // picks models itself and accepts CAIMEx's extra request fields
    val local: Boolean = false,
    val defaultModels: Map<Task, String> = emptyMap(),
    val about: String = "",
)

object Catalog {
    private val TEXT = setOf(Task.CHAT_FAST, Task.CHAT_DEEP, Task.VISION, Task.TRANSLATE)

    /** CAIMEx's defaults per task (measured on Windows 2026-12-06), each overridable by a setting. */
    val CAIMEX_DEFAULTS: Map<Task, Pair<String, String>> = mapOf(
        Task.CHAT_FAST to ("CAIMEX_FAST_MODEL" to "caimex/auto"),
        Task.CHAT_DEEP to ("CAIMEX_REASONING_MODEL" to "caimex/auto"),
        Task.VISION to ("CAIMEX_VISION_MODEL" to "caimex/auto"),
        Task.STT to ("CAIMEX_STT_MODEL" to "languages-lab-stt-large-1.3"),
        Task.TTS to ("CAIMEX_TTS_MODEL" to "tts-1"),
        Task.TRANSLATE to ("CAIMEX_TRANSLATE_MODEL" to "deepseek-v4-1-flash-1017"),
        Task.SEARCH to ("CAIMEX_SEARCH_MODEL" to "gpt-5-search-api"),
    )
    /** The voice model for Shona and Ndebele text: an English voice reads Shona with English sounds. */
    val NATIVE_TTS = "CAIMEX_TTS_NATIVE_MODEL" to "languages-lab-tts-large-1.3"

    val CAIMEX = ProviderSpec(
        "caimex", InzwiSettings.DEFAULT_BASE_URL, InzwiSettings.CAIMEX_API_KEY, router = true,
        defaultModels = CAIMEX_DEFAULTS.mapValues { it.value.second },
        about = "The default. One key; 'caimex/auto' lets CAIMEx choose the model for each request.",
    )

    val PROVIDERS: Map<String, ProviderSpec> = mapOf(
        "caimex" to CAIMEX,
        "openai" to ProviderSpec(
            "openai", "https://api.openai.com/v1", "OPENAI_API_KEY",
            defaultModels = mapOf(
                Task.CHAT_FAST to "gpt-4.1-mini", Task.CHAT_DEEP to "gpt-4.1", Task.VISION to "gpt-4.1-mini",
                Task.STT to "whisper-1", Task.TTS to "tts-1", Task.TRANSLATE to "gpt-4.1-mini",
                Task.SEARCH to "gpt-4o-search-preview",
            ),
            about = "OpenAI directly, with your own OpenAI key.",
        ),
        "openrouter" to ProviderSpec("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", TEXT,
            about = "Many models under one key. No speech endpoints."),
        "ollama" to ProviderSpec("ollama", "http://localhost:11434/v1", "", TEXT, local = true,
            about = "Models on this network through Ollama."),
    )

    val DISPLAY = mapOf("caimex" to "CAIMEx", "openai" to "OpenAI", "openrouter" to "OpenRouter", "ollama" to "Ollama")
    fun displayName(name: String) = DISPLAY[name] ?: name
}

/** One resolved choice: where a task goes. */
data class Route(
    val provider: ProviderSpec,
    val baseUrl: String,
    val apiKey: String,
    val model: String,
) {
    val router: Boolean get() = provider.router
}

/** Reads the user's model choices from settings. */
class ProviderProfile(private val settings: InzwiSettings) {
    val mode: String get() = if (settings[MODE] == "custom") "custom" else "auto"

    private fun stored(): JSONObject? = runCatching { JSONObject(settings[PROVIDERS_JSON] ?: "") }.getOrNull()
    private fun custom(): JSONObject? = if (mode != "custom") null else stored()

    /** Where [task] goes. Custom picks that are unknown or unsupported fall back to CAIMEx. */
    fun route(task: Task): Route? {
        val pick = custom()?.optJSONObject("online")?.optJSONObject(task.code)
        val spec = pick?.optString("provider")?.let { Catalog.PROVIDERS[it] }?.takeIf { task in it.tasks }
        if (spec != null && spec.name != "caimex") {
            val model = pick.optString("model").ifBlank { spec.defaultModels[task].orEmpty() }
            val key = if (spec.keySetting.isEmpty()) "" else settings[spec.keySetting].orEmpty()
            val url = settings["${spec.name.uppercase()}_BASE_URL"]?.takeIf { it.isNotBlank() } ?: spec.baseUrl
            if (model.isNotBlank() && (key.isNotBlank() || spec.local)) return Route(spec, url, key, model)
        }
        val key = settings.apiKey
        if (key.isBlank()) return null
        val (setting, default) = Catalog.CAIMEX_DEFAULTS.getValue(task)
        val customModel = if (spec?.name == "caimex") pick.optString("model") else ""
        val model = customModel.ifBlank { settings[setting]?.takeIf { it.isNotBlank() } ?: default }
        return Route(Catalog.CAIMEX, settings.baseUrl, key, model)
    }

    fun nativeTtsModel(): String = settings[Catalog.NATIVE_TTS.first]?.takeIf { it.isNotBlank() } ?: Catalog.NATIVE_TTS.second

    /** Spoken summary: "Quick chat: CAIMEx, caimex/auto. Seeing: ..." */
    fun describe(): String = Task.entries.joinToString(" ") { t ->
        val r = route(t)
        "${t.spoken.replaceFirstChar { it.uppercase() }}: " + (r?.let { "${Catalog.displayName(it.provider.name)}, ${it.model}." } ?: "not set up.")
    }

    /** "use openai for seeing with gpt-4.1-mini": switch one task to a provider (custom mode). */
    fun use(provider: String, task: Task, model: String? = null): Boolean {
        val spec = Catalog.PROVIDERS[provider] ?: return false
        if (task !in spec.tasks) return false
        val json = stored() ?: JSONObject()
        val online = json.optJSONObject("online") ?: JSONObject().also { json.put("online", it) }
        online.put(task.code, JSONObject().put("provider", spec.name).apply { if (!model.isNullOrBlank()) put("model", model) })
        json.put("mode", "custom")
        settings[PROVIDERS_JSON] = json.toString()
        settings[MODE] = "custom"
        return true
    }

    fun useAuto() { settings[MODE] = "auto" }
    fun reset() { settings[MODE] = "auto"; settings[PROVIDERS_JSON] = null }

    companion object {
        const val MODE = "INZWI_PROVIDERS_MODE"
        const val PROVIDERS_JSON = "INZWI_PROVIDERS_JSON"
    }
}
