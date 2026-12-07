package com.inzwi.brain

import com.inzwi.brain.offline.Commands
import com.inzwi.brain.offline.Intents
import com.inzwi.brain.online.AgentLoop
import com.inzwi.brain.online.ToolAgent
import com.inzwi.core.Actions
import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import com.inzwi.core.MemoryStore
import com.inzwi.core.ModelTier
import com.inzwi.core.ScreenSnapshot
import com.inzwi.core.Speaker
import com.inzwi.core.UIElement
import com.inzwi.providers.Http
import com.inzwi.providers.Providers
import com.inzwi.providers.Transport
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BrainTest {
    private val original = Http.transport
    @After fun restore() { Http.transport = original }

    @Test fun englishCommands() {
        assertEquals("time", Commands.match("What time is it?")?.kind)
        assertEquals("battery", Commands.match("please check my battery")?.kind)
        assertEquals("whatsapp", Commands.match("open WhatsApp")?.args?.get("app"))
        assertNull(Commands.match("open the second email") { it == "whatsapp" })
        assertEquals("back", Commands.match("go back")?.let { (it.args["cmd"] as? com.inzwi.control.offline.access.AccessCommand)?.args?.get("name") })
        assertEquals("Rudo", Commands.match("call Rudo")?.args?.get("who").toString().replaceFirstChar { it.uppercase() })
        // Online, the agent reads and taps better: these are offline-only.
        assertNull(Commands.match("read the screen"))
        assertEquals("read_screen", Commands.match("read the screen", aiDown = true)?.kind)
        assertEquals("mode", Commands.match("you take over")?.kind)
    }

    @Test fun shonaClosedVocabulary() {
        assertEquals("time", Commands.match("inguva yei", LanguageMode.SN)?.kind)
        assertEquals("press_key", Commands.match("dzokera shure", LanguageMode.SN)?.kind)
        assertEquals("whatsapp", Commands.match("vhura whatsapp", LanguageMode.SN)?.args?.get("app"))
        assertNull(Commands.match("ndiri kufara", LanguageMode.SN))
    }

    @Test fun intents() {
        assertEquals(LanguageMode.SN, Intents.match("switch to Shona")?.language)
        assertEquals(LanguageMode.EN, Intents.match("taura chirungu")?.language)
        assertEquals("gmail", Intents.match("open my email")?.target)
        assertNull(Intents.match("open the settings for wifi"))
    }

    @Test fun notepad() {
        val n = Notepad()
        val a = n.add("open Gmail")
        n.add("read the newest email")
        n.done(a)
        assertTrue(n.spokenSummary().contains("Done: open Gmail."))
        assertTrue(n.spokenSummary().contains("Still to do: read the newest email."))
        assertEquals("summary", Notepad.matchCommand("What's left?"))
    }

    @Test fun talkerSaysThingsInOrder() {
        val said = mutableListOf<String>()
        val speaker = object : Speaker {
            override fun speak(text: String, language: LanguageMode, englishFallback: String?) { said += text }
            override fun stop() {}
            override fun chime(kind: String) {}
            override val isSpeaking = false
        }
        val t = Talker(speaker)
        t.say("one"); t.say("two")
        t.drain(2000)
        Thread.sleep(300)
        assertEquals(listOf("one", "two"), said)
        t.close()
    }

    @Test fun toolAgentRunsInfoToolsThenHandsOutOneAction() {
        val replies = ArrayDeque(listOf(
            // round 1: a web search (info) -> run at once
            msg(call("c1", "web_search", """{"query":"weather Harare"}""")),
            // round 2: an action
            msg(call("c2", "click", """{"element_id":"1","say":"Opening it.","done":false,"risk":"low"}""")),
            // after the action: finish
            msg(call("c3", "speak", """{"reply":"It's sunny. What next?"}""")),
        ))
        val sent = mutableListOf<JSONObject>()
        Http.transport = Transport { _, _, _, body, _ ->
            sent += JSONObject(String(body!!))
            200 to JSONObject().put("choices", JSONArray().put(JSONObject().put("message", replies.removeFirst()))).toString().toByteArray()
        }
        val providers = Providers(InzwiSettings(MemoryStore()).apply { apiKey = "k" })
        val agent = ToolAgent(providers, ToolAgent.InfoTools(webSearch = { "Sunny, 28 degrees." }))
        val thread = agent.start("what's the weather", ModelTier.FAST, LanguageMode.EN, "")
        val snap = ScreenSnapshot("Chrome", listOf(UIElement("1", "Weather", "Button", clickable = true)))
        val step = agent.next(thread, snap, null)
        assertTrue(step is ToolAgent.Step.Act)
        assertEquals(Actions.CLICK, (step as ToolAgent.Step.Act).plan.action)
        val last = agent.next(thread, snap, "Done: tapped.")
        assertEquals("It's sunny. What next?", (last as ToolAgent.Step.Final).reply)
        // Every tool call got its result, the search result included.
        val msgs = sent.last().getJSONArray("messages")
        val toolResults = (0 until msgs.length()).map { msgs.getJSONObject(it) }.filter { it.optString("role") == "tool" }
        assertEquals(listOf("c1", "c2"), toolResults.map { it.getString("tool_call_id") })
        assertTrue(toolResults[0].getString("content").contains("Sunny"))
        assertTrue(sent.first().getJSONArray("tools").length() > 8)
    }

    @Test fun tiers() {
        assertEquals(ModelTier.REASONING, AgentLoop.chooseTier("summarise this page"))
        assertEquals(ModelTier.FAST, AgentLoop.chooseTier("open whatsapp"))
    }

    private fun call(id: String, name: String, args: String) = JSONObject().put("id", id).put("type", "function")
        .put("function", JSONObject().put("name", name).put("arguments", args))

    private fun msg(vararg calls: JSONObject) = JSONObject().put("role", "assistant").put("content", JSONObject.NULL)
        .put("tool_calls", JSONArray(calls.toList()))
}
