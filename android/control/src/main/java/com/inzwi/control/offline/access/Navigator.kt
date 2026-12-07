package com.inzwi.control.offline.access

import com.inzwi.actions.Executor
import com.inzwi.core.ScreenSnapshot
import com.inzwi.core.UIElement
import com.inzwi.screen.Describe
import com.inzwi.screen.ScreenReader

/**
 * The offline access layer: "show numbers" then "tap 4", headings, "where am I", system shortcuts.
 * Android twin of windows/src/control/offline/access/navigator.py. Returns English text and a phrase
 * id; the brain puts it in the user's language.
 */
class Navigator(private val reader: ScreenReader, private val executor: Executor) {
    data class Result(val phrase: String?, val args: Map<String, Any?> = emptyMap(), val text: String? = null, val ok: Boolean = true)

    @Volatile var numbersShowing = false
        private set
    private var numbered: List<UIElement> = emptyList()
    private var page = 0
    private var headingCursor = -1

    fun run(cmd: AccessCommand): Result {
        if (!reader.available && cmd.kind != "shortcut") return Result("no_window", ok = false)
        return when (cmd.kind) {
            "show_numbers" -> showNumbers(reader.capture(), 0)
            "more_numbers" -> if (numbered.isEmpty()) Result("no_numbers", ok = false) else showNumbers(null, page + 1)
            "hide_numbers" -> { numbersShowing = false; numbered = emptyList(); Result("okay") }
            "pick" -> pick((cmd.args["n"] as? Int) ?: 0)
            "activate" -> {
                val f = reader.focused() ?: return Result("focus_unknown", ok = false)
                val snap = reader.capture()
                val el = snap.elements.firstOrNull { it.name == f.name && it.clickable } ?: return Result("not_found", mapOf("name" to f.name), ok = false)
                val r = executor.click(el.id)
                if (r.executed) Result("tapped", mapOf("name" to el.name)) else Result(null, text = r.message, ok = false)
            }
            "headings" -> {
                val hs = reader.capture().elements.filter { it.controlType == "Heading" }
                if (hs.isEmpty()) Result("none_of", mapOf("what" to "headings"), ok = false)
                else Result(null, text = "Headings: " + hs.joinToString(". ") { it.name } + ".")
            }
            "heading" -> heading(cmd.args["dir"] as? String ?: "next")
            "where" -> where()
            "shortcut" -> {
                val name = cmd.args["name"] as? String ?: return Result("not_understood", ok = false)
                val r = executor.editKey(name)
                if (r.executed) Result("pressed", mapOf("key" to name.replace('_', ' ')))
                else Result("cant_press", mapOf("key" to name.replace('_', ' ')), ok = false)
            }
            else -> Result("not_understood", ok = false)
        }
    }

    private fun showNumbers(snap: ScreenSnapshot?, newPage: Int): Result {
        if (snap != null) numbered = Describe.buttons(snap) + snap.elements.filter { it.editable && !it.clickable }
        if (numbered.isEmpty()) return Result("none_of", mapOf("what" to "buttons"), ok = false)
        val from = newPage * PAGE
        if (from >= numbered.size) return Result("end_of_list")
        page = newPage
        numbersShowing = true
        val items = numbered.subList(from, minOf(from + PAGE, numbered.size))
            .mapIndexed { i, e -> "${from + i + 1}, ${e.name}" }.joinToString(". ")
        return Result("numbers", mapOf("items" to items))
    }

    private fun pick(n: Int): Result {
        val el = numbered.getOrNull(n - 1) ?: return Result("no_numbers", ok = false)
        // The screen may have moved since the numbers were read: find the same element again.
        val fresh = reader.capture().elements.firstOrNull { it.name == el.name && it.controlType == el.controlType }
            ?: return Result("not_found", mapOf("name" to el.name), ok = false)
        numbersShowing = false
        val r = executor.click(fresh.id)
        return if (r.executed) Result("tapped", mapOf("name" to el.name)) else Result(null, text = r.message, ok = false)
    }

    private fun heading(dir: String): Result {
        val hs = reader.capture().elements.filter { it.controlType == "Heading" }
        if (hs.isEmpty()) return Result("none_of", mapOf("what" to "headings"), ok = false)
        headingCursor = when (dir) {
            "first" -> 0
            "last" -> hs.size - 1
            "previous" -> if (headingCursor <= 0) return Result("start_of_list") else headingCursor - 1
            else -> if (headingCursor >= hs.size - 1) return Result("end_of_list") else headingCursor + 1
        }
        return Result(null, text = hs[headingCursor].name)
    }

    private fun where(): Result {
        val snap = reader.capture()
        val buttons = Describe.buttons(snap).take(4).joinToString(", ") { it.name }
        val title = snap.windowTitle.ifBlank { "an app" }
        val text = "You're in $title." + if (buttons.isNotBlank()) " I can see $buttons. Say 'show numbers' to tap one." else ""
        return Result(null, text = text)
    }

    companion object { const val PAGE = 8 }
}
