package com.inzwi.language

import com.inzwi.core.LanguageMode
import com.inzwi.core.Log

/**
 * The interpreter: the brain always works in English; the user hears and speaks their own language.
 * Port of windows/src/language/interpreter.py.
 *
 * 1. Detect what was actually said, every turn (offline, instant word lists).
 * 2. English passes straight through: no translation call.
 * 3. Shona / Ndebele (or a mix) is translated to English with the injected [Translate] function.
 *    A failed translation gives null: the caller gives the brain the original words.
 * 4. Replies go back in the language the user spoke, unless set to English only.
 */
fun interface Translate {
    /** kind = "request" | "reply". Returns "" or throws on failure. */
    fun translate(text: String, source: String, target: String, kind: String): String
}

data class Heard(
    val english: String,          // what the brain gets (the original words if translation failed)
    val spoken: LanguageMode,     // the language the user actually used this turn
    val translated: Boolean,
    val failed: Boolean = false,
)

object Detect {
    val ENGLISH_WORDS: Set<String> = """
a about after all also am an and any are as at be because been but by can could did do does done
for from get give go going good have he hello help her here hi his how i if in is it its just know
let like me more my no not now of off ok okay on one open or our out please read right say see
she show so some stop tell than thank thanks that the their them then there these they this to
too up us use want was we well what when where which who why will with would yes you your
again back close down email find first last mail make message next new page play quiet screen
search send start time today turn type volume what's where's who's it's i'm don't can't call text phone
""".trim().split(Regex("\\s+")).toSet()

    private val SHONA_BASE = """
ndi ndiri ndinoda ndoda ndapota ndatenda ndeipi ndiani ndiudze ndiratidze ndibatsire ndokumbira
vhura vhara tsvaga nyora verenga taura teerera rega mira enda dzokera ita tumira bvisa
chii chinhu chiri sei rini kupi ani zvino nhasi mangwana nezuro iye iwe ini isu imi ivo uyu iyi
ehe kwete hongu aiwa mhoro makadii maswera mangwanani masikati manheru zvakanaka zviri zvinhu
ndine une ane tine mune vane kuti asi uye kana nekuti saka chete zvakare zvese fonera
""".trim().split(Regex("\\s+")).toSet()

    private val NDEBELE_BASE = """
ngicela ngifuna ngiyabonga ngiyacela ngitshele ngibonise ngincedise sawubona salibonani unjani
vula vala dinga bhala bala khuluma lalela yima hamba buyela yenza thumela susa
yini njani nini ngaphi ngubani lamuhla kusasa izolo yena wena mina thina lina bona
yebo hatshi kulungile kuhle khona lapha manje kakhulu futhi kodwa njalo ngoba fonela
""".trim().split(Regex("\\s+")).toSet()

    private val LOANWORDS = "wifi internet documents downloads desktop app apps file files notepad chrome whatsapp".split(" ").toSet()

    /** Every 4+ letter word of the offline command tables, so a native speaker's additions count too. */
    private fun tableWords(fixed: Map<String, List<String>>, slots: List<Pair<String, List<String>>>): Set<String> {
        val phrases = fixed.values.flatten() + slots.flatMap { it.second }
        return phrases.flatMap { p -> Regex("[a-zA-Z']+").findAll(p.lowercase()).map { it.value } }
            .filter { it.length >= 4 && it !in ENGLISH_WORDS && it !in LOANWORDS }.toSet()
    }

    val SHONA_WORDS: Set<String>
    val NDEBELE_WORDS: Set<String>

    init {
        val sn = tableWords(OfflineCommands.SN_FIXED, OfflineCommands.SN_SLOTS)
        val nd = tableWords(OfflineCommands.ND_FIXED, OfflineCommands.ND_SLOTS)
        SHONA_WORDS = SHONA_BASE + (sn - nd)
        NDEBELE_WORDS = NDEBELE_BASE + (nd - sn)
    }

    private val SHONA_STARTS = listOf("ndi", "ndo", "zvi", "tichi", "vachi", "ndichi", "ndaka", "taka", "kuvhura")
    private val NDEBELE_STARTS = listOf("ngi", "ukuv", "ukub", "ngoku", "ukuthi")
    private val WORD = Regex("[a-zA-Z']+")

    /**
     * English, Shona or Ndebele. Any clear Shona / Ndebele word makes it that language (mixed speech
     * needs translating). Otherwise mostly-English words make it English. A short or unknown
     * utterance keeps the language picked in the app.
     */
    fun detect(text: String?, selected: LanguageMode = LanguageMode.EN): LanguageMode {
        val words = WORD.findAll(text ?: "").map { it.value.lowercase() }.toList()
        if (words.isEmpty()) return selected
        val sn = words.count { it in SHONA_WORDS || (it.length > 4 && SHONA_STARTS.any(it::startsWith)) }
        val nd = words.count { it in NDEBELE_WORDS || (it.length > 4 && NDEBELE_STARTS.any(it::startsWith)) }
        if (sn > 0 || nd > 0) {
            if (sn == nd) return if (selected != LanguageMode.EN) selected else LanguageMode.SN
            return if (sn > nd) LanguageMode.SN else LanguageMode.ND
        }
        val english = words.count { it in ENGLISH_WORDS }
        if (english.toDouble() / words.size >= 0.34 || (words.size <= 2 && english > 0)) return LanguageMode.EN
        return selected
    }
}

/** Translate between the user's language and the English brain. Never throws. */
class Interpreter(
    private val translateFn: Translate? = null,
    @Volatile var englishReplies: Boolean = false,
) {
    private val cache = object : LinkedHashMap<Triple<String, String, String>, String>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Triple<String, String, String>, String>?) =
            size > CACHE_SIZE
    }

    fun toBrain(text: String, selected: LanguageMode): Heard {
        val t = text.trim()
        val spoken = Detect.detect(t, selected)
        if (spoken == LanguageMode.EN || t.isEmpty()) return Heard(t, LanguageMode.EN, translated = false)
        val english = translate(t, spoken.code, LanguageMode.EN.code, "request")
            ?: return Heard(t, spoken, translated = false, failed = true)
        return Heard(english, spoken, translated = true)
    }

    /** The brain's English reply in the user's language; null if translation failed. */
    fun toUser(english: String, spoken: LanguageMode): String? {
        val target = replyLanguage(spoken)
        if (target == LanguageMode.EN || english.isBlank()) return english
        return translate(english, LanguageMode.EN.code, target.code, "reply")
    }

    fun replyLanguage(spoken: LanguageMode): LanguageMode = if (englishReplies) LanguageMode.EN else spoken

    private fun translate(text: String, source: String, target: String, kind: String): String? {
        val t = text.trim()
        if (t.isEmpty()) return null
        val key = Triple(kind, target, t)
        synchronized(cache) { cache[key]?.let { return it } }
        val fn = translateFn ?: return null
        val out = try {
            fn.translate(t, source, target, kind).trim()
        } catch (e: Exception) {
            Log.w(TAG, "translation $source->$target failed: ${e.message}")
            return null
        }
        if (out.isEmpty()) return null
        synchronized(cache) { cache[key] = out }
        return out
    }

    companion object {
        const val CACHE_SIZE = 256
        private const val TAG = "inzwi.translate"
    }
}
