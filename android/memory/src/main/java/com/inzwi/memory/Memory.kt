package com.inzwi.memory

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/*
 * What Inzwi remembers: the conversation, the user profile, saved reminders.
 * Port of windows/src/memory. Files live in the app's private storage (the app layer passes the folder).
 */

data class Turn(val user: String, val reply: String, val actions: List<String> = emptyList(), val app: String = "") {
    fun asLine(): String = "User: $user | Inzwi: $reply" + if (actions.isNotEmpty()) " | did: ${actions.joinToString("; ")}" else ""
}

/** The conversation of this session. Old turns fold into a short summary so context stays small. */
class ConversationMemory(
    private val maxTurns: Int = MAX_TURNS,
    private val summarizer: ((previous: String, old: List<Turn>) -> String)? = null,
) {
    private val turns = ArrayDeque<Turn>()
    var summary: String = ""
        private set

    @Synchronized
    fun add(user: String, reply: String, actions: List<String> = emptyList(), app: String = "") {
        turns.addLast(Turn(user.trim(), reply.trim(), actions, app))
        if (turns.size > maxTurns) {
            val old = mutableListOf<Turn>()
            while (turns.size > maxTurns / 2) old += turns.removeFirst()
            summary = summarizer?.let { runCatching { it(summary, old) }.getOrNull() }
                ?: (summary + " " + old.joinToString(" ") { "User asked: ${it.user.take(60)}." }).trim().takeLast(800)
        }
    }

    @Synchronized fun clear() { turns.clear(); summary = "" }
    @Synchronized fun lastReply(): String = turns.lastOrNull()?.reply.orEmpty()
    @Synchronized fun lastUser(): String = turns.lastOrNull()?.user.orEmpty()
    @Synchronized fun lines(): List<String> = turns.map { it.asLine() }
    val size: Int @Synchronized get() = turns.size

    /** For the brain's prompt. */
    @Synchronized
    fun context(): String = buildString {
        if (summary.isNotBlank()) append("Earlier: ").append(summary).append('\n')
        turns.forEach { append(it.asLine()).append('\n') }
    }.trim()

    companion object { const val MAX_TURNS = 16 }
}

/** Facts the user asked Inzwi to keep ("my sister is Rudo"). Never secrets. */
class UserProfile(private val file: File?) {
    private val facts = mutableListOf<String>()

    init { load() }

    private fun load() {
        val f = file ?: return
        if (!f.exists()) return
        runCatching {
            val arr = JSONObject(f.readText()).optJSONArray("facts") ?: JSONArray()
            for (i in 0 until arr.length()) arr.optString(i).takeIf { it.isNotBlank() }?.let(facts::add)
        }
    }

    private fun save() {
        val f = file ?: return
        runCatching {
            f.parentFile?.mkdirs()
            f.writeText(JSONObject().put("facts", JSONArray(facts)).toString(2))
        }
    }

    private fun norm(t: String) = t.lowercase().replace(Regex("[^a-z0-9 ]"), " ").replace(Regex("\\s+"), " ").trim()

    @Synchronized
    fun remember(fact: String): Boolean {
        val f = fact.trim().trimEnd('.')
        if (f.isEmpty() || SECRET.containsMatchIn(f)) return false
        if (facts.any { norm(it) == norm(f) }) return false
        facts += f
        save()
        return true
    }

    /** Delete facts about [query] ("everything" = all). Returns what was removed. */
    @Synchronized
    fun forget(query: String): List<String> {
        val q = norm(query)
        val gone = if (q in setOf("everything", "all", "all of it")) facts.toList()
        else facts.filter { fact -> q.split(" ").filter { it.length > 2 }.any { norm(fact).contains(it) } }
        facts.removeAll(gone.toSet())
        if (gone.isNotEmpty()) save()
        return gone
    }

    @Synchronized fun asList(): List<String> = facts.toList()

    companion object {
        private val SECRET = Regex("\\b(password|passcode|pin|cvv|otp|secret)\\b", RegexOption.IGNORE_CASE)
    }
}

/** Reminders and open tasks that survive a restart. */
class ReminderStore(private val file: File?) {
    @Synchronized
    fun loadOpen(): List<Map<String, String>> {
        val f = file ?: return emptyList()
        if (!f.exists()) return emptyList()
        return runCatching {
            val arr = JSONArray(f.readText())
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                o.keys().asSequence().associateWith { o.optString(it) }
            }
        }.getOrDefault(emptyList())
    }

    @Synchronized
    fun saveOpen(items: List<Map<String, String>>) {
        val f = file ?: return
        runCatching {
            f.parentFile?.mkdirs()
            f.writeText(JSONArray(items.map { JSONObject(it) }).toString(2))
        }
    }
}
