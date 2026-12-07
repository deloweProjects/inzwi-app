package com.inzwi.appui

import android.app.Activity
import android.os.Bundle
import android.text.InputType
import android.widget.CheckBox
import android.widget.EditText
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.Toast
import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode

/**
 * App Settings for a sighted helper (the Android twin of the Windows App Settings window):
 * the AI key, the gateway address, the language, and how Inzwi talks.
 */
class SettingsActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val s = AppUi.settings ?: run { finish(); return }
        val root = Ui.column(this)

        fun label(t: String) = root.addView(Ui.text(this, 18f, bold = true).apply { text = t }, Ui.matchWrap())
        fun field(value: String, secret: Boolean, desc: String) = EditText(this).apply {
            setText(value)
            setTextColor(Ui.WHITE)
            textSize = 18f
            contentDescription = desc
            inputType = if (secret) InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            else InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }.also { root.addView(it, Ui.matchWrap()) }
        fun check(t: String, on: Boolean) = CheckBox(this).apply {
            text = t; isChecked = on; setTextColor(Ui.WHITE); textSize = 18f
        }.also { root.addView(it, Ui.matchWrap()) }

        label("AI credit")
        val credit = Ui.text(this, 18f, live = true).apply { text = "Checking your credit…" }
        root.addView(credit, Ui.matchWrap())
        AppUi.balanceLine { line -> runOnUiThread { credit.text = line.ifBlank { "No AI credit is set up yet." } } }
        root.addView(Ui.button(this, "Top up with EcoCash", inverted = true) { SetupActivity.open(this, SetupStep.TOP_UP) }, Ui.matchWrap())
        root.addView(Ui.button(this, "Run setup again") { SetupActivity.open(this) }, Ui.matchWrap())

        label("CAIMEx API key")
        val key = field(s.apiKey, secret = true, desc = "CAIMEx API key")
        label("Gateway address")
        val url = field(s.baseUrl, secret = false, desc = "Gateway address")

        label("Inzwi account server")
        val accountUrl = field(s.accountUrl, secret = false, desc = "Inzwi account server")

        label("Language")
        val group = RadioGroup(this)
        val buttons = LanguageMode.entries.associateWith { lang ->
            RadioButton(this).apply { text = lang.spokenName; setTextColor(Ui.WHITE); textSize = 18f; id = View_id(lang) }
                .also { group.addView(it) }
        }
        buttons[s.language]?.isChecked = true
        root.addView(group, Ui.matchWrap())

        val english = check("Always answer in English", s.englishReplies)
        val followUp = check("Listen for my answer after Inzwi asks a question", s.followUp)
        val background = check("Keep long tasks going when I ask something new", s.backgroundTasks)

        root.addView(Ui.button(this, "Save", inverted = true) {
            if (key.text.toString().trim() != s.apiKey) s.keySource = "own"
            s.apiKey = key.text.toString()
            s.baseUrl = url.text.toString().ifBlank { InzwiSettings.DEFAULT_BASE_URL }
            s.accountUrl = accountUrl.text.toString()
            val lang = buttons.entries.firstOrNull { it.value.isChecked }?.key ?: LanguageMode.EN
            s.language = lang
            s.englishReplies = english.isChecked
            s.followUp = followUp.isChecked
            s.backgroundTasks = background.isChecked
            AppUi.onLanguage(lang)
            AppUi.onSettingsSaved()
            Toast.makeText(this, "Saved", Toast.LENGTH_SHORT).show()
            finish()
        }, Ui.matchWrap())
        root.addView(Ui.button(this, "Open Accessibility settings") { AppUi.openAccessibilitySettings() }, Ui.matchWrap())
        setContentView(Ui.edgeSafe(ScrollView(this).apply { setBackgroundColor(Ui.BLACK); addView(root) }))
    }

    @Suppress("FunctionName")
    private fun View_id(lang: LanguageMode) = 1000 + lang.ordinal
}
