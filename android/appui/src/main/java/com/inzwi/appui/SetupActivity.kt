package com.inzwi.appui

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.text.InputType
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.inzwi.core.LanguageMode

/**
 * First-run setup, one step per screen (logic in [SetupFlow]). Every step is spoken by Inzwi's
 * own voice when it appears, and every control is a big labelled button TalkBack can read.
 *
 * Settings and the "top up" voice command reuse it: start it with [EXTRA_START] = TOP_UP and it
 * closes when the top-up is finished instead of going on to the last step.
 */
class SetupActivity : Activity() {
    private lateinit var root: LinearLayout
    private var step = SetupStep.LANGUAGE
    private val history = ArrayDeque<SetupStep>()
    private var single = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (AppUi.settings == null) { finish(); return }
        root = Ui.column(this)
        setContentView(Ui.edgeSafe(ScrollView(this).apply { setBackgroundColor(Ui.BLACK); addView(root) }))
        val start = intent.getStringExtra(EXTRA_START)?.let { runCatching { SetupStep.valueOf(it) }.getOrNull() }
        single = start != null
        show(when (start) {
            null -> SetupStep.LANGUAGE
            SetupStep.TOP_UP -> SetupFlow.topUpStart(facts())
            else -> start
        })
    }

    override fun onStart() { super.onStart(); showing = true }
    override fun onStop() { showing = false; super.onStop() }

    override fun onResume() {
        super.onResume()
        // Back from Accessibility settings with the service on: thank them and move on by itself.
        if (step == SetupStep.SERVICE && AppUi.serviceRunning()) {
            AppUi.speak(AppUi.say("setup_service_done"))
            next()
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (history.isEmpty()) {
            // Back on the first screen of first-run setup leaves Inzwi; setup is there again next time.
            if (!single && AppUi.settings?.setupDone == false) moveTaskToBack(true) else finish()
            return
        }
        show(history.removeLast(), remember = false)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        if (requestCode == PERMISSIONS_REQUEST && step == SetupStep.PERMISSIONS) next()
    }

    // ------------------------------------------------------------------ steps
    private fun facts() = SetupFacts(
        permissionsGranted = missingPermissions(this).isEmpty(),
        serviceOn = AppUi.serviceRunning(),
        hasKey = AppUi.settings?.apiKey?.isNotBlank() == true,
        accountsAvailable = AppUi.accountsAvailable(),
        hasAccount = AppUi.hasAccount(),
    )

    private fun next(choice: String? = null) {
        val to = SetupFlow.after(step, facts(), choice)
        if (single && (to == SetupStep.DONE)) { finish(); return }
        show(to)
    }

    private fun show(target: SetupStep, remember: Boolean = true) {
        if (remember && target != step) history.addLast(step)
        step = target
        root.removeAllViews()
        when (target) {
            SetupStep.LANGUAGE -> language()
            SetupStep.PERMISSIONS -> permissions()
            SetupStep.SERVICE -> service()
            SetupStep.CREDIT -> credit()
            SetupStep.ACCOUNT -> account()
            SetupStep.OWN_KEY -> ownKey()
            SetupStep.TOP_UP -> topUp()
            SetupStep.DONE -> done()
        }
    }

    /** Title, the spoken prompt (also on screen), and focus on the prompt for TalkBack. */
    private fun page(title: String, prompt: String): TextView {
        root.addView(Ui.text(this, 26f, bold = true).apply { text = title; isFocusable = true }, Ui.matchWrap())
        val body = Ui.text(this, 20f).apply { text = prompt }
        root.addView(body, Ui.matchWrap())
        AppUi.speak(prompt)
        return body
    }

    private fun button(label: String, inverted: Boolean = false, action: () -> Unit): Button =
        Ui.button(this, label, inverted, action).also { root.addView(it, Ui.matchWrap()) }

    private fun language() {
        page("Inzwi", AppUi.say("setup_welcome"))
        for (lang in LanguageMode.entries) {
            button(lang.spokenName, inverted = lang == LanguageMode.EN) {
                AppUi.settings?.language = lang
                AppUi.onLanguage(lang)
                next()
            }
        }
    }

    private fun permissions() {
        page("Permissions", AppUi.say("setup_permissions"))
        button("Allow", inverted = true) {
            val missing = missingPermissions(this)
            if (missing.isEmpty()) next() else requestPermissions(missing.toTypedArray(), PERMISSIONS_REQUEST)
        }
        button("Skip for now") { next() }
    }

    private fun service() {
        page("Screen access", AppUi.say("setup_service"))
        button("Open settings", inverted = true) { AppUi.openAccessibilitySettings() }
        button("Skip for now") { next() }
    }

    private fun credit() {
        page("AI credit", AppUi.say("setup_credit"))
        button("Inzwi account, top up with EcoCash", inverted = true) {
            if (AppUi.accountsAvailable()) next(SetupFlow.ACCOUNT) else AppUi.speak(AppUi.say("accounts_unavailable"))
        }
        button("I have my own AI key") { next(SetupFlow.OWN) }
        button("Later") { next(SetupFlow.LATER) }
    }

    private fun account() {
        val body = page("Your phone number", AppUi.say("setup_account"))
        val phone = field(AppUi.settings?.phone.orEmpty().let { if (it.startsWith("263")) "0" + it.drop(3) else it },
            InputType.TYPE_CLASS_PHONE, "Phone number")
        lateinit var go: Button
        go = button("Make my account", inverted = true) {
            val msisdn = AppUi.normalizePhone(phone.text.toString())
            if (msisdn == null) { tell(body, AppUi.say("phone_bad")); return@button }
            busy(go, true)
            AppUi.createAccount(msisdn) { ok ->
                runOnUiThread {
                    busy(go, false)
                    if (ok) { AppUi.speak(AppUi.say("setup_account_made")); next() } else tell(body, AppUi.say("setup_account_failed"))
                }
            }
        }
        button("Back") { onBackPressedCompat() }
    }

    private fun ownKey() {
        val body = page("Your key", AppUi.say("setup_own_key"))
        val key = field(AppUi.settings?.apiKey.orEmpty(), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD, "CAIMEx key")
        lateinit var go: Button
        go = button("Check and save", inverted = true) {
            val k = key.text.toString().trim()
            if (k.isEmpty()) { tell(body, AppUi.say("key_bad")); return@button }
            busy(go, true)
            AppUi.saveOwnKey(k) { ok ->
                runOnUiThread {
                    busy(go, false)
                    if (ok) { AppUi.speak(AppUi.say("key_ok")); next() } else tell(body, AppUi.say("key_bad"))
                }
            }
        }
        button("Back") { onBackPressedCompat() }
    }

    private fun topUp() {
        val body = page("Top up", AppUi.say("setup_topup", "wallet" to AppUi.walletName()))
        val buttons = mutableListOf<Button>()
        for (amount in AppUi.topUpAmounts) {
            buttons += button(AppUi.amountLabel(amount), inverted = amount == AppUi.topUpAmounts.first()) {
                buttons.forEach { busy(it, true) }
                AppUi.topUp(amount, { line -> runOnUiThread { body.text = line } }) { ok ->
                    runOnUiThread {
                        buttons.forEach { busy(it, false) }
                        if (ok) next()
                    }
                }
            }
        }
        buttons += button("Not now") { next() }
    }

    private fun done() {
        page("Ready", AppUi.say("setup_done"))
        button("Start using Inzwi", inverted = true) {
            AppUi.settings?.setupDone = true
            AppUi.onSetupDone()
            finish()
        }
    }

    // ------------------------------------------------------------------ helpers
    private fun field(value: String, type: Int, desc: String) = EditText(this).apply {
        setText(value)
        setTextColor(Ui.WHITE)
        setHintTextColor(0xFFBBBBBB.toInt())
        hint = desc
        textSize = 24f
        contentDescription = desc
        inputType = type
    }.also { root.addView(it, Ui.matchWrap()) }

    private fun tell(body: TextView, line: String) { body.text = line; AppUi.speak(line) }

    private fun busy(b: Button, on: Boolean) { b.isEnabled = !on; b.alpha = if (on) 0.5f else 1f }

    private fun onBackPressedCompat() { @Suppress("DEPRECATION") onBackPressed() }

    companion object {
        const val EXTRA_START = "com.inzwi.appui.SETUP_START"
        @Volatile internal var showing = false
        private const val PERMISSIONS_REQUEST = 7

        fun missingPermissions(ctx: Context) = Ui.PERMISSIONS.filter { ctx.checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }

        /** Open setup at [start] (null = from the beginning). Safe to call from the app layer. */
        fun open(ctx: Context, start: SetupStep? = null) {
            ctx.startActivity(Intent(ctx, SetupActivity::class.java).apply {
                if (start != null) putExtra(EXTRA_START, start.name)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            })
        }
    }
}

