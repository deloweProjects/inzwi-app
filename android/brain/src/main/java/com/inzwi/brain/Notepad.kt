package com.inzwi.brain

import com.inzwi.memory.ReminderStore

/**
 * The session notepad (port of windows/src/brain/notepad.py): every task the user gave this
 * session, with its status, so Inzwi can tick them off and answer "what did you do?" / "what's left?".
 */
class Notepad(private val store: ReminderStore? = null) {
    data class Task(val id: Int, val text: String, var status: String = PENDING, var note: String = "") {
        val open: Boolean get() = status in setOf(PENDING, DOING, WAITING)
        fun line() = "$id. $text: $status" + if (note.isNotBlank()) " ($note)" else ""
    }

    private val tasks = mutableListOf<Task>()
    private var nextId = 1

    init {
        store?.loadOpen()?.forEach { m -> m["task"]?.let { add(it, m["status"] ?: PENDING) } }
    }

    @Synchronized
    fun add(text: String, status: String = PENDING): Task {
        val t = Task(nextId++, text.trim().trimEnd('.'), status)
        tasks += t
        save()
        return t
    }

    @Synchronized private fun set(t: Task?, status: String, note: String = "") {
        t ?: return
        t.status = status
        if (note.isNotBlank()) t.note = note.take(120)
        save()
    }

    fun start(t: Task?) = set(t, DOING)
    fun done(t: Task?, note: String = "") = set(t, DONE, note)
    fun failed(t: Task?, note: String = "") = set(t, FAILED, note)
    fun waiting(t: Task?, note: String = "") = set(t, WAITING, note)
    fun cancel(t: Task?) = set(t, CANCELLED)

    @Synchronized fun clear(): Int { val n = tasks.size; tasks.clear(); save(); return n }
    @Synchronized fun all(): List<Task> = tasks.toList()
    @Synchronized fun open(): List<Task> = tasks.filter { it.open }

    /** For the brain's prompt. */
    @Synchronized fun asContext(exclude: Task? = null): List<String> = tasks.filter { it !== exclude }.takeLast(10).map { it.line() }

    /** "I did 2 things: ... Still to do: ..." */
    @Synchronized
    fun spokenSummary(): String {
        if (tasks.isEmpty()) return "You haven't given me any tasks yet. What would you like to do?"
        val done = tasks.filter { it.status == DONE }.map { it.text }
        val left = tasks.filter { it.open }.map { it.text }
        val failed = tasks.filter { it.status == FAILED }.map { it.text }
        return buildList {
            if (done.isNotEmpty()) add("Done: ${done.joinToString(", ")}.")
            if (failed.isNotEmpty()) add("Didn't work: ${failed.joinToString(", ")}.")
            if (left.isNotEmpty()) add("Still to do: ${left.joinToString(", ")}. Shall I carry on?") else add("Nothing is left. What next?")
        }.joinToString(" ")
    }

    private fun save() {
        store?.saveOpen(tasks.filter { it.open }.map { mapOf("task" to it.text, "status" to it.status) })
    }

    companion object {
        const val PENDING = "pending"
        const val DOING = "doing"
        const val WAITING = "waiting"
        const val DONE = "done"
        const val FAILED = "failed"
        const val CANCELLED = "cancelled"

        private val SUMMARY = Regex("what(?:'s| is) left|what (?:did you do|have you done|tasks? (?:are|is) (?:left|open))|" +
            "what (?:else )?(?:do i|did i) (?:still )?(?:need|have) to do|read (?:me )?(?:my |the )?(?:task|to do) list")
        private val CLEAR = Regex("clear (?:the |my )?(?:task|to do) list|forget (?:the |all )?tasks")

        /** "summary" | "clear" | null */
        fun matchCommand(text: String): String? {
            val t = text.lowercase().trim().trimEnd('?', '.', '!')
            return when {
                SUMMARY.containsMatchIn(t) -> "summary"
                CLEAR.containsMatchIn(t) -> "clear"
                else -> null
            }
        }
    }
}
