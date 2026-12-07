package com.inzwi.brain.offline

import com.inzwi.core.LanguageMode
import com.inzwi.core.Text

/**
 * Quick intents: language switches and opening the apps people use most, with a reply that tells
 * the user what they can do there (port of windows/src/brain/offline/intents.py).
 */
data class Intent(val kind: String, val target: String? = null, val language: LanguageMode? = null)

object Intents {
    /** Spoken app -> (key into language.QuickIntents.WHAT_NEXT, launcher name). */
    val TARGETS: Map<String, Pair<String, String>> = mapOf(
        "chrome" to ("chrome" to "chrome"), "google chrome" to ("chrome" to "chrome"), "the internet" to ("chrome" to "chrome"),
        "gmail" to ("gmail" to "gmail"), "my email" to ("gmail" to "gmail"), "my emails" to ("gmail" to "gmail"), "email" to ("gmail" to "gmail"),
        "youtube" to ("youtube" to "youtube"), "whatsapp" to ("whatsapp" to "whatsapp"), "settings" to ("settings" to "settings"),
        "the phone" to ("phone" to "phone"), "phone" to ("phone" to "phone"), "the dialer" to ("phone" to "phone"),
        "messages" to ("messages" to "messages"), "my messages" to ("messages" to "messages"), "sms" to ("messages" to "messages"),
    )

    private val SWITCH: List<Pair<LanguageMode, Regex>> = listOf(
        LanguageMode.SN to Regex("(?:switch|change) to shona|speak shona|(?:taura|taurai) (?:chi)?shona|shona please|in shona"),
        LanguageMode.ND to Regex("(?:switch|change) to (?:ndebele|zulu)|speak (?:ndebele|zulu)|khuluma isi(?:ndebele|zulu)|ndebele please|in ndebele"),
        LanguageMode.EN to Regex("(?:switch|change) to english|speak english|(?:taura|taurai) chirungu|khuluma isingisi|english please|in english"),
    )

    fun match(text: String): Intent? {
        val t = Text.squash(text).replace(Regex("^(?:please|inzwi|okay|ok)\\s+"), "").trim()
        if (t.isEmpty()) return null
        for ((lang, re) in SWITCH) if (re.matches(t)) return Intent("language", language = lang)
        val open = Regex("(?:open|launch|start|go to) (.+?)(?: app)?").matchEntire(t)?.groupValues?.get(1) ?: return null
        val target = TARGETS[open] ?: return null
        return Intent("open", target.second)
    }

    fun whatNextKey(launcherName: String): String =
        TARGETS.values.firstOrNull { it.second == launcherName }?.first ?: launcherName
}
