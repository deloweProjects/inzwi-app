package com.inzwi.providers

import org.json.JSONObject
import java.net.URLEncoder

/**
 * The Inzwi account: the easy way to get AI credit (docs/ACCOUNTS.md has the full design).
 *
 * The phone holds no merchant or CAIMEx secrets. It talks to the Inzwi account server, which:
 *  - makes an account from a phone number (no password: the EcoCash PIN on the first top-up proves
 *    the number is yours),
 *  - gives the phone a personal token plus an OpenAI-compatible address (`base_url`), and forwards
 *    requests to CAIMEx with the real key, counting each user's spending,
 *  - charges EcoCash (EcoCash Open API or Paynow express checkout), and credits the account once
 *    the payment is confirmed.
 *
 * Because the server speaks the same API as CAIMEx (including `GET /key`), the rest of Inzwi works
 * as before: the token is the "API key" and `base_url` is the gateway address.
 */
class AccountClient(accountUrl: String, private val token: String = "") {
    private val base = accountUrl.trim().trimEnd('/')

    /** Make (or find again) the account for this phone number. */
    fun signUp(msisdn: String, language: String, device: String): AccountGrant {
        val data = post("/accounts", JSONObject().put("phone", msisdn).put("language", language).put("device", device))
        return AccountGrant(
            accountId = data.optString("account_id"),
            token = data.getString("token"),
            baseUrl = data.optString("base_url").ifBlank { "$base/v1" },
            balanceUsd = data.optNumber("balance_usd"),
        )
    }

    fun balance(): Balance {
        val data = get("/balance")
        return Balance(
            canSpend = if (data.has("can_spend")) data.optBoolean("can_spend") else null,
            remainingUsd = data.optNumber("balance_usd"),
        )
    }

    /** Ask the server to send an EcoCash (or OneMoney) payment request to [msisdn]. */
    fun startTopUp(msisdn: String, amountUsd: Double, method: String): TopUp {
        require(amountUsd in TopUps.MIN_USD..TopUps.MAX_USD) { "amount out of range" }
        val body = JSONObject().put("phone", msisdn).put("amount", TopUps.money(amountUsd))
            .put("currency", "USD").put("method", method)
        return TopUps.read(post("/topups", body))
    }

    fun topUpStatus(id: String): TopUp = TopUps.read(get("/topups/" + URLEncoder.encode(id, "UTF-8")))

    /**
     * Poll until the payment is paid or failed, or [timeoutMs] passes (the user may need a minute
     * to find the PIN prompt). [onPending] runs before each wait, so the app can say "still waiting".
     */
    fun waitForTopUp(id: String, timeoutMs: Long = 120_000, everyMs: Long = 4_000,
                     sleep: (Long) -> Unit = { Thread.sleep(it) }, onPending: (Int) -> Unit = {}): TopUp {
        var waited = 0L
        var round = 0
        while (true) {
            val t = runCatching { topUpStatus(id) }.getOrElse { TopUp(id, TopUpStatus.UNKNOWN, it.message.orEmpty(), null) }
            if (t.status == TopUpStatus.PAID || t.status == TopUpStatus.FAILED) return t
            if (waited >= timeoutMs) return t.copy(status = if (t.status == TopUpStatus.UNKNOWN) TopUpStatus.UNKNOWN else TopUpStatus.PENDING)
            onPending(++round)
            sleep(everyMs)
            waited += everyMs
        }
    }

    // ------------------------------------------------------------------ transport
    private fun headers(json: Boolean): Map<String, String> {
        val h = mutableMapOf("Accept" to "application/json")
        if (token.isNotBlank()) h["Authorization"] = "Bearer $token"
        if (json) h["Content-Type"] = "application/json"
        return h
    }

    private fun post(path: String, body: JSONObject): JSONObject {
        check(base.isNotBlank()) { "no account server set" }
        val (code, bytes) = Http.transport.send("POST", base + path, headers(true), body.toString().toByteArray(Charsets.UTF_8), 20_000)
        return parse(code, bytes)
    }

    private fun get(path: String): JSONObject {
        check(base.isNotBlank()) { "no account server set" }
        val (code, bytes) = Http.transport.send("GET", base + path, headers(false), null, 10_000)
        return parse(code, bytes)
    }

    private fun parse(code: Int, bytes: ByteArray): JSONObject {
        val text = String(bytes, Charsets.UTF_8)
        if (code !in 200..299) throw ProviderError(code, text)
        return if (text.isBlank()) JSONObject() else JSONObject(text)
    }
}

data class AccountGrant(val accountId: String, val token: String, val baseUrl: String, val balanceUsd: Double?)

data class Balance(val canSpend: Boolean?, val remainingUsd: Double?)

enum class TopUpStatus { PENDING, PAID, FAILED, UNKNOWN }

data class TopUp(val id: String, val status: TopUpStatus, val message: String, val balanceUsd: Double?)

/** Top-up rules shared by the setup screens, Settings and the voice command. */
object TopUps {
    const val MIN_USD = 0.5
    const val MAX_USD = 50.0
    /** The buttons and the spoken choices: small amounts first (most users top up a little, often). */
    val AMOUNTS_USD = listOf(1.0, 2.0, 5.0, 10.0)

    fun money(usd: Double) = String.format(java.util.Locale.US, "%.2f", usd)

    /** "$2" or "$2.50", the way a person says it. */
    fun spoken(usd: Double) = if (usd % 1.0 == 0.0) "$${usd.toInt()}" else "$" + money(usd)

    /** "top up 2 dollars", "five", "$1.50" -> the amount, if it is allowed. */
    fun amountIn(text: String): Double? {
        val t = text.lowercase()
        Regex("""(\d+(?:[.,]\d{1,2})?)""").find(t)?.let { m ->
            return m.groupValues[1].replace(',', '.').toDoubleOrNull()?.takeIf { it in MIN_USD..MAX_USD }
        }
        val words = mapOf("one" to 1.0, "two" to 2.0, "three" to 3.0, "five" to 5.0, "ten" to 10.0, "twenty" to 20.0,
            "imwe" to 1.0, "piri" to 2.0, "nhatu" to 3.0, "shanu" to 5.0, "gumi" to 10.0,
            "kunye" to 1.0, "mbili" to 2.0, "ntathu" to 3.0, "nhlanu" to 5.0, "tshumi" to 10.0)
        return words.entries.firstOrNull { (w, _) -> Regex("""\b$w\b""").containsMatchIn(t) }?.value
    }

    internal fun read(data: JSONObject): TopUp {
        val status = when (data.optString("status").lowercase()) {
            "pending", "sent", "awaiting", "awaiting delivery", "created" -> TopUpStatus.PENDING
            "paid", "success", "successful", "charged", "completed" -> TopUpStatus.PAID
            "failed", "cancelled", "canceled", "declined", "expired", "error" -> TopUpStatus.FAILED
            else -> TopUpStatus.UNKNOWN
        }
        return TopUp(data.optString("id"), status, data.optString("message"), data.optNumber("balance_usd"))
    }
}

/** Zimbabwe mobile numbers: the shape EcoCash and OneMoney need (2637XXXXXXXX). */
object Phones {
    private val VALID = Regex("""^2637[1378]\d{7}$""")

    fun normalizeZw(raw: String): String? {
        var d = raw.filter { it.isDigit() }
        if (d.startsWith("00")) d = d.drop(2)
        d = when {
            d.startsWith("263") -> d
            d.startsWith("0") && d.length == 10 -> "263" + d.drop(1)
            d.startsWith("7") && d.length == 9 -> "263$d"
            else -> d
        }
        return d.takeIf { VALID.matches(it) }
    }

    /** Which wallet a number pays with: 077/078 Econet = EcoCash, 071 NetOne = OneMoney, 073 Telecel. */
    fun wallet(msisdn: String): String = when (msisdn.getOrNull(4)) {
        '7', '8' -> "ecocash"
        '1' -> "onemoney"
        else -> "telecash"
    }

    fun walletName(msisdn: String) = when (wallet(msisdn)) { "ecocash" -> "EcoCash"; "onemoney" -> "OneMoney"; else -> "Telecash" }

    /** "4 5 6 7": the last four digits, spaced so a voice reads them one by one. */
    fun spokenEnding(msisdn: String) = msisdn.takeLast(4).toList().joinToString(" ")
}

private fun JSONObject.optNumber(name: String): Double? {
    val v = opt(name)
    return (v as? Number)?.toDouble() ?: (v as? String)?.toDoubleOrNull()
}
