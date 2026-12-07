package com.inzwi.control.online

import com.inzwi.actions.Executor
import com.inzwi.control.Channel
import com.inzwi.control.ONLINE_ORDER
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.ModelTier
import com.inzwi.core.RiskLevel
import org.json.JSONArray
import org.json.JSONObject

/**
 * Device-control tools for the online agent, grouped by channel (port of windows/src/control/online/tools.py).
 *
 *     val schemas = Tools.controlTools()          // tree, system keys, apps, vision
 *     val plan = Tools.plan(name, args, tier)     // one ACT tool call -> an ActionPlan, or null
 *
 * ACT tools become one ActionPlan that the executor runs, so the Safety Lock still gates them.
 */
object Tools {
    private fun prop(type: String, description: String? = null) = JSONObject().put("type", type).apply {
        if (description != null) put("description", description)
    }

    val SAY = prop("string", "One short sentence Inzwi says aloud while doing this, in plain words.")
    val DONE = prop("boolean", "true = this action finishes the whole request. false = show me the screen afterwards.")
    val RISK = JSONObject().put("type", "string").put("enum", JSONArray(listOf("low", "high")))
        .put("description", "high for anything irreversible, financial or data-sharing (send, submit, pay, delete, " +
            "call, post, sign out). Inzwi then asks the user to confirm first.")
    val RISK_REASON = prop("string", "Why it is high risk (required when risk is high).")
    val TASKS = JSONObject().put("type", "array")
        .put("description", "Your checklist when the request has 2+ separate parts, each with done=true once it really worked.")
        .put("items", JSONObject().put("type", "object").put("properties", JSONObject()
            .put("task", prop("string")).put("done", prop("boolean"))).put("required", JSONArray(listOf("task", "done"))))
    val ELEMENT = prop("string", "An id from the ELEMENTS list of the CURRENT screen. Never invent one.")

    fun fn(name: String, description: String, props: JSONObject, required: List<String> = emptyList()): JSONObject =
        JSONObject().put("type", "function").put("function", JSONObject()
            .put("name", name).put("description", description)
            .put("parameters", JSONObject().put("type", "object").put("properties", props).put("required", JSONArray(required))))

    /** A device action: always carries say / done / risk (and the checklist). */
    fun act(name: String, description: String, props: JSONObject, required: List<String> = emptyList()): JSONObject {
        props.put("say", SAY).put("done", DONE).put("risk", RISK).put("risk_reason", RISK_REASON).put("tasks", TASKS)
        return fn(name, description, props, required + listOf("say", "done", "risk"))
    }

    private fun treeTools() = listOf(
        act("click", "Tap an element on the current screen.", JSONObject().put("element_id", ELEMENT), listOf("element_id")),
        act("type_text", "Type text into a text box (search, message, form field).", JSONObject()
            .put("element_id", ELEMENT).put("text", prop("string"))
            .put("press_enter", prop("boolean", "Press the keyboard's Enter / search key after typing.")), listOf("element_id", "text")),
        act("scroll", "Scroll the screen (or one list).", JSONObject()
            .put("direction", JSONObject().put("type", "string").put("enum", JSONArray(listOf("down", "up"))))
            .put("element_id", ELEMENT), listOf("direction")),
    )

    private fun systemTools() = listOf(
        act("system_key", "A phone key or system action: back, home, recents, notifications, quick settings, " +
            "copy, paste, cut, select_all.", JSONObject().put("name", JSONObject().put("type", "string")
            .put("enum", JSONArray(Executor.HOTKEYS.sorted()))), listOf("name")),
    )

    private fun appTools() = listOf(
        act("open_app", "Open an installed app by name: WhatsApp, Chrome, Gmail, YouTube, Phone, Messages, Camera, " +
            "Settings... Call list_apps first if unsure.", JSONObject().put("name", prop("string")), listOf("name")),
        act("open_url", "Open a web address in the browser.", JSONObject().put("url", prop("string")), listOf("url")),
    )

    private fun visionTools() = listOf(
        act("wait", "Let the screen finish loading, then look at it again.", JSONObject()),
    )

    val INFO_TOOLS: List<JSONObject> = listOf(
        fn("list_apps", "The names of the apps installed on this phone. Read-only, instant.", JSONObject()),
    )
    val INFO_NAMES = setOf("list_apps")

    private fun channelTools(c: Channel): List<JSONObject> = when (c) {
        Channel.TREE -> treeTools()
        Channel.SYSTEM -> systemTools()
        Channel.APPS -> appTools() + INFO_TOOLS
        Channel.VISION -> visionTools()
    }

    /** Every control tool, best channel first. */
    fun controlTools(order: List<Channel> = ONLINE_ORDER): List<JSONObject> = order.flatMap(::channelTools)

    /** Map one control ACT call onto an ActionPlan. Null = not a control tool. */
    fun plan(name: String, a: JSONObject, tier: ModelTier = ModelTier.FAST): ActionPlan? {
        val reply = a.optString("say").ifBlank { a.optString("reply") }
        val risk = RiskLevel.of(a.optString("risk", "low"))
        val done = a.optBoolean("done", true)
        val element = a.optString("element_id").takeIf { it.isNotBlank() && it != "null" }
        val tasks = a.optJSONArray("tasks")?.let { arr ->
            (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.map { it.optString("task") to it.optBoolean("done") }
        }
        fun p(action: String, text: String? = null, el: String? = element, d: Boolean = done, enter: Boolean = false) =
            ActionPlan(action, el, text, reply, null, risk, tier, a.optString("risk_reason"), d, enter, tasks = tasks)
        return when (name) {
            "click" -> p(Actions.CLICK)
            "type_text" -> p(Actions.TYPE, a.optString("text"), enter = a.optBoolean("press_enter", false))
            "scroll" -> p(if (a.optString("direction") == "up") Actions.SCROLL_UP else Actions.SCROLL_DOWN)
            "system_key" -> p(Actions.HOTKEY, a.optString("name"), el = null)
            "open_app" -> p(Actions.OPEN_APP, a.optString("name"), el = null)
            "open_url" -> p(Actions.OPEN_URL, a.optString("url"), el = null)
            "wait" -> p(Actions.WAIT, el = null, d = false)
            else -> null
        }
    }
}
