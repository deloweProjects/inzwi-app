package com.inzwi.brain

import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import com.inzwi.core.MemoryStore
import com.inzwi.core.NetState
import com.inzwi.providers.Http
import com.inzwi.providers.Providers
import com.inzwi.providers.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AccountDeskTest {
    private val original = Http.transport
    @After fun restore() { Http.transport = original; NetState.reset() }

    private val said = mutableListOf<String>()
    private val settings = InzwiSettings(MemoryStore())
    private val desk = AccountDesk(settings, Providers(settings), { text, _, _ -> said += text },
        accountUrl = { "https://acc.example" }, deviceId = { "dev" }, sleep = { })

    private fun server(pay: String = "paid") {
        Http.transport = Transport { method, url, _, _, _ ->
            val json = when {
                url.endsWith("/accounts") -> """{"token":"tok","base_url":"https://acc.example/v1"}"""
                url.endsWith("/topups") && method == "POST" -> """{"id":"t1","status":"pending"}"""
                url.endsWith("/topups/t1") -> """{"id":"t1","status":"$pay"}"""
                url.endsWith("/balance") -> """{"balance_usd":1.4}"""
                else -> """{"can_spend":true}"""
            }
            200 to json.toByteArray()
        }
    }

    @Test fun accountThenVoiceTopUp() {
        server()
        assertFalse(desk.hasAccount)
        assertEquals("setup", desk.onCommand("topup", "top up", LanguageMode.EN))  // no account yet: open setup
        assertTrue(desk.createAccount("263771234567"))
        assertTrue(desk.hasAccount)
        assertEquals("tok", settings.apiKey)
        assertEquals("https://acc.example/v1", settings.baseUrl)

        desk.onCommand("topup", "top up", LanguageMode.EN)
        assertEquals(AccountDesk.Waiting.AMOUNT, desk.waiting)
        assertTrue(desk.answer("two dollars", LanguageMode.EN, { false }, { false }))
        assertEquals(AccountDesk.Waiting.CONFIRM, desk.waiting)
        assertTrue(said.last().contains("$2") && said.last().contains("4 5 6 7"))
        assertTrue(desk.answer("yes", LanguageMode.EN, { it == "yes" }, { false }))
        assertTrue(said.any { it.startsWith("I've sent a payment request for $2 through EcoCash") })
        assertTrue(said.last().startsWith("Done: $2"))
        assertEquals(AccountDesk.Waiting.NONE, desk.waiting)
    }

    @Test fun noMeansNoMoney() {
        server()
        desk.createAccount("263771234567")
        desk.onCommand("topup", "top up 5", LanguageMode.EN)
        assertTrue(desk.answer("no", LanguageMode.EN, { false }, { it == "no" }))
        assertTrue(said.last().startsWith("Okay, no top-up"))
        assertFalse(said.any { it.contains("Enter your PIN") })
    }

    @Test fun failedPaymentIsSaid() {
        server(pay = "failed")
        desk.createAccount("263771234567")
        assertFalse(desk.topUp(1.0, LanguageMode.SN))
        assertTrue(said.last().startsWith("Kubhadhara hakuna"))
    }

    @Test fun balanceLine() {
        server()
        assertEquals("", desk.balanceLine(LanguageMode.EN))  // no key at all
        desk.createAccount("263771234567")
        assertTrue(desk.balanceLine(LanguageMode.EN).startsWith("You have $1.40"))
    }
}
