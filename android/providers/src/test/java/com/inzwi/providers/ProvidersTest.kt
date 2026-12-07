package com.inzwi.providers

import com.inzwi.core.InzwiSettings
import com.inzwi.core.MemoryStore
import com.inzwi.core.NetState
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

class ProvidersTest {
    private val original = Http.transport

    @After fun restore() { Http.transport = original; NetState.reset() }

    private fun settings(key: String = "k") = InzwiSettings(MemoryStore()).apply { apiKey = key }

    @Test fun autoModeUsesCaimexDefaults() {
        val p = ProviderProfile(settings())
        val r = p.route(Task.CHAT_FAST)!!
        assertEquals("caimex", r.provider.name)
        assertEquals("caimex/auto", r.model)
        assertEquals("deepseek-v4-1-flash-1017", p.route(Task.TRANSLATE)!!.model)
        assertNull(ProviderProfile(settings("")).route(Task.CHAT_FAST))
    }

    @Test fun customPickWithoutKeyFallsBackToCaimex() {
        val s = settings()
        val p = ProviderProfile(s)
        assertTrue(p.use("openai", Task.VISION, "gpt-4.1-mini"))
        assertEquals("caimex", p.route(Task.VISION)!!.provider.name)  // no OPENAI_API_KEY yet
        s["OPENAI_API_KEY"] = "o"
        assertEquals("gpt-4.1-mini", p.route(Task.VISION)!!.model)
        assertFalse(p.use("openrouter", Task.STT))                    // no speech endpoints
        p.useAuto()
        assertEquals("caimex", p.route(Task.VISION)!!.provider.name)
    }

    @Test fun chatSendsCaimexFieldsAndParsesTheReply() {
        var sent: JSONObject? = null
        Http.transport = Transport { _, url, headers, body, _ ->
            assertTrue(url.endsWith("/chat/completions"))
            assertEquals("Bearer k", headers["Authorization"])
            sent = JSONObject(String(body!!))
            200 to """{"choices":[{"message":{"role":"assistant","content":"Hi there"}}]}""".toByteArray()
        }
        val out = Providers(settings()).complete(Task.CHAT_FAST, "sys", "hello")
        assertEquals("Hi there", out)
        assertEquals("caimex/auto", sent!!.getString("model"))
        assertTrue(sent!!.has("retry"))
    }

    @Test fun connectionErrorMarksOffline() {
        Http.transport = Transport { _, _, _, _, _ -> throw IOException("no route") }
        runCatching { Providers(settings()).chat(Task.CHAT_FAST, JSONArray()) }
        assertEquals(NetState.Reason.UNREACHABLE, NetState.reason)
    }

    @Test fun outOfCreditIsCheckedAgainstTheKeyEndpoint() {
        Http.transport = Transport { method, url, _, _, _ ->
            if (method == "GET" && url.endsWith("/key")) 200 to """{"can_spend": false}""".toByteArray()
            else 402 to """{"error":"payment required"}""".toByteArray()
        }
        runCatching { Providers(settings()).complete(Task.CHAT_FAST, "s", "u") }
        assertEquals(NetState.Reason.NO_CREDIT, NetState.reason)
        assertEquals(false, Credit.readKeyState(JSONObject("""{"data":{"limit_remaining":0}}""")))
        assertNull(Credit.readKeyState(JSONObject("{}")))
    }

    @Test fun tasksParseFromSpokenNames() {
        assertEquals(Task.CHAT_DEEP, Task.parse("deep thinking"))
        assertEquals(Task.VISION, Task.parse("eyes"))
        assertNull(Task.parse("cooking"))
    }
}
