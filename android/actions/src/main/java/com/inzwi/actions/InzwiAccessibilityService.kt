package com.inzwi.actions

import android.accessibilityservice.AccessibilityButtonController
import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.os.Build
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Inzwi's hands on Android: the accessibility service. It reads the active window (for `screen`),
 * taps, types, scrolls and presses system keys (for the executor), and gives the user a button to
 * talk (the accessibility button / shortcut). Turned on once in Settings > Accessibility > Inzwi.
 *
 * Other modules never touch it directly: the app layer wires [rootNode] into screen.ScreenReader and
 * listens to [onWindowChanged] / [onTalkButton].
 */
class InzwiAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        if (Build.VERSION.SDK_INT >= 26) {
            accessibilityButtonController.registerAccessibilityButtonCallback(
                object : AccessibilityButtonController.AccessibilityButtonCallback() {
                    override fun onClicked(controller: AccessibilityButtonController) {
                        talkListeners.forEach { runCatching { it() } }
                    }
                })
        }
        connectListeners.forEach { runCatching { it(true) } }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        event ?: return
        if (event.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            val pkg = event.packageName?.toString().orEmpty()
            val title = event.text?.joinToString(" ").orEmpty()
            windowListeners.forEach { runCatching { it(pkg, title) } }
        } else if (event.eventType == AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED ||
            event.eventType == AccessibilityEvent.TYPE_VIEW_FOCUSED) {
            val text = (event.contentDescription ?: event.text?.joinToString(" "))?.toString().orEmpty()
            focusListeners.forEach { runCatching { it(text) } }
        }
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (instance === this) instance = null
        connectListeners.forEach { runCatching { it(false) } }
        super.onDestroy()
    }

    /** Tap a point (for elements that don't answer ACTION_CLICK). */
    fun tap(x: Float, y: Float): Boolean {
        val path = Path().apply { moveTo(x, y) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 60)).build()
        return dispatchGesture(gesture, null, null)
    }

    /** Swipe up / down the middle of the screen (scroll fallback). */
    fun swipe(up: Boolean): Boolean {
        val dm = resources.displayMetrics
        val x = dm.widthPixels / 2f
        val (y1, y2) = if (up) dm.heightPixels * 0.7f to dm.heightPixels * 0.3f else dm.heightPixels * 0.3f to dm.heightPixels * 0.7f
        val path = Path().apply { moveTo(x, y1); lineTo(x, y2) }
        return dispatchGesture(GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 300)).build(), null, null)
    }

    companion object {
        @Volatile var instance: InzwiAccessibilityService? = null
            private set

        val running: Boolean get() = instance != null

        /** The active window's root, or null when the service is off. */
        fun rootNode(): AccessibilityNodeInfo? = instance?.rootInActiveWindow

        private val talkListeners = CopyOnWriteArrayList<() -> Unit>()
        private val windowListeners = CopyOnWriteArrayList<(String, String) -> Unit>()
        private val focusListeners = CopyOnWriteArrayList<(String) -> Unit>()
        private val connectListeners = CopyOnWriteArrayList<(Boolean) -> Unit>()

        /** The accessibility button was pressed: the user wants to talk. */
        fun onTalkButton(listener: () -> Unit) { talkListeners += listener }
        /** A new app or screen came to the front: (package, title). */
        fun onWindowChanged(listener: (String, String) -> Unit) { windowListeners += listener }
        /** Focus moved (the user is swiping with TalkBack or using a keyboard): spoken text of the focus. */
        fun onFocusChanged(listener: (String) -> Unit) { focusListeners += listener }
        /** The service was turned on (true) or off (false). */
        fun onConnected(listener: (Boolean) -> Unit) { connectListeners += listener }
    }
}
