package com.inzwi.appui

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.text.InputType
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import com.inzwi.core.Status

/**
 * The main screen: one huge Talk button (the whole top half), what Inzwi heard and said, the
 * Safety Lock's Confirm / Cancel, a box to type, and Settings. Every control has a spoken label,
 * and changes are announced to TalkBack through live regions.
 */
class MainActivity : Activity() {
    private lateinit var status: android.widget.TextView
    private lateinit var heard: android.widget.TextView
    private lateinit var said: android.widget.TextView
    private lateinit var talk: android.widget.Button
    private lateinit var lockPanel: LinearLayout
    private lateinit var lockText: android.widget.TextView
    private lateinit var serviceBanner: android.widget.Button
    private val redraw: () -> Unit = { draw() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = Ui.column(this)
        status = Ui.text(this, 20f, bold = true, live = true)
        talk = Ui.button(this, "Talk to Inzwi", inverted = true) { AppUi.onTalk() }.apply {
            textSize = 34f
            contentDescription = "Talk to Inzwi. Double tap, then speak."
        }
        serviceBanner = Ui.button(this, "Turn on Inzwi in Accessibility settings so I can read and use the screen") {
            AppUi.openAccessibilitySettings()
        }
        heard = Ui.text(this, 18f).apply { contentDescription = null }
        said = Ui.text(this, 22f, live = true)

        lockText = Ui.text(this, 22f, bold = true, live = true)
        lockPanel = Ui.column(this).apply {
            addView(lockText)
            val row = Ui.row(this@MainActivity)
            row.addView(Ui.button(this@MainActivity, "Confirm", inverted = true) { AppUi.onConfirm() },
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 12 })
            row.addView(Ui.button(this@MainActivity, "Cancel") { AppUi.onCancel() },
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
            addView(row)
            visibility = View.GONE
        }

        val input = EditText(this).apply {
            hint = "Or type to Inzwi"
            setTextColor(Ui.WHITE)
            setHintTextColor(0xFFBBBBBB.toInt())
            textSize = 20f
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            imeOptions = EditorInfo.IME_ACTION_SEND
        }
        fun send() {
            val t = input.text.toString().trim()
            if (t.isNotEmpty()) { AppUi.onText(t); input.setText("") }
        }
        input.setOnEditorActionListener { _, id, ev ->
            if (id == EditorInfo.IME_ACTION_SEND || ev?.keyCode == KeyEvent.KEYCODE_ENTER) { send(); true } else false
        }

        root.addView(status, Ui.matchWrap())
        root.addView(talk, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, Ui.dp(this, 260)))
        root.addView(serviceBanner, Ui.matchWrap())
        root.addView(lockPanel, Ui.matchWrap())
        root.addView(said, Ui.matchWrap())
        root.addView(heard, Ui.matchWrap())
        root.addView(input, Ui.matchWrap())
        root.addView(Ui.button(this, "Send typed text") { send() }, Ui.matchWrap())
        root.addView(Ui.button(this, "Settings") { startActivity(Intent(this, SettingsActivity::class.java)) }, Ui.matchWrap())
        setContentView(Ui.edgeSafe(ScrollView(this).apply { setBackgroundColor(Ui.BLACK); addView(root) }))
        if (AppUi.settings?.setupDone != false) askPermissions()  // setup asks for them itself
        AppUi.onStarted()
    }

    override fun onResume() {
        super.onResume()
        AppUi.attach(redraw)
        // Opening Inzwi from the launcher brings the main screen to the front (singleTask) and closes
        // anything above it, so setup comes back here until it is finished.
        if (AppUi.settings?.setupDone == false && !SetupActivity.showing) SetupActivity.open(this)
    }
    override fun onPause() { AppUi.detach(redraw); super.onPause() }

    /** Volume-up held for a moment also starts talking, for users who can't find the screen button. */
    override fun onKeyLongPress(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_UP) { AppUi.onTalk(); return true }
        return super.onKeyLongPress(keyCode, event)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_UP) { event?.startTracking(); return true }
        return super.onKeyDown(keyCode, event)
    }

    private fun draw() {
        val s = AppUi.state
        val mode = if (s.online) "online" else "offline"
        status.text = "${s.status} · ${s.languageMode.spokenName} · $mode · ${s.accessMode.replace('_', ' ')} mode"
        talk.text = when (s.status) {
            Status.LISTENING -> "Listening… tap to stop"
            Status.SPEAKING -> "Speaking… tap to interrupt"
            Status.THINKING -> "Thinking…"
            else -> "Talk to Inzwi"
        }
        heard.text = if (s.transcript.isBlank()) "" else "You: ${s.transcript}"
        said.text = s.errorMessage ?: s.reply
        val plan = AppUi.lockedPlan
        lockPanel.visibility = if (plan != null) View.VISIBLE else View.GONE
        lockText.text = if (plan != null) "Safety Lock: ${plan.reply.ifBlank { "this action needs your OK" }}" else ""
        serviceBanner.visibility = if (AppUi.serviceRunning()) View.GONE else View.VISIBLE
    }

    private fun askPermissions() {
        val wanted = SetupActivity.missingPermissions(this)
        if (wanted.isNotEmpty()) requestPermissions(wanted.toTypedArray(), 1)
    }
}
