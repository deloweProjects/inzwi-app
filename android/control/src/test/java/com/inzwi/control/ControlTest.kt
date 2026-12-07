package com.inzwi.control

import com.inzwi.control.offline.access.Grammar
import com.inzwi.control.offline.access.Modes
import com.inzwi.control.offline.access.ProfileState
import com.inzwi.control.offline.access.Profiles
import com.inzwi.control.online.Tools
import com.inzwi.core.Actions
import com.inzwi.core.RiskLevel
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ControlTest {
    @Test fun voiceAccessGrammar() {
        assertEquals("show_numbers", Grammar.match("show numbers")?.kind)
        assertEquals(4, Grammar.match("tap 4")?.args?.get("n"))
        assertEquals(3, Grammar.match("please click number three")?.args?.get("n"))
        assertEquals(7, Grammar.match("7", numbersShowing = true)?.args?.get("n"))
        assertNull(Grammar.match("7"))
        assertEquals("back", Grammar.match("go back")?.args?.get("name"))
        assertEquals("next", Grammar.match("next heading")?.args?.get("dir"))
        assertEquals("where", Grammar.match("where am I?")?.kind)
    }

    @Test fun modesByVoice() {
        assertEquals(Modes.HYBRID, Profiles.match("let me use the phone"))
        assertEquals(Modes.SMART, Profiles.match("you take over"))
        assertEquals(Modes.QUIET, Profiles.match("quiet mode"))
        assertNull(Profiles.match("quiet"))
        assertEquals("which", Profiles.match("which mode are you in"))
        val state = ProfileState()
        assertTrue(state.current.aiDrives)
        assertFalse(state.set(Modes.VOICE_ACCESS).aiDrives)
    }

    @Test fun toolCallsBecomePlans() {
        val names = Tools.controlTools().map { it.getJSONObject("function").getString("name") }
        assertEquals(listOf("click", "type_text", "scroll", "system_key", "open_app", "open_url", "list_apps", "wait"), names)
        val plan = Tools.plan("type_text", JSONObject("""{"element_id":"3","text":"hi","press_enter":true,"say":"Sending.","done":false,"risk":"high"}"""))!!
        assertEquals(Actions.TYPE, plan.action)
        assertEquals("3", plan.elementId)
        assertTrue(plan.pressEnter)
        assertEquals(RiskLevel.HIGH, plan.risk)
        assertFalse(plan.done)
        assertNull(Tools.plan("speak", JSONObject()))
    }
}
