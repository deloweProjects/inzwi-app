package com.inzwi.providers

import android.util.Base64
import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.NetState
import com.inzwi.core.Prompts
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

/**
 * The one door to AI models. Every other module gets functions from here (injected by the app):
 * chat with tools for the brain, translate for language, vision for sight, STT / TTS for speech.
 *
 * Failures: a connection error marks the AI unreachable; a 402 or a quota message is checked against
 * the provider's key endpoint and, if the credit is really gone, Inzwi goes offline until it's back.
 */
class Providers(private val settings: InzwiSettings) {
    val profile = ProviderProfile(settings)

    /** True when chat can go anywhere (a key is set, or a local provider is chosen). */
    val configured: Boolean get() = profile.route(Task.CHAT_FAST) != null

    fun route(task: Task): Route? = profile.route(task)

    // ------------------------------------------------------------------ chat
    /**
     * One chat completion. Returns the assistant message ({"content", "tool_calls"}).
     * [session] keeps one request on one CAIMEx session (sticky routing + prompt cache).
     */
    fun chat(task: Task, messages: JSONArray, tools: JSONArray? = null, session: String? = null,
             maxTokens: Int = 1500, timeoutMs: Int = 45_000): JSONObject {
        val route = route(task) ?: throw IOException("no provider for ${task.code}")
        val body = JSONObject().put("model", route.model).put("messages", messages).put("max_tokens", maxTokens)
        if (tools != null && tools.length() > 0) body.put("tools", tools).put("tool_choice", "auto")
        if (route.router) {
            body.put("retry", JSONObject().put("max_attempts", 2).put("backoff_ms", 400)
                .put("on", JSONArray(listOf(429, 500, 502, 503, 504))))
            if (session != null) body.put("session_id", session)
            body.put("routing_policy", if (task == Task.CHAT_DEEP) "quality-first" else "latency-first")
        }
        val resp = call(route) { Http.postJson(route, "/chat/completions", body, timeoutMs) }
        return resp.getJSONArray("choices").getJSONObject(0).getJSONObject("message")
    }

    /** system + user -> text. */
    fun complete(task: Task, system: String, user: String, maxTokens: Int = 800): String {
        val msgs = JSONArray()
            .put(JSONObject().put("role", "system").put("content", system))
            .put(JSONObject().put("role", "user").put("content", user))
        return chat(task, msgs, maxTokens = maxTokens).optString("content").trim()
    }

    /** For language.Interpreter: kind = "request" (to English) | "reply" (from English). */
    fun translate(text: String, source: String, target: String, kind: String): String {
        val name = { code: String -> LanguageMode.of(code)?.spokenName ?: code }
        val system = if (kind == "request") Prompts.TRANSLATE_REQUEST.replace("{source}", name(source))
        else Prompts.TRANSLATE_REPLY.replace("{target}", name(target))
        return complete(Task.TRANSLATE, system, text, maxTokens = 600)
    }

    /** A live web answer (news, weather, prices), short and spoken. */
    fun webSearch(query: String): String = complete(Task.SEARCH, WEB_SEARCH_RULES, "Question: $query", 500)

    // ------------------------------------------------------------------ vision
    fun vision(jpeg: ByteArray, question: String, system: String = Prompts.VISION): String {
        val route = route(Task.VISION) ?: throw IOException("no provider for vision")
        val b64 = Base64.encodeToString(jpeg, Base64.NO_WRAP)
        val content = JSONArray()
            .put(JSONObject().put("type", "text").put("text", question.ifBlank { "Describe what you see." }))
            .put(JSONObject().put("type", "image_url").put("image_url", JSONObject().put("url", "data:image/jpeg;base64,$b64")))
        val msgs = JSONArray()
            .put(JSONObject().put("role", "system").put("content", system))
            .put(JSONObject().put("role", "user").put("content", content))
        val body = JSONObject().put("model", route.model).put("messages", msgs).put("max_tokens", 500)
        val resp = call(route) { Http.postJson(route, "/chat/completions", body, 45_000) }
        return resp.getJSONArray("choices").getJSONObject(0).getJSONObject("message").optString("content").trim()
    }

    // ------------------------------------------------------------------ speech
    /** WAV (16 kHz mono PCM) -> text. */
    fun transcribe(wav: ByteArray, language: LanguageMode?): String {
        val route = route(Task.STT) ?: throw IOException("no provider for speech-to-text")
        val fields = buildMap {
            put("model", route.model)
            if (language != null) put("language", if (language == LanguageMode.ND) "nd" else language.code)
        }
        val resp = call(route) { Http.postMultipart(route, "/audio/transcriptions", fields, "file", "speech.wav", "audio/wav", wav, 30_000) }
        return resp.optString("text").trim()
    }

    /** Text -> MP3. Shona and Ndebele always use the native voice model, never an English voice. */
    fun speech(text: String, language: LanguageMode): ByteArray {
        val route = route(Task.TTS) ?: throw IOException("no provider for text-to-speech")
        val model = if (language != LanguageMode.EN && route.router) profile.nativeTtsModel() else route.model
        val body = JSONObject().put("model", model).put("input", text)
            .put("voice", settings["CAIMEX_TTS_VOICE"] ?: "alloy").put("response_format", "mp3")
        return call(route) { Http.postRaw(route, "/audio/speech", body, 30_000) }
    }

    // ------------------------------------------------------------------ failures
    private fun <T> call(route: Route, block: () -> T): T {
        try {
            val out = block()
            if (NetState.aiDown && NetState.reason != NetState.Reason.NO_NETWORK) NetState.markUp()
            return out
        } catch (e: ProviderError) {
            if (Credit.isSuspicious(e) && route.router && Credit.outOfCredit(route)) {
                Log.w(TAG, "credit has run out")
                NetState.markDown(NetState.Reason.NO_CREDIT)
            }
            throw e
        } catch (e: IOException) {
            Log.w(TAG, "provider unreachable: ${e.message}")
            NetState.markDown(NetState.Reason.UNREACHABLE)
            throw e
        }
    }

    /** Is the credit back? Called by the app while offline for NO_CREDIT / UNREACHABLE. */
    fun probe(): Boolean {
        val route = route(Task.CHAT_FAST) ?: return false
        val ok = runCatching { if (route.router) Credit.canSpend(route) != false else { Http.get(route, "/models"); true } }
            .getOrDefault(false)
        if (ok && NetState.reason != NetState.Reason.NO_NETWORK) NetState.markUp()
        return ok
    }

    /** Does the saved key work? (A quick call that costs nothing.) */
    fun checkKey(): Boolean {
        val route = route(Task.CHAT_FAST) ?: return false
        return runCatching { if (route.router) Credit.canSpend(route) != false else true }.getOrDefault(false) &&
            runCatching { Http.get(route, "/models", 8000); true }.getOrDefault(false)
    }

    /** How much credit is left on the key (CAIMEx or the Inzwi account server), or null if unknown. */
    fun balance(): Balance? {
        val route = route(Task.CHAT_FAST) ?: return null
        if (!route.router) return null
        return runCatching { Http.get(route, "/key").let { Balance(Credit.readKeyState(it), Credit.remaining(it)) } }.getOrNull()
    }

    companion object {
        private const val TAG = "inzwi.providers"
        const val WEB_SEARCH_RULES =
            "You answer questions for a blind user's voice assistant, using a live web search. The answer is read " +
                "aloud, so: plain sentences only, no markdown, no lists, no URLs, no emojis. At most 4 short sentences " +
                "(about 70 words) unless the question asks for detail. Lead with the direct answer. For news give the " +
                "2 or 3 most important items, naming the source in words. Use metric units. If you cannot find a " +
                "reliable answer, say so in one sentence."
    }
}

/** Out-of-credit detection (port of windows/src/providers/credit.py). */
object Credit {
    private val NO_CREDIT = Regex("insufficient|credit|budget|quota|balance|billing|payment required|top.?up", RegexOption.IGNORE_CASE)
    private val AMBIGUOUS = Regex("quota|limit|budget", RegexOption.IGNORE_CASE)

    fun isSuspicious(e: ProviderError): Boolean =
        e.status == 402 || NO_CREDIT.containsMatchIn(e.body) || (e.status == 429 && AMBIGUOUS.containsMatchIn(e.body))

    /** CAIMEx /v1/key JSON -> true (can spend), false (out of credit), null (can't tell). */
    fun readKeyState(data: JSONObject): Boolean? {
        val key = data.optJSONObject("data") ?: JSONObject()
        if (data.optBoolean("workspace_budget_reached", false)) return false
        if (data.has("can_spend") && !data.optBoolean("can_spend", true)) return false
        for (v in listOf(data.opt("remaining"), key.opt("limit_remaining"))) {
            val n = (v as? Number)?.toDouble() ?: (v as? String)?.toDoubleOrNull()
            if (n != null && n <= 0) return false
        }
        if (data.optBoolean("can_spend", false)) return true
        return null
    }

    /** Dollars left, from `remaining` or `data.limit_remaining`. */
    fun remaining(data: JSONObject): Double? {
        val key = data.optJSONObject("data") ?: JSONObject()
        for (v in listOf(data.opt("remaining"), key.opt("limit_remaining"), data.opt("balance_usd"))) {
            (v as? Number)?.toDouble()?.let { return it }
            (v as? String)?.toDoubleOrNull()?.let { return it }
        }
        return null
    }

    fun canSpend(route: Route): Boolean? = runCatching { readKeyState(Http.get(route, "/key")) }.getOrNull()

    fun outOfCredit(route: Route): Boolean = canSpend(route) == false
}
