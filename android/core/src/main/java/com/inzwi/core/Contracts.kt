package com.inzwi.core

/*
 * Inzwi shared contracts: the types every module codes against.
 * Port of windows/src/core/contracts.py. Changing this file affects every module: update every
 * user in the same change and say so in the PR title ("core: ...").
 */

/** The reply language. Values match the LLM JSON schema. */
enum class LanguageMode(val code: String, val spokenName: String) {
    EN("en", "English"),
    SN("sn", "Shona"),
    ND("nd", "Ndebele");

    companion object {
        fun of(code: String?): LanguageMode? =
            entries.firstOrNull { it.code == code?.trim()?.lowercase() }
    }
}

/** Model routing tier. FAST for quick turns, REASONING for summaries and plans. */
enum class ModelTier(val code: String) { FAST("fast"), REASONING("deep") }

enum class RiskLevel(val code: String) {
    LOW("low"), HIGH("high");

    companion object {
        fun of(value: Any?): RiskLevel =
            if (value is RiskLevel) value
            else if (value?.toString()?.trim()?.lowercase() == "high") HIGH else LOW
    }
}

object Actions {
    const val CLICK = "click"
    const val TYPE = "type"
    const val SUMMARIZE = "summarize"
    const val SPEAK_ONLY = "speak_only"
    const val SCROLL_DOWN = "scroll_down"
    const val SCROLL_UP = "scroll_up"
    const val OPEN_APP = "open_app"
    const val OPEN_URL = "open_url"
    const val PRESS_KEY = "press_key"     // Android: a system key (back, home, recents, notifications)
    const val HOTKEY = "hotkey"           // Android: a named system action (copy, paste, select_all...)
    const val SWITCH_WINDOW = "switch_window"
    const val WAIT = "wait"
    const val LOOK = "look"
    const val WEB_SEARCH = "web_search"
    const val SEND_EMAIL = "send_email"
    const val CALL = "call"               // Android: phone call (Safety Lock)
    const val SEND_SMS = "send_sms"       // Android: text message (Safety Lock)

    val ALL = listOf(
        CLICK, TYPE, SUMMARIZE, SPEAK_ONLY, SCROLL_DOWN, SCROLL_UP, OPEN_APP, OPEN_URL, PRESS_KEY,
        HOTKEY, SWITCH_WINDOW, WAIT, LOOK, WEB_SEARCH, SEND_EMAIL, CALL, SEND_SMS,
    )

    /** Actions that end a multi-step request (the reply is spoken, nothing else runs). */
    val TERMINAL = setOf(SUMMARIZE, SPEAK_ONLY)
}

object Limits {
    const val MAX_AGENT_STEPS = 12
    const val MAX_ELEMENTS = 50
    const val MAX_PAGE_TEXT_CHARS = 2500
    const val MAX_TREE_DEPTH = 25
}

const val REDACTED_PLACEHOLDER = "[REDACTED_SENSITIVE_FIELD]"

/** Name / view-id substrings that mark a field as sensitive. */
val SENSITIVE_KEYWORDS = listOf("password", "pin", "cvv", "cvc", "card", "secret", "otp")

/** Deterministic Safety Lock keywords checked on the target element name. */
val HIGH_RISK_KEYWORDS = listOf("submit", "delete", "pay", "remove", "send", "erase", "shutdown", "logout")

const val DISCLAIMER = "AI can make mistakes. Always check important forms."

/** One element of the Android accessibility tree, as the brain sees it. */
data class UIElement(
    val id: String,
    val name: String,
    val controlType: String,
    val bounds: IntArray = IntArray(4),   // left, top, right, bottom in screen pixels
    val isSensitive: Boolean = false,
    val clickable: Boolean = false,
    val editable: Boolean = false,
    val scrollable: Boolean = false,
) {
    override fun equals(other: Any?): Boolean =
        other is UIElement && other.id == id && other.name == name && other.controlType == controlType
    override fun hashCode(): Int = id.hashCode() * 31 + name.hashCode()
}

/** What is on screen right now: the app, its elements, its text. */
data class ScreenSnapshot(
    val windowTitle: String,
    val elements: List<UIElement> = emptyList(),
    val pageText: String = "",
    val packageName: String = "",
)

/** A parsed, validated decision of the brain. */
data class ActionPlan(
    val action: String,
    val elementId: String? = null,
    val textInput: String? = null,
    val reply: String = "",
    val newLanguage: LanguageMode? = null,
    val risk: RiskLevel = RiskLevel.LOW,
    val modelTier: ModelTier = ModelTier.FAST,
    val reason: String = "",
    val done: Boolean = true,
    val pressEnter: Boolean = false,
    val remember: String? = null,
    val forget: String? = null,
    val email: Map<String, String>? = null,
    val tasks: List<Pair<String, Boolean>>? = null,
)

/** Everything the window shows. The app owns it and changes it. */
data class HudState(
    val status: String = Status.READY,
    val transcript: String = "",
    val reply: String = "",
    val languageMode: LanguageMode = LanguageMode.EN,
    val activeModelTier: ModelTier = ModelTier.FAST,
    val pendingConfirmation: ActionPlan? = null,
    val errorMessage: String? = null,
    val online: Boolean = true,
    val accessMode: String = "smart",
)

object Status {
    const val READY = "Ready"
    const val LISTENING = "Listening"
    const val THINKING = "Thinking"
    const val SPEAKING = "Speaking"
    const val SAFETY_LOCK = "Safety Lock"
    const val ERROR = "Error"
}

data class ExecutionResult(
    val executed: Boolean,
    val blockedBySafetyLock: Boolean = false,
    val message: String = "",
)

// --------------------------------------------------------------------------- interfaces

/** Reads what is on screen. Implemented by screen.ScreenReader. Never clicks. */
interface Reader {
    fun capture(): ScreenSnapshot
    fun focused(): UIElement?
}

/** The hands. Implemented by actions.Executor; the Safety Lock is enforced there. */
interface Actor {
    fun execute(plan: ActionPlan): ExecutionResult
    fun confirmPending(): ExecutionResult
    fun cancelPending()
    val pending: ActionPlan?
}

/** Talking. Implemented by speech.Voice. */
interface Speaker {
    fun speak(text: String, language: LanguageMode, englishFallback: String? = null)
    fun stop()
    fun chime(kind: String)          // "startup" | "listen" | "warning" | "ok"
    val isSpeaking: Boolean
}

/** What Inzwi's window shows. Implemented by appui.AppUi. */
interface Display {
    fun update(state: HudState)
    fun showSafetyLock(plan: ActionPlan)
    fun hideSafetyLock()
}
