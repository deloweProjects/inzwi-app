package com.inzwi.brain.online

import com.inzwi.control.online.Tools
import com.inzwi.control.priorityRules
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.ModelTier
import com.inzwi.core.Prompts
import com.inzwi.core.RiskLevel
import com.inzwi.core.ScreenSnapshot
import com.inzwi.providers.Providers
import com.inzwi.providers.Task
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

/**
 * Native tool-calling agent: the brain's online mode (port of windows/src/brain/online/tool_agent.py).
 *
 * Every Inzwi action is a function tool, and one user request is one growing conversation:
 *
 *     system + user(request, context, first screen)
 *     -> assistant tool_calls [web_search, see, ...]   (INFO: run here at once)
 *     -> assistant tool_call  [click(7)]               (ACT: handed to the agent loop as an ActionPlan)
 *     -> tool result = what happened + the NEW screen  (next call)  -> ... -> speak(...)
 *
 * The executor's Safety Lock still gates every ACT. The brain always works in English.
 */
class ToolAgent(
    private val providers: Providers,
    private val info: InfoTools,
) {
    /** The brain's own read-only helpers, injected by the app (web search, eyes, memory, apps). */
    class InfoTools(
        val webSearch: (String) -> String = { "Web search isn't available." },
        val see: (task: String, source: String, question: String) -> String = { _, _, _ -> "The eyes aren't available." },
        val remember: (String) -> Boolean = { false },
        val forget: (String) -> List<String> = { emptyList() },
        val listApps: () -> List<String> = { emptyList() },
    )

    class Thread(val goal: String, val tier: ModelTier, val language: LanguageMode) {
        val session = "inzwi-" + UUID.randomUUID().toString().replace("-", "").take(16)
        val messages = JSONArray()
        var pendingId: String? = null
        var newLanguage: LanguageMode? = null
    }

    sealed class Step {
        data class Act(val plan: ActionPlan) : Step()
        data class Final(val reply: String, val newLanguage: LanguageMode? = null, val tasks: List<Pair<String, Boolean>>? = null) : Step()
    }

    private fun fn(name: String, description: String, props: JSONObject, required: List<String>) = Tools.fn(name, description, props, required)
    private fun str(d: String? = null) = JSONObject().put("type", "string").apply { if (d != null) put("description", d) }

    private val brainTools: List<JSONObject> = listOf(
        fn("see", "Look with Inzwi's eyes. source 'camera' for the world in front of the user, 'screen' for pictures, " +
            "scanned pages or apps the elements can't read. You get back what to tell the user.",
            JSONObject().put("task", JSONObject().put("type", "string").put("enum", JSONArray(listOf("describe", "read_text", "find", "colour", "light"))))
                .put("source", JSONObject().put("type", "string").put("enum", JSONArray(listOf("camera", "screen"))))
                .put("question", str("What the user wants to know, in their words.")), listOf("task", "source")),
        fn("web_search", "Live web answer: news, weather, sports, prices, exchange rates, recent facts.",
            JSONObject().put("query", str("A complete, self-contained question (add place and date).")), listOf("query")),
        fn("remember", "Save a short third-person fact about the user, ONLY when they asked or agreed. Never secrets.",
            JSONObject().put("fact", str()), listOf("fact")),
        fn("forget", "Delete saved facts about a topic ('everything' = all), when the user asks.",
            JSONObject().put("topic", str()), listOf("topic")),
        Tools.act("send_email", "Send an email with Gmail. Inzwi finds the address and asks the user to confirm first.",
            JSONObject().put("to", str("Who, exactly as the user said it (name or address).")).put("subject", str())
                .put("body", str("A short natural email from the user, signed with their name if known.")), listOf("to", "subject", "body")),
        Tools.act("call", "Phone someone. Inzwi finds the number in the contacts and asks the user to confirm first.",
            JSONObject().put("who", str("A contact name as the user said it, or a phone number.")), listOf("who")),
        Tools.act("send_sms", "Send a text message (SMS). Inzwi asks the user to confirm first.",
            JSONObject().put("who", str()).put("message", str()), listOf("who", "message")),
        fn("speak", "Answer the user and finish the request: conversation, answers, and the final report of what you " +
            "did and what is on screen now, ending with what they can do next.",
            JSONObject().put("reply", str("What Inzwi says aloud: plain spoken text, no markdown or lists.")).put("tasks", Tools.TASKS), listOf("reply")),
        fn("switch_language", "Switch Inzwi's language when the user asks (en, sn = Shona, nd = Ndebele).",
            JSONObject().put("language", JSONObject().put("type", "string").put("enum", JSONArray(listOf("en", "sn", "nd"))))
                .put("reply", str("A short confirmation, in English.")), listOf("language", "reply")),
    )

    val tools: JSONArray get() = JSONArray(Tools.controlTools() + brainTools)

    fun start(goal: String, tier: ModelTier, language: LanguageMode, context: String): Thread {
        val t = Thread(goal, tier, language)
        val system = listOf(Prompts.SYSTEM, Prompts.TIER.getValue(tier), priorityRules(),
            "The user's language this turn: ${language.spokenName}. Write every reply in English: Inzwi translates it.")
            .joinToString("\n\n")
        t.messages.put(JSONObject().put("role", "system").put("content", system))
        t.messages.put(JSONObject().put("role", "user").put("content", "REQUEST: $goal\n\n$context"))
        return t
    }

    /** The next step. [result] is what the last action did; [snapshot] the screen now. */
    fun next(t: Thread, snapshot: ScreenSnapshot?, result: String?): Step {
        val screen = Prompts.screenBlock(snapshot)
        val pending = t.pendingId
        if (pending != null) {
            t.messages.put(JSONObject().put("role", "tool").put("tool_call_id", pending).put("content", "${result ?: "done"}\n\n$screen"))
            t.pendingId = null
        } else {
            val first = t.messages.getJSONObject(t.messages.length() - 1)
            if (first.optString("role") == "user" && !first.optString("content").contains("SCREEN:")) {
                first.put("content", first.getString("content") + "\n\n" + screen)
            }
        }
        repeat(INNER_ROUNDS) {
            val msg = providers.chat(if (t.tier == ModelTier.REASONING) Task.CHAT_DEEP else Task.CHAT_FAST,
                t.messages, tools, t.session, maxTokens = if (t.tier == ModelTier.REASONING) 4000 else 1500)
            t.messages.put(assistant(msg))
            val calls = msg.optJSONArray("tool_calls")
            if (calls == null || calls.length() == 0) {
                return Step.Final(msg.optString("content").trim().ifBlank { "Sorry, I lost my train of thought. Could you say that again?" }, t.newLanguage)
            }
            var act: Step? = null
            for (i in 0 until calls.length()) {
                val call = calls.getJSONObject(i)
                val id = call.optString("id")
                val f = call.optJSONObject("function") ?: JSONObject()
                val name = f.optString("name")
                val args = runCatching { JSONObject(f.optString("arguments").ifBlank { "{}" }) }.getOrDefault(JSONObject())
                if (act != null) { toolResult(t, id, "Skipped: one device action at a time. Ask again after seeing the result."); continue }
                when (name) {
                    "speak" -> { toolResult(t, id, "said"); act = Step.Final(args.optString("reply"), t.newLanguage, tasks(args)) }
                    "switch_language" -> {
                        t.newLanguage = LanguageMode.of(args.optString("language"))
                        toolResult(t, id, "switched")
                        act = Step.Final(args.optString("reply"), t.newLanguage)
                    }
                    in INFO -> toolResult(t, id, runInfo(name, args).take(MAX_RESULT))
                    else -> {
                        val plan = brainPlan(name, args, t.tier) ?: Tools.plan(name, args, t.tier)
                        if (plan == null) toolResult(t, id, "FAILED: unknown tool $name")
                        else { t.pendingId = id; act = Step.Act(plan) }
                    }
                }
            }
            act?.let { return it }
        }
        return Step.Final("I looked things up but couldn't finish. Could you tell me a bit more?", t.newLanguage)
    }

    private fun tasks(a: JSONObject): List<Pair<String, Boolean>>? = a.optJSONArray("tasks")?.let { arr ->
        (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.map { it.optString("task") to it.optBoolean("done") }
    }

    private fun brainPlan(name: String, a: JSONObject, tier: ModelTier): ActionPlan? {
        val reply = a.optString("say")
        return when (name) {
            "send_email" -> ActionPlan(Actions.SEND_EMAIL, reply = reply, risk = RiskLevel.HIGH, modelTier = tier, done = true,
                email = mapOf("to" to a.optString("to"), "subject" to a.optString("subject"), "body" to a.optString("body")))
            "call" -> ActionPlan(Actions.CALL, textInput = a.optString("who"), reply = reply, risk = RiskLevel.HIGH, modelTier = tier)
            "send_sms" -> ActionPlan(Actions.SEND_SMS, textInput = a.optString("who"), reply = reply, risk = RiskLevel.HIGH,
                modelTier = tier, email = mapOf("body" to a.optString("message")))
            else -> null
        }
    }

    private fun runInfo(name: String, a: JSONObject): String = try {
        when (name) {
            "web_search" -> info.webSearch(a.optString("query"))
            "see" -> info.see(a.optString("task", "describe"), a.optString("source", "camera"), a.optString("question"))
            "remember" -> if (info.remember(a.optString("fact"))) "saved" else "not saved (empty, a secret, or already known)"
            "forget" -> info.forget(a.optString("topic")).let { if (it.isEmpty()) "nothing matched" else "forgot: ${it.joinToString("; ")}" }
            "list_apps" -> "Apps: " + info.listApps().take(60).joinToString(", ")
            else -> "FAILED: unknown tool $name"
        }
    } catch (e: Exception) {
        Log.w(TAG, "$name failed: ${e.message}")
        "FAILED: ${e.message}"
    }

    private fun toolResult(t: Thread, id: String, content: String) {
        t.messages.put(JSONObject().put("role", "tool").put("tool_call_id", id).put("content", content))
    }

    /** Send the assistant turn back unchanged except for fields providers reject. */
    private fun assistant(msg: JSONObject): JSONObject {
        val out = JSONObject(msg.toString())
        for (k in listOf("refusal", "audio", "function_call", "annotations", "reasoning", "reasoning_content", "reasoning_details")) out.remove(k)
        out.put("role", "assistant")
        if (!out.has("content")) out.put("content", JSONObject.NULL)
        return out
    }

    companion object {
        private const val TAG = "inzwi.agent"
        const val INNER_ROUNDS = 4
        const val MAX_RESULT = 2500
        val INFO = setOf("web_search", "see", "remember", "forget") + Tools.INFO_NAMES
    }
}
