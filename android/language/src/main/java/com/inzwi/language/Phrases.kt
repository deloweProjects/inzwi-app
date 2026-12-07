package com.inzwi.language

import com.inzwi.core.LanguageMode
import com.inzwi.core.LanguageMode.EN
import com.inzwi.core.LanguageMode.ND
import com.inzwi.core.LanguageMode.SN

/**
 * Quick-intent replies and "still working" lines, per language
 * (port of windows/src/language/quick_intents.py and waiting.py).
 * Native-speaker review wanted: keep the keys and {placeholders}, change the words freely.
 */
object QuickIntents {
    val WHAT_NEXT: Map<String, Map<LanguageMode, String>> = mapOf(
        "chrome" to mapOf(
            EN to "I can search for something, open a website, or check your email. What would you like to do?",
            SN to "Ndinogona kutsvaga chimwe chinhu, kuvhura website, kana kutarisa ma-email enyu. Munoda kuitei?",
            ND to "Ngingadinga okuthile, ngivule i-website, kumbe ngihlole ama-email akho. Ufuna ukwenzani?",
        ),
        "gmail" to mapOf(
            EN to "Would you like me to read your latest emails, or write a new one?",
            SN to "Munoda kuti ndiverenge ma-email matsva, kana kunyora imwe itsva?",
            ND to "Ufuna ngifunde ama-email amatsha, kumbe ngibhale elitsha?",
        ),
        "youtube" to mapOf(
            EN to "What would you like to watch or listen to?",
            SN to "Munoda kuona kana kuteerera chii?",
            ND to "Ufuna ukubukela kumbe ukulalela ini?",
        ),
        "whatsapp" to mapOf(
            EN to "Who would you like to message, or shall I check for new messages?",
            SN to "Munoda kutumira meseji kuna ani, kana kuti nditarise meseji itsva?",
            ND to "Ufuna ukuthumela umlayezo kubani, kumbe ngihlole imilayezo emitsha?",
        ),
        "settings" to mapOf(
            EN to "I can help with sound, display, Wi-Fi or Bluetooth. What would you like to change?",
            SN to "Ndinogona kubatsira neinzwi, screen, Wi-Fi kana Bluetooth. Munoda kuchinja chii?",
            ND to "Ngingasiza ngomsindo, isikrini, i-Wi-Fi kumbe i-Bluetooth. Ufuna ukuguqula ini?",
        ),
        "phone" to mapOf(
            EN to "Who would you like to call?",
            SN to "Munoda kufonera ani?",
            ND to "Ufuna ukufonela bani?",
        ),
        "messages" to mapOf(
            EN to "Shall I read your latest messages, or write a new one?",
            SN to "Ndiverenge meseji dzenyu dzichangouya here, kana kunyora itsva?",
            ND to "Ngifunde imilayezo yakho yamuva, kumbe ngibhale omutsha?",
        ),
    )
    val OPENING = mapOf(EN to "I've opened {label}.", SN to "Ndavhura {label}.", ND to "Ngivule i-{label}.")
    val ONE_MOMENT = mapOf(EN to "One moment.", SN to "Mirai zvishoma.", ND to "Ake ulinde.")
    val LANGUAGE_SWITCHED = mapOf(
        EN to "Okay, I'll speak English. What would you like to do?",
        SN to "Zvakanaka, ndichataura chiShona. Munoda kuitei?",
        ND to "Kulungile, ngizakhuluma isiNdebele. Ufuna ukwenzani?",
    )

    fun opened(key: String, label: String, language: LanguageMode): String {
        val open = (OPENING[language] ?: OPENING.getValue(EN)).replace("{label}", label)
        val next = WHAT_NEXT[key]?.let { it[language] ?: it[EN] }
            ?: OfflineCommands.say("opened", language, "label" to label).substringAfter(". ", "")
        return "$open $next".trim()
    }
}

object Waiting {
    val STILL_WORKING: Map<LanguageMode, List<String>> = mapOf(
        EN to listOf("Still working on it.", "Bear with me, I'm still on it.", "Almost there.", "This is taking a moment, but I'm on it."),
        SN to listOf("Ndichiri kuzviita.", "Mirai zvishoma, ndichiri kushanda.", "Ndava pedyo.", "Zviri kutora nguva, asi ndiri kuzviita."),
        ND to listOf("Ngisakwenza.", "Ake ulinde, ngisasebenza.", "Sengiseduze.", "Kuthatha isikhathi, kodwa ngiyakwenza."),
    )

    /** The line for the [turn]-th wait (1, 2, 3...). Only the English first line names the task. */
    fun stillWorking(language: LanguageMode, turn: Int, task: String = ""): String {
        if (language == EN && task.isNotBlank() && turn == 1) return "Still working on $task."
        val lines = STILL_WORKING[language] ?: STILL_WORKING.getValue(EN)
        return lines[(turn - 1).mod(lines.size)]
    }
}
