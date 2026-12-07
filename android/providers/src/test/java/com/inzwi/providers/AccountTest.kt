package com.inzwi.providers

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AccountTest {
    private val original = Http.transport
    @After fun restore() { Http.transport = original }

    @Test fun zimbabweNumbersAreNormalised() {
        assertEquals("263771234567", Phones.normalizeZw("0771 234 567"))
        assertEquals("263781234567", Phones.normalizeZw("+263 78 123 4567"))
        assertEquals("263711234567", Phones.normalizeZw("00263711234567"))
        assertEquals("263731234567", Phones.normalizeZw("731234567"))
        assertNull(Phones.normalizeZw("0241234567"))   // a landline
        assertNull(Phones.normalizeZw("077123"))
        assertEquals("ecocash", Phones.wallet("263771234567"))
        assertEquals("onemoney", Phones.wallet("263711234567"))
        assertEquals("4 5 6 7", Phones.spokenEnding("263771234567"))
    }

    @Test fun amountsAreReadFromSpeech() {
        assertEquals(2.0, TopUps.amountIn("top up 2 dollars")!!, 0.0)
        assertEquals(1.5, TopUps.amountIn("\$1,50")!!, 0.0)
        assertEquals(5.0, TopUps.amountIn("five please")!!, 0.0)
        assertEquals(2.0, TopUps.amountIn("madhora maviri? piri")!!, 0.0)
        assertNull(TopUps.amountIn("top up"))
        assertNull(TopUps.amountIn("500 dollars"))     // above the limit
        assertEquals("$2", TopUps.spoken(2.0))
        assertEquals("$1.50", TopUps.spoken(1.5))
    }

    @Test fun signUpTopUpAndPoll() {
        val calls = mutableListOf<String>()
        var polls = 0
        Http.transport = Transport { method, url, headers, body, _ ->
            calls += "$method $url ${headers["Authorization"].orEmpty()}"
            val json = when {
                url.endsWith("/accounts") -> """{"account_id":"a1","token":"tok","base_url":"https://acc.example/v1","balance_usd":0.25}"""
                url.endsWith("/topups") && method == "POST" -> {
                    val sent = String(body!!)
                    assert(sent.contains("\"amount\":\"2.00\"") && sent.contains("\"method\":\"ecocash\"")) { sent }
                    """{"id":"t1","status":"pending"}"""
                }
                url.endsWith("/topups/t1") -> if (++polls < 3) """{"id":"t1","status":"pending"}""" else """{"id":"t1","status":"paid","balance_usd":2.25}"""
                else -> """{"balance_usd":"2.25","can_spend":true}"""
            }
            200 to json.toByteArray()
        }
        val grant = AccountClient("https://acc.example/").signUp("263771234567", "sn", "dev")
        assertEquals("tok", grant.token)
        assertEquals("https://acc.example/v1", grant.baseUrl)
        val client = AccountClient("https://acc.example", grant.token)
        val t = client.startTopUp("263771234567", 2.0, "ecocash")
        assertEquals(TopUpStatus.PENDING, t.status)
        var waits = 0
        val end = client.waitForTopUp("t1", sleep = { }, onPending = { waits = it })
        assertEquals(TopUpStatus.PAID, end.status)
        assertEquals(2, waits)
        assertEquals(2.25, client.balance().remainingUsd!!, 0.0)
        assert(calls.drop(1).all { it.endsWith("Bearer tok") }) { calls }
    }

    @Test fun pollGivesUpAfterTheTimeout() {
        Http.transport = Transport { _, _, _, _, _ -> 200 to """{"id":"t1","status":"pending"}""".toByteArray() }
        val end = AccountClient("https://acc.example", "tok").waitForTopUp("t1", timeoutMs = 8000, everyMs = 4000, sleep = { })
        assertEquals(TopUpStatus.PENDING, end.status)
    }
}
