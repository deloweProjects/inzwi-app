package com.inzwi.screen

import android.graphics.Rect
import android.os.Build
import android.view.accessibility.AccessibilityNodeInfo
import com.inzwi.core.Limits
import com.inzwi.core.Reader
import com.inzwi.core.ScreenSnapshot
import com.inzwi.core.UIElement
import com.inzwi.safety.Privacy

/**
 * Reads what is on screen through Android's accessibility tree (AccessibilityNodeInfo).
 * The Android twin of windows/src/screen/screen_reader.py (Windows UI Automation). Never clicks.
 *
 * [root] gives the active window's root node; the app layer passes the accessibility service's
 * `rootInActiveWindow` (the service lives in `actions`, which this module may not import).
 * [appLabel] turns a package name into the app's name ("com.whatsapp" -> "WhatsApp").
 */
class ScreenReader(
    private val root: () -> AccessibilityNodeInfo?,
    private val appLabel: (String) -> String = { it },
    private val ownPackage: String = "com.inzwi.app",
) : Reader {
    @Volatile private var nodes: Map<String, AccessibilityNodeInfo> = emptyMap()
    @Volatile var last: ScreenSnapshot? = null
        private set

    /** True when the accessibility service is on and a window is readable. */
    val available: Boolean get() = root() != null

    override fun capture(): ScreenSnapshot {
        val r = root() ?: return ScreenSnapshot("", emptyList(), "").also { nodes = emptyMap(); last = it }
        val pkg = r.packageName?.toString().orEmpty()
        val elements = mutableListOf<UIElement>()
        val map = LinkedHashMap<String, AccessibilityNodeInfo>()
        val text = StringBuilder()
        walk(r, 0, elements, map, text)
        val title = windowTitle(r, pkg)
        val snap = ScreenSnapshot(title, elements, text.toString().trim().take(Limits.MAX_PAGE_TEXT_CHARS), pkg)
        nodes = map
        last = snap
        return snap
    }

    /** The live node behind an element id from the last capture (actions use it to tap / type). */
    fun nodeFor(id: String): AccessibilityNodeInfo? = nodes[id]

    fun elementFor(id: String): UIElement? = last?.elements?.firstOrNull { it.id == id }

    override fun focused(): UIElement? {
        val r = root() ?: return null
        val node = r.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY) ?: r.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return null
        return toElement(node, "focus")
    }

    fun focusedNode(): AccessibilityNodeInfo? {
        val r = root() ?: return null
        return r.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: r.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY)
    }

    /** Headings on screen, in order (for "next heading"). */
    fun headings(): List<UIElement> {
        val snap = last ?: capture()
        return snap.elements.filter { it.controlType == "Heading" }
    }

    // ------------------------------------------------------------------ the walk
    private fun walk(node: AccessibilityNodeInfo, depth: Int, out: MutableList<UIElement>,
                     map: MutableMap<String, AccessibilityNodeInfo>, text: StringBuilder) {
        if (depth > Limits.MAX_TREE_DEPTH || !node.isVisibleToUser) return
        val interesting = node.isClickable || node.isEditable || node.isScrollable || node.isCheckable ||
            isHeading(node) || node.isLongClickable
        val label = label(node)
        if (label.isNotBlank() && !node.isPassword) {
            if (text.length < Limits.MAX_PAGE_TEXT_CHARS && !node.isEditable) text.append(label).append('\n')
        }
        if ((interesting || (label.isNotBlank() && node.childCount == 0)) && out.size < Limits.MAX_ELEMENTS) {
            val id = out.size.toString()
            val el = toElement(node, id)
            if (el.name.isNotBlank() || node.isEditable || node.isScrollable) {
                out += el
                map[id] = node
            }
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            walk(child, depth + 1, out, map, text)
        }
    }

    private fun toElement(node: AccessibilityNodeInfo, id: String): UIElement {
        val viewId = node.viewIdResourceName.orEmpty()
        val raw = label(node)
        val sensitive = Privacy.isSensitiveField(raw, viewId, node.isPassword)
        val name = if (sensitive) Privacy.redactedName(raw, viewId) else raw.ifBlank { childLabel(node) }
        val rect = Rect().also { node.getBoundsInScreen(it) }
        return UIElement(
            id = id,
            name = name.take(120),
            controlType = controlType(node),
            bounds = intArrayOf(rect.left, rect.top, rect.right, rect.bottom),
            isSensitive = sensitive,
            clickable = node.isClickable,
            editable = node.isEditable,
            scrollable = node.isScrollable,
        )
    }

    private fun label(node: AccessibilityNodeInfo): String {
        val parts = listOfNotNull(node.contentDescription, node.text,
            if (Build.VERSION.SDK_INT >= 26) node.hintText?.takeIf { node.text.isNullOrBlank() } else null)
        return parts.joinToString(" ") { it.toString() }.replace(Regex("\\s+"), " ").trim()
    }

    /** A button with no label of its own often has a text child ("Send" inside a layout). */
    private fun childLabel(node: AccessibilityNodeInfo): String {
        for (i in 0 until minOf(node.childCount, 5)) {
            val c = node.getChild(i) ?: continue
            val l = label(c)
            if (l.isNotBlank()) return l
        }
        return ""
    }

    private fun isHeading(node: AccessibilityNodeInfo) = Build.VERSION.SDK_INT >= 28 && node.isHeading

    private fun controlType(node: AccessibilityNodeInfo): String {
        if (isHeading(node)) return "Heading"
        if (node.isPassword) return "PasswordField"
        val cls = node.className?.toString()?.substringAfterLast('.').orEmpty()
        return when {
            node.isEditable -> "TextField"
            node.isCheckable -> if (node.isChecked) "Checkbox (checked)" else "Checkbox"
            cls.contains("Button", true) -> "Button"
            cls.contains("Image", true) && node.isClickable -> "Button"
            cls.contains("Switch", true) -> "Switch"
            node.isScrollable -> "List"
            node.isClickable -> "Button"
            cls.isNotBlank() -> cls.replace("View", "").ifBlank { "Text" }
            else -> "Text"
        }
    }

    private fun windowTitle(root: AccessibilityNodeInfo, pkg: String): String {
        val app = if (pkg == ownPackage) "Inzwi" else appLabel(pkg)
        val pane = if (Build.VERSION.SDK_INT >= 28) root.paneTitle?.toString() else null
        return listOfNotNull(app.takeIf { it.isNotBlank() }, pane?.takeIf { it.isNotBlank() && it != app }).joinToString(", ")
    }
}
