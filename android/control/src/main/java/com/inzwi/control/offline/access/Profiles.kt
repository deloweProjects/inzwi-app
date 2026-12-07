package com.inzwi.control.offline.access

import java.util.concurrent.CopyOnWriteArrayList

/**
 * How much Inzwi does on its own: five access modes switched by voice
 * (port of windows/src/control/offline/access/profiles.py).
 *
 *     quiet         Inzwi only speaks when spoken to.
 *     voice access  You drive the phone by voice: "show numbers", "tap 4", "go back". The AI never taps by itself.
 *     reader        Inzwi reads each new screen as it opens. The AI doesn't tap. (Works beside TalkBack.)
 *     hybrid        Voice access + reader: the user drives, Inzwi reads and taps by voice.
 *     smart         The default: the AI does whole tasks ("reply to Tendai on WhatsApp").
 *
 * The conversation never stops in any mode: the talk button always reaches Inzwi.
 */
object Modes {
    const val QUIET = "quiet"
    const val VOICE_ACCESS = "voice_access"
    const val READER = "reader"
    const val HYBRID = "hybrid"
    const val SMART = "smart"
    val ORDER = listOf(QUIET, VOICE_ACCESS, READER, HYBRID, SMART)
    val SPOKEN = mapOf(QUIET to "quiet", VOICE_ACCESS to "voice access", READER to "screen reader", HYBRID to "hybrid", SMART to "smart")
}

data class Profile(
    val name: String,
    val announceWindows: Boolean,   // speak up when a new screen opens
    val echoFocus: Boolean,         // read the focused element as the user moves
    val aiDrives: Boolean,          // the AI may tap and type by itself for a task
)

object Profiles {
    val ALL: Map<String, Profile> = mapOf(
        Modes.QUIET to Profile(Modes.QUIET, announceWindows = false, echoFocus = false, aiDrives = true),
        Modes.VOICE_ACCESS to Profile(Modes.VOICE_ACCESS, announceWindows = false, echoFocus = false, aiDrives = false),
        Modes.READER to Profile(Modes.READER, announceWindows = true, echoFocus = true, aiDrives = false),
        Modes.HYBRID to Profile(Modes.HYBRID, announceWindows = true, echoFocus = true, aiDrives = false),
        Modes.SMART to Profile(Modes.SMART, announceWindows = true, echoFocus = false, aiDrives = true),
    )

    private const val P = "(?:(?:please|inzwi|hey inzwi|okay|ok|can you|could you|now)[ ,]+)*"
    private const val T = "(?:[ ,]+(?:please|now|mode|for now|for me))*"
    private const val GO = "(?:switch|change|go|turn|set|put|move|get)(?: (?:yourself|it|inzwi))?(?: (?:on|over|back))?(?: (?:to|into|in))? "

    /** A mode name said with a verb ("switch to hybrid") or with "mode" ("hybrid mode"), never bare. */
    private fun mode(words: String) = "(?:$GO|use |(?:back )?to )(?:$words)(?: mode)?|(?:$words) mode"

    private val SWITCHES: List<Pair<String, Regex>> = listOf(
        Modes.HYBRID to "(?:let me|i(?:'d like| want| wanna)(?: to)?|can i) (?:try )?(?:to )?(?:use|drive|control|have) " +
            "(?:the |my |this )?(?:phone|mobile|cell ?phone)(?: myself| by myself| on my own| for a (?:bit|while))?|" +
            "i(?:'ll| will) do it myself|hands off|step back|let me drive|" + mode("hybrid|both|voice access and (?:talkback|screen reader|reader)"),
        Modes.SMART to "(?:you )?take (?:it )?over|you (?:can )?drive(?: now)?|you do it|i'?m done using (?:it|the phone)|" +
            "(?:go )?back to normal|be smart|" + mode("smart|normal"),
        Modes.QUIET to "(?:stay|keep|be) quiet unless i (?:ask|talk to you)|don'?t (?:interrupt(?: me)?|talk unless i ask)|" +
            "only (?:talk|speak) when i (?:ask|talk to you)|go quiet|" + mode("quiet|silent"),
        Modes.VOICE_ACCESS to "(?:just )?voice access(?: only)?|voice control only|let me tap by voice|" + mode("voice access|voice control"),
        Modes.READER to "(?:just )?screen reader(?: only)?|read (?:things|the screen|everything) (?:out )?as i (?:go|move)|" +
            mode("screen reader|reader|reading"),
    ).map { (n, p) -> n to Regex("^$P(?:$p)$T$", RegexOption.IGNORE_CASE) }

    private val WHICH = Regex("^$P(?:what|which) mode (?:are you in|is (?:this|on|it)|am i in)|what(?:'s| is) (?:the|your) (?:current )?mode$",
        RegexOption.IGNORE_CASE)

    /** The mode the user asked for, or null. "which mode" -> "which". */
    fun match(text: String?): String? {
        val t = (text ?: "").trim().lowercase().replace(Regex("\\s+"), " ").trim(' ', '.', '!', '?')
        if (t.isEmpty()) return null
        if (WHICH.containsMatchIn(t)) return "which"
        return SWITCHES.firstOrNull { it.second.containsMatchIn(t) }?.first
    }
}

/** The current mode; tells listeners (the app) when it changes. */
class ProfileState(start: String = Modes.SMART) {
    @Volatile var name: String = if (start in Profiles.ALL) start else Modes.SMART
        private set
    val current: Profile get() = Profiles.ALL.getValue(name)
    private val listeners = CopyOnWriteArrayList<(Profile) -> Unit>()

    fun listen(l: (Profile) -> Unit) { listeners += l }

    fun set(mode: String): Profile {
        val p = Profiles.ALL[mode] ?: return current
        name = p.name
        listeners.forEach { runCatching { it(p) } }
        return p
    }
}
