package com.inzwi.brain

import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.NetState
import com.inzwi.language.CreditWords
import com.inzwi.language.SetupPhrases
import com.inzwi.providers.AccountClient
import com.inzwi.providers.Balance
import com.inzwi.providers.Phones
import com.inzwi.providers.Providers
import com.inzwi.providers.TopUpStatus
import com.inzwi.providers.TopUps

/**
 * The account and credit desk: making an Inzwi account, saving a pasted key, checking the
 * balance and topping up with EcoCash, from the setup screens, Settings, or by voice.
 *
 * Voice top-up is a short dialogue, so it works with no screen at all:
 *   "top up" -> "How much?" -> "two dollars" -> "Shall I send an EcoCash request for $2 to the number
 *   ending 4 5 6 7?" -> "yes" -> "Enter your PIN when your phone asks." -> ... -> "Done: $2 has been added."
 * Money only moves after the user says yes here AND enters their own PIN on the EcoCash prompt.
 */
class AccountDesk(
    private val settings: InzwiSettings,
    private val providers: Providers,
    /** Speak a line in a language; [english] is the fallback when that language has no voice. */
    private val say: (text: String, lang: LanguageMode, english: String) -> Unit,
    /** The account server (settings, else the build's default); blank = no accounts. */
    private val accountUrl: () -> String,
    private val deviceId: () -> String,
    private val sleep: (Long) -> Unit = { Thread.sleep(it) },
    /** Where the slow wait for the PIN runs, so the user can keep talking meanwhile. */
    private val background: (() -> Unit) -> Unit = { it() },
) {
    enum class Waiting { NONE, AMOUNT, CONFIRM }

    @Volatile var waiting = Waiting.NONE
        private set
    @Volatile private var amount = 0.0

    val accountsAvailable: Boolean get() = accountUrl().isNotBlank()
    val hasAccount: Boolean get() = settings.keySource == "account" && settings.apiKey.isNotBlank() && settings.phone.isNotBlank()

    fun words(key: String, lang: LanguageMode, vararg vars: Pair<String, String>) = SetupPhrases.say(key, lang, *vars)

    private fun speak(key: String, lang: LanguageMode, vararg vars: Pair<String, String>): String {
        val text = words(key, lang, *vars)
        say(text, lang, words(key, LanguageMode.EN, *vars))
        return text
    }

    // ------------------------------------------------------------------ setup / Settings
    fun createAccount(msisdn: String): Boolean = runCatching {
        val grant = AccountClient(accountUrl()).signUp(msisdn, settings.language.code, deviceId())
        settings.phone = msisdn
        settings.apiKey = grant.token
        settings.baseUrl = grant.baseUrl
        settings.keySource = "account"
        if (NetState.reason == NetState.Reason.NO_CREDIT) providers.probe()
        true
    }.getOrElse { Log.w(TAG, "sign-up failed: ${it.message}"); false }

    /** Save a pasted key if it works; the old key stays if it doesn't. */
    fun saveOwnKey(key: String): Boolean {
        val old = Triple(settings.apiKey, settings.baseUrl, settings.keySource)
        settings.apiKey = key
        if (old.third == "account") settings.baseUrl = InzwiSettings.DEFAULT_BASE_URL
        if (providers.checkKey()) { settings.keySource = "own"; providers.probe(); return true }
        settings.apiKey = old.first; settings.baseUrl = old.second; settings.keySource = old.third
        return false
    }

    fun balance(): Balance? = if (hasAccount) runCatching { AccountClient(accountUrl(), settings.apiKey).balance() }.getOrNull()
        else providers.balance()

    /** The balance as a spoken line, or "" when there is no AI credit set up at all. */
    fun balanceLine(lang: LanguageMode): String {
        if (!providers.configured) return ""
        val b = balance() ?: return words("balance_unknown", lang)
        val left = b.remainingUsd
        return when {
            left != null && left <= 0.0 -> words("balance_empty", lang)
            left != null -> words("balance", lang, "balance" to TopUps.spoken(left))
            b.canSpend == false -> words("balance_empty", lang)
            b.canSpend == true -> words("balance_ok", lang)
            else -> words("balance_unknown", lang)
        }
    }

    /**
     * Charge [usd] to the saved number and wait for the PIN. Speaks each step; [shown] gets the same
     * lines for the screen. True once the money is in.
     */
    fun topUp(usd: Double, lang: LanguageMode, shown: (String) -> Unit = {}): Boolean {
        val phone = settings.phone
        val wallet = Phones.walletName(phone)
        val vars = arrayOf("wallet" to wallet, "amount" to TopUps.spoken(usd), "ending" to Phones.spokenEnding(phone))
        val client = AccountClient(accountUrl(), settings.apiKey)
        val started = runCatching { client.startTopUp(phone, usd, Phones.wallet(phone)) }
            .getOrElse { Log.w(TAG, "top-up failed to start: ${it.message}"); null }
        if (started == null || started.status == TopUpStatus.FAILED) { shown(speak("topup_failed", lang)); return false }
        shown(speak("topup_sent", lang, *vars))
        val end = client.waitForTopUp(started.id, sleep = sleep) { round -> if (round % 5 == 0) shown(speak("topup_waiting", lang)) }
        return when (end.status) {
            TopUpStatus.PAID -> { providers.probe(); shown(speak("topup_paid", lang, *vars)); true }
            TopUpStatus.FAILED -> { shown(speak("topup_failed", lang)); false }
            else -> { shown(speak("topup_timeout", lang, *vars)); false }
        }
    }

    // ------------------------------------------------------------------ by voice
    /** What a spoken request means here: "setup", "topup", "balance" or null (not ours). */
    fun command(vararg texts: String): String? = texts.firstNotNullOfOrNull { CreditWords.match(it) }

    /**
     * Handle "top up" / "my balance". Returns "setup" when the app should open the setup screens
     * (no account yet), otherwise null after speaking.
     */
    fun onCommand(cmd: String, text: String, lang: LanguageMode): String? {
        when (cmd) {
            "balance" -> {
                val line = balanceLine(lang).ifBlank { words("topup_no_account", lang) }
                say(line, lang, balanceLine(LanguageMode.EN).ifBlank { words("topup_no_account", LanguageMode.EN) })
            }
            "topup" -> {
                if (!hasAccount) {
                    if (accountsAvailable) return "setup"
                    speak("topup_no_account", lang); return null
                }
                val usd = TopUps.amountIn(text)
                if (usd == null) { waiting = Waiting.AMOUNT; speak("topup_ask_amount", lang) } else askToConfirm(usd, lang)
            }
            "setup" -> return "setup"
        }
        return null
    }

    /** The user's answer while a top-up question is open. Returns true when the answer was used. */
    fun answer(text: String, lang: LanguageMode, yes: (String) -> Boolean, no: (String) -> Boolean): Boolean {
        when (waiting) {
            Waiting.NONE -> return false
            Waiting.AMOUNT -> {
                val usd = TopUps.amountIn(text)
                if (usd == null) { waiting = Waiting.NONE; return no(text).also { if (it) speak("topup_cancelled", lang) } }
                askToConfirm(usd, lang)
            }
            Waiting.CONFIRM -> {
                waiting = Waiting.NONE
                when {
                    yes(text) -> { val usd = amount; background { topUp(usd, lang) } }
                    no(text) -> speak("topup_cancelled", lang)
                    else -> return false  // something else: drop the question, treat it as a new request
                }
            }
        }
        return true
    }

    fun cancel() { waiting = Waiting.NONE }

    private fun askToConfirm(usd: Double, lang: LanguageMode) {
        amount = usd
        waiting = Waiting.CONFIRM
        val phone = settings.phone
        speak("topup_confirm", lang, "wallet" to Phones.walletName(phone), "amount" to TopUps.spoken(usd),
            "ending" to Phones.spokenEnding(phone))
    }

    companion object { private const val TAG = "inzwi.account" }
}
