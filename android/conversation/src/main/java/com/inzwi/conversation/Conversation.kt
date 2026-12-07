package com.inzwi.conversation

import com.inzwi.core.Text

/*
 * The rules of a spoken turn: yes / no answers, hands-free follow-up answers, echo detection,
 * task checks, latency. Pure logic the app layer calls. Port of windows/src/conversation.
 */

/** Short spoken answers to a question or to the Safety Lock (English, Shona, Ndebele). */
object Replies {
    private val CONFIRM = Regex(
        "^\\s*(?:yes|yeah|yep|confirm(?:ed)?|proceed|go ahead|do it|ok(?:ay)?|sure|" +
            "hongu|ehe|ehoyi|ndizvo|simbisa|yebo|ye|kulungile|qinisekisa)\\b",
        RegexOption.IGNORE_CASE,
    )
    private val DECLINE = Regex(
        "^\\s*(?:no|nope|not now|later|maybe later|leave it|skip(?: it)?|don'?t|cancel|kanzura|kwete|aiwa|hatshi|cha)\\b",
        RegexOption.IGNORE_CASE,
    )

    fun isConfirmation(text: String?): Boolean = CONFIRM.containsMatchIn(text ?: "")
    fun isDecline(text: String?): Boolean = DECLINE.containsMatchIn(text ?: "")
}

/** Did the mic just hear Inzwi itself (phone speaker, no headset)? */
object Echo {
    const val SIMILARITY = 0.6

    private fun clean(s: String?) = (s ?: "").lowercase().replace(Regex("[^\\w ]"), "").trim()

    fun isEcho(heard: String?, spoken: String?): Boolean {
        val h = clean(heard)
        val s = clean(spoken)
        if (h.length < 8 || s.isEmpty()) return false
        if (s.contains(h)) return true
        return similarity(h, s) >= SIMILARITY
    }

    /** Ratcliff/Obershelp ratio, like Python's difflib.SequenceMatcher.ratio(). */
    fun similarity(a: String, b: String): Double = Text.similarity(a, b)
}

/**
 * Hands-free answers: after Inzwi asks a question, the mic opens by itself so the user can just
 * answer. It keeps going while the user keeps answering; silence, a tiny clip, an echo or a stray
 * word ends it.
 */
class HandsFree(private val limit: Int = LIMIT) {
    var count = 0
        private set

    fun reset() { count = 0 }

    /** Only after a question, while enabled, and at most [limit] answers in a row. */
    fun shouldListen(spoken: String?, enabled: Boolean = true, canListen: Boolean = true): Boolean {
        if (!enabled || !canListen || !(spoken ?: "").trimEnd().endsWith("?") || count >= limit) {
            reset(); return false
        }
        count++
        return true
    }

    /** Why a hands-free answer ends the run, or null to carry on. */
    fun ended(heard: String?, spoken: String?, isCommand: ((String) -> Boolean)? = null): String? {
        val h = heard?.trim().orEmpty()
        val why = when {
            h.isEmpty() -> "nothing heard"
            Echo.isEcho(h, spoken) -> "echo"
            isStrayWord(h, isCommand) -> "stray word"
            else -> null
        }
        if (why != null) reset()
        return why
    }

    companion object {
        const val LIMIT = 8
        const val FOLLOW_UP_SECONDS = 5.0
        const val SETTLE_MS = 700L

        /** A lone word that is not an answer: not yes / no, not a number, not a known command. */
        fun isStrayWord(heard: String, isCommand: ((String) -> Boolean)? = null): Boolean {
            val words = Regex("[\\w']+").findAll(heard).map { it.value }.toList()
            if (words.size != 1) return false
            val w = words[0]
            if (w.all(Char::isDigit) || Replies.isConfirmation(w) || Replies.isDecline(w)) return false
            if (isCommand != null && runCatching { isCommand(heard.trim()) }.getOrDefault(false)) return false
            return true
        }
    }
}

/** Per-turn latency: start(), mark("stt") after each stage, line() at the end. */
class TurnTimer(private val clock: () -> Long = System::nanoTime) {
    private var t0: Long? = null
    private var last = 0L
    private val marks = mutableListOf<String>()

    fun start() { t0 = clock(); last = t0!!; marks.clear() }

    fun mark(stage: String) {
        if (t0 == null) start()
        val now = clock()
        marks += "%s %.2fs".format(stage, (now - last) / 1e9)
        last = now
    }

    fun line(): String? {
        val start = t0 ?: return null
        t0 = null
        return "${marks.joinToString(" · ").ifEmpty { "-" }} | total %.2fs".format((clock() - start) / 1e9)
    }
}

/** Did the task really get done? The agent must not have given up, and its last step must not have failed. */
fun taskVerified(succeeded: Boolean, steps: List<String>): Boolean =
    succeeded && !(steps.isNotEmpty() && steps.last().contains("-> FAILED"))
