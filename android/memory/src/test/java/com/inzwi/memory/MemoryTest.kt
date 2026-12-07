package com.inzwi.memory

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class MemoryTest {
    @Test fun conversationFoldsOldTurns() {
        val m = ConversationMemory(maxTurns = 4)
        repeat(6) { m.add("question $it", "answer $it") }
        assertTrue(m.size <= 4)
        assertTrue(m.summary.contains("question 0"))
        assertEquals("answer 5", m.lastReply())
    }

    @Test fun profileRemembersAndForgets() {
        val f = File.createTempFile("profile", ".json").apply { delete() }
        val p = UserProfile(f)
        assertTrue(p.remember("The user's sister is Rudo"))
        assertFalse(p.remember("the user's sister is Rudo."))
        assertFalse(p.remember("My PIN is 1234"))
        assertEquals(listOf("The user's sister is Rudo"), UserProfile(f).asList())
        assertEquals(1, p.forget("Rudo").size)
        assertTrue(UserProfile(f).asList().isEmpty())
        f.delete()
    }

    @Test fun remindersRoundTrip() {
        val f = File.createTempFile("rem", ".json")
        val s = ReminderStore(f)
        s.saveOpen(listOf(mapOf("task" to "call mum", "status" to "pending")))
        assertEquals("call mum", ReminderStore(f).loadOpen().single()["task"])
        f.delete()
    }
}
