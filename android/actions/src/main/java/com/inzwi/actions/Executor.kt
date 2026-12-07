package com.inzwi.actions

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.view.accessibility.AccessibilityNodeInfo
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.Actor
import com.inzwi.core.ExecutionResult
import com.inzwi.core.Log
import com.inzwi.core.UIElement
import com.inzwi.safety.Lock
import com.inzwi.safety.Privacy
import com.inzwi.safety.Risk
import com.inzwi.screen.ScreenReader

/**
 * The hands: runs an [ActionPlan] on the phone. Every plan goes past the Safety Lock first
 * (rules in `safety`): a risky plan is held as [pending] until the user says Confirm.
 *
 * Jobs for one app (send an email, call, text) are registered by the app layer in [handlers], so
 * they still pass the Safety Lock here without this module knowing about `skills`.
 */
class Executor(
    private val reader: ScreenReader,
    private val apps: Apps,
    private val service: () -> InzwiAccessibilityService? = { InzwiAccessibilityService.instance },
) : Actor {
    val handlers = mutableMapOf<String, (ActionPlan) -> ExecutionResult>()

    @Volatile override var pending: ActionPlan? = null
        private set

    override fun execute(plan: ActionPlan): ExecutionResult {
        val element = plan.elementId?.let(reader::elementFor)
        if (Risk.needsConfirmation(plan, element)) {
            pending = plan
            return ExecutionResult(false, blockedBySafetyLock = true, message = Lock.holdMessage(Lock.describe(plan, element)))
        }
        return run(plan, element)
    }

    override fun confirmPending(): ExecutionResult {
        val plan = pending ?: return ExecutionResult(false, message = "There's nothing waiting for confirmation.")
        pending = null
        return run(plan, plan.elementId?.let(reader::elementFor))
    }

    override fun cancelPending() { pending = null }

    // ------------------------------------------------------------------ running
    private fun run(plan: ActionPlan, element: UIElement?): ExecutionResult = try {
        handlers[plan.action]?.invoke(plan) ?: when (plan.action) {
            Actions.CLICK -> click(plan.elementId)
            Actions.TYPE -> type(plan.elementId, element, plan.textInput.orEmpty(), plan.pressEnter)
            Actions.SCROLL_DOWN, Actions.SCROLL_UP -> scroll(plan.elementId, plan.action == Actions.SCROLL_DOWN)
            Actions.PRESS_KEY -> systemKey(plan.textInput.orEmpty())
            Actions.HOTKEY -> editKey(plan.textInput.orEmpty())
            Actions.OPEN_APP, Actions.SWITCH_WINDOW -> {
                val label = apps.launch(plan.textInput.orEmpty())
                if (label != null) ok("opened $label") else fail("no app called ${plan.textInput}")
            }
            Actions.OPEN_URL -> if (apps.openUrl(plan.textInput.orEmpty())) ok("opened ${plan.textInput}") else fail("couldn't open the page")
            Actions.WAIT -> { Thread.sleep(1200); ok("waited") }
            Actions.SPEAK_ONLY, Actions.SUMMARIZE, Actions.LOOK, Actions.WEB_SEARCH -> ok("")
            else -> fail("I can't do '${plan.action}' on this phone yet")
        }
    } catch (e: Exception) {
        Log.e(TAG, "action ${plan.action} failed", e)
        fail("that didn't work")
    }

    private fun ok(msg: String) = ExecutionResult(true, message = msg)
    private fun fail(msg: String) = ExecutionResult(false, message = msg)

    private fun node(id: String?): AccessibilityNodeInfo? = id?.let(reader::nodeFor)

    fun click(id: String?): ExecutionResult {
        val node = node(id) ?: return fail("that element is gone from the screen")
        var n: AccessibilityNodeInfo? = node
        while (n != null) {
            if (n.isClickable && n.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return ok("tapped")
            n = n.parent
        }
        val r = Rect().also { node.getBoundsInScreen(it) }
        val svc = service() ?: return fail("the accessibility service is off")
        return if (svc.tap(r.exactCenterX(), r.exactCenterY())) ok("tapped") else fail("the tap didn't go through")
    }

    fun type(id: String?, element: UIElement?, text: String, pressEnter: Boolean): ExecutionResult {
        Privacy.typingRefusal(element)?.let { return fail(it) }
        val node = node(id) ?: reader.focusedNode()?.takeIf { it.isEditable } ?: return fail("I don't see a text box")
        if (node.isPassword) return fail(Privacy.REFUSE_TYPING)
        node.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return fail("I couldn't type there")
        if (pressEnter && Build.VERSION.SDK_INT >= 30) {
            node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        }
        return ok("typed")
    }

    fun scroll(id: String?, down: Boolean): ExecutionResult {
        val action = if (down) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
        val target = node(id)?.let(::scrollableAncestor) ?: firstScrollable()
        if (target != null && target.performAction(action)) return ok("scrolled")
        val svc = service() ?: return fail("the accessibility service is off")
        return if (svc.swipe(up = down)) ok("scrolled") else fail("nothing to scroll")
    }

    private fun scrollableAncestor(n: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        var cur: AccessibilityNodeInfo? = n
        while (cur != null) { if (cur.isScrollable) return cur; cur = cur.parent }
        return null
    }

    private fun firstScrollable(): AccessibilityNodeInfo? {
        val root = InzwiAccessibilityService.rootNode() ?: return null
        val queue = ArrayDeque(listOf(root))
        while (queue.isNotEmpty()) {
            val n = queue.removeFirst()
            if (n.isScrollable && n.isVisibleToUser) return n
            for (i in 0 until n.childCount) n.getChild(i)?.let(queue::addLast)
        }
        return null
    }

    /** back, home, recents, notifications, quick settings, power menu, lock, screenshot. */
    fun systemKey(name: String): ExecutionResult {
        val key = SYSTEM_KEYS[name.lowercase().trim()] ?: return fail("unknown key $name")
        if (key < 0) return fail("this phone is too old for $name")
        val svc = service() ?: return fail("the accessibility service is off")
        return if (svc.performGlobalAction(key)) ok(name) else fail("couldn't press $name")
    }

    /** copy, paste, cut, select_all on the focused text. */
    fun editKey(name: String): ExecutionResult {
        val n = name.lowercase().trim()
        SYSTEM_KEYS[n]?.let { return systemKey(n) }
        val node = reader.focusedNode() ?: return fail("nothing is focused")
        val ok = when (n) {
            "copy" -> node.performAction(AccessibilityNodeInfo.ACTION_COPY)
            "paste" -> node.performAction(AccessibilityNodeInfo.ACTION_PASTE)
            "cut" -> node.performAction(AccessibilityNodeInfo.ACTION_CUT)
            "select_all" -> {
                val len = node.text?.length ?: 0
                node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, Bundle().apply {
                    putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, 0)
                    putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, len)
                })
            }
            else -> return fail("unknown shortcut $name")
        }
        return if (ok) ok(n) else fail("couldn't $n here")
    }

    companion object {
        private const val TAG = "inzwi.executor"

        val SYSTEM_KEYS: Map<String, Int> = mapOf(
            "back" to AccessibilityService.GLOBAL_ACTION_BACK,
            "home" to AccessibilityService.GLOBAL_ACTION_HOME,
            "recents" to AccessibilityService.GLOBAL_ACTION_RECENTS,
            "recent apps" to AccessibilityService.GLOBAL_ACTION_RECENTS,
            "notifications" to AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS,
            "quick settings" to AccessibilityService.GLOBAL_ACTION_QUICK_SETTINGS,
            "power" to AccessibilityService.GLOBAL_ACTION_POWER_DIALOG,
            "lock" to if (Build.VERSION.SDK_INT >= 28) AccessibilityService.GLOBAL_ACTION_LOCK_SCREEN else -1,
            "screenshot" to if (Build.VERSION.SDK_INT >= 28) AccessibilityService.GLOBAL_ACTION_TAKE_SCREENSHOT else -1,
        )

        /** Names the agent may use for hotkey / press_key. */
        val HOTKEYS = SYSTEM_KEYS.keys + setOf("copy", "paste", "cut", "select_all")
    }
}
