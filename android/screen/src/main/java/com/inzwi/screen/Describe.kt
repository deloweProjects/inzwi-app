package com.inzwi.screen

import com.inzwi.core.ScreenSnapshot
import com.inzwi.core.UIElement

/** Spoken descriptions of a snapshot, for the offline brain and the access layer. */
object Describe {
    /** "Send, button" */
    fun element(e: UIElement): String = "${e.name}, ${e.controlType.lowercase()}"

    /** The screen as a few spoken sentences: the app, then its text. */
    fun screen(snap: ScreenSnapshot, maxChars: Int = 700): String {
        val text = snap.pageText.lines().map { it.trim() }.filter { it.isNotEmpty() }.distinct().joinToString(". ")
        val head = if (snap.windowTitle.isNotBlank()) "${snap.windowTitle}. " else ""
        return (head + text).take(maxChars).trim()
    }

    /** Best element for a spoken name ("the send button" -> Send). Exact, then starts-with, then contains. */
    fun find(snap: ScreenSnapshot, spoken: String): UIElement? {
        val want = spoken.lowercase().removePrefix("the ").trim()
            .removeSuffix(" button").removeSuffix(" link").removeSuffix(" tab").trim()
        if (want.isEmpty()) return null
        val els = snap.elements.filter { it.name.isNotBlank() }
        return els.firstOrNull { it.name.equals(want, true) }
            ?: els.firstOrNull { it.name.lowercase().startsWith(want) && it.clickable }
            ?: els.firstOrNull { it.name.lowercase().contains(want) && it.clickable }
            ?: els.firstOrNull { it.name.lowercase().contains(want) }
    }

    fun buttons(snap: ScreenSnapshot): List<UIElement> = snap.elements.filter { it.clickable && it.name.isNotBlank() }
}
