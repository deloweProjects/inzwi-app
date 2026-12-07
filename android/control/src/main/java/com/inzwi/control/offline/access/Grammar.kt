package com.inzwi.control.offline.access

/**
 * What the user can say to the access layer: Voice Access-style commands + TalkBack-style navigation.
 * Port of windows/src/control/offline/access/grammar.py. Deterministic, instant, offline. English only
 * (Shona / Ndebele reach here after translation, or through the brain's phrase tables).
 */
data class AccessCommand(val kind: String, val args: Map<String, Any?> = emptyMap())

object Grammar {
    val NUMBER_WORDS = mapOf(
        "one" to 1, "two" to 2, "three" to 3, "four" to 4, "five" to 5, "six" to 6, "seven" to 7, "eight" to 8,
        "nine" to 9, "ten" to 10, "eleven" to 11, "twelve" to 12, "thirteen" to 13, "fourteen" to 14,
        "fifteen" to 15, "sixteen" to 16, "seventeen" to 17, "eighteen" to 18, "nineteen" to 19, "twenty" to 20,
        "to" to 2, "too" to 2, "for" to 4, // what speech recognition often writes for a bare number
    )
    private val NUM = "(\\d{1,3}|" + NUMBER_WORDS.keys.joinToString("|") + ")"

    /** Spoken -> executor key / shortcut name. */
    val SHORTCUTS = mapOf(
        "copy" to "copy", "copy that" to "copy", "copy it" to "copy", "paste" to "paste", "paste it" to "paste",
        "paste that" to "paste", "cut" to "cut", "cut that" to "cut", "select all" to "select_all",
        "select everything" to "select_all", "go back" to "back", "back" to "back", "go home" to "home",
        "home" to "home", "home screen" to "home", "go to the home screen" to "home",
        "recent apps" to "recents", "show recent apps" to "recents", "switch apps" to "recents",
        "open notifications" to "notifications", "show notifications" to "notifications", "notifications" to "notifications",
        "quick settings" to "quick settings", "open quick settings" to "quick settings",
        "lock the phone" to "lock", "lock screen" to "lock", "take a screenshot" to "screenshot",
    )

    private const val POLITE = "(?:(?:please|inzwi|hey inzwi|okay|ok|can you|could you)[ ,]+)*"
    private const val TAIL = "(?:[ ,]+(?:please|now|for me))*"

    private val PATTERNS: List<Pair<String, Regex>> = listOf(
        "show_numbers" to "show (?:me )?(?:the )?(?:numbers|labels|options)|number (?:the |all )?(?:items|buttons|links|things|everything)|" +
            "what can i (?:tap|click|press|choose|select)(?: here)?|(?:list|give me) (?:the )?(?:numbers|options)",
        "more_numbers" to "more numbers|(?:the )?next numbers|more options|keep going with the numbers",
        "hide_numbers" to "hide (?:the )?(?:numbers|labels)|stop numbers|clear (?:the )?numbers",
        "pick" to "(?:(?:tap|click|press|choose|pick|select|open|activate)(?: on)?(?: number| item| option)?|number|item|option) $NUM",
        "activate" to "(?:tap|click|press|open|activate|select|choose) (?:it|that|this|that one|this one)|double tap",
        "headings" to "(?:list|read|say|tell me)(?: me)?(?: all)? (?:the )?headings|what are the headings",
        "heading" to "(?:(?:go|jump|move) to (?:the )?)?(next|previous|first|last) heading",
        "where" to "where am i|where are we|what(?:'s| is) (?:on )?(?:this|here)(?: page| screen)?|what can i do here|" +
            "what is this (?:page|screen|app)|orient me|what am i looking at",
        "shortcut" to SHORTCUTS.keys.sortedByDescending { it.length }.joinToString("|") { Regex.escape(it) },
    ).map { (k, p) -> k to Regex("^$POLITE(?:$p)$TAIL$", RegexOption.IGNORE_CASE) }

    fun number(word: String): Int? = word.lowercase().toIntOrNull() ?: NUMBER_WORDS[word.lowercase()]

    fun match(text: String?, numbersShowing: Boolean = false): AccessCommand? {
        val t = (text ?: "").trim().lowercase().replace(Regex("\\s+"), " ").trim(' ', '.', '!', '?')
        if (t.isEmpty()) return null
        if (numbersShowing) { // after "show numbers", a bare number picks it, like Voice Access
            Regex("^$NUM$").find(t)?.let { m -> number(m.groupValues[1])?.let { return AccessCommand("pick", mapOf("n" to it)) } }
        }
        for ((kind, re) in PATTERNS) {
            val m = re.find(t) ?: continue
            return when (kind) {
                "pick" -> number(m.groupValues[1])?.let { AccessCommand("pick", mapOf("n" to it)) }
                "heading" -> AccessCommand("heading", mapOf("dir" to m.groupValues[1]))
                "shortcut" -> SHORTCUTS[strip(t)]?.let { AccessCommand("shortcut", mapOf("name" to it)) }
                else -> AccessCommand(kind)
            }
        }
        return null
    }

    private fun strip(t: String) =
        t.replace(Regex("^$POLITE", RegexOption.IGNORE_CASE), "").replace(Regex("$TAIL$", RegexOption.IGNORE_CASE), "").trim()
}
