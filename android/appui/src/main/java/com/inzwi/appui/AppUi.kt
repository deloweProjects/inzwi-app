package com.inzwi.appui

import android.os.Handler
import android.os.Looper
import com.inzwi.core.ActionPlan
import com.inzwi.core.Display
import com.inzwi.core.HudState
import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Inzwi's window, as the rest of the app sees it (the Android twin of windows/src/appui/bridge.py).
 * The app layer sets the callbacks and pushes [HudState]; the activities draw it. Everything works
 * by voice, so the window is for a sighted helper and for TalkBack users who prefer touch.
 */
object AppUi : Display {
    @Volatile var settings: InzwiSettings? = null

    // ---- callbacks the app layer sets (inversion: appui only knows core)
    @Volatile var onTalk: () -> Unit = {}
    @Volatile var onText: (String) -> Unit = {}
    @Volatile var onConfirm: () -> Unit = {}
    @Volatile var onCancel: () -> Unit = {}
    @Volatile var onLanguage: (LanguageMode) -> Unit = {}
    @Volatile var onSettingsSaved: () -> Unit = {}
    @Volatile var onStarted: () -> Unit = {}
    @Volatile var serviceRunning: () -> Boolean = { false }
    @Volatile var openAccessibilitySettings: () -> Unit = {}

    // ---- first-run setup, the Inzwi account and top-ups (docs/ACCOUNTS.md). The app does the work
    // on its own threads; `done` callbacks may come from any thread.
    /** The words for a setup key, in the user's language, with {placeholders} filled. */
    @Volatile var words: (key: String, vars: Map<String, String>) -> String = { key, _ -> key }
    /** Say a line with Inzwi's voice. */
    @Volatile var speak: (String) -> Unit = {}
    @Volatile var accountsAvailable: () -> Boolean = { false }
    @Volatile var hasAccount: () -> Boolean = { false }
    /** A typed number -> 2637XXXXXXXX, or null when it isn't a Zimbabwe mobile number. */
    @Volatile var normalizePhone: (String) -> String? = { null }
    /** "EcoCash" / "OneMoney" for the saved phone number. */
    @Volatile var walletName: () -> String = { "EcoCash" }
    @Volatile var topUpAmounts: List<Double> = listOf(1.0, 2.0, 5.0, 10.0)
    @Volatile var amountLabel: (Double) -> String = { "$$it" }
    @Volatile var createAccount: (phone: String, done: (Boolean) -> Unit) -> Unit = { _, done -> done(false) }
    @Volatile var saveOwnKey: (key: String, done: (Boolean) -> Unit) -> Unit = { _, done -> done(false) }
    /** Start an EcoCash top-up; [said] gets each line Inzwi speaks while it waits. */
    @Volatile var topUp: (amount: Double, said: (String) -> Unit, done: (Boolean) -> Unit) -> Unit = { _, _, done -> done(false) }
    /** The spoken balance line ("You have $1.40 of AI credit left..."). */
    @Volatile var balanceLine: (done: (String) -> Unit) -> Unit = { it("") }
    @Volatile var onSetupDone: () -> Unit = {}

    internal fun say(key: String, vararg vars: Pair<String, String>) = words(key, vars.toMap())

    @Volatile var state = HudState()
        private set
    @Volatile var lockedPlan: ActionPlan? = null
        private set

    private val main = Handler(Looper.getMainLooper())
    private val views = CopyOnWriteArrayList<() -> Unit>()

    internal fun attach(redraw: () -> Unit) { views += redraw; main.post(redraw) }
    internal fun detach(redraw: () -> Unit) { views -= redraw }

    private fun redraw() = main.post { views.forEach { it() } }

    override fun update(state: HudState) { this.state = state; redraw() }
    override fun showSafetyLock(plan: ActionPlan) { lockedPlan = plan; redraw() }
    override fun hideSafetyLock() { lockedPlan = null; redraw() }
}
