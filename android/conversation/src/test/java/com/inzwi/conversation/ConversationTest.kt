package com.inzwi.conversation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ConversationTest {
    @Test fun yesAndNoInThreeLanguages() {
        assertTrue(Replies.isConfirmation("Yes please"))
        assertTrue(Replies.isConfirmation("hongu"))
        assertTrue(Replies.isConfirmation("Yebo"))
        assertFalse(Replies.isConfirmation("not yes"))
        assertTrue(Replies.isDecline("kwete"))
        assertTrue(Replies.isDecline("no thanks"))
        assertFalse(Replies.isDecline("know"))
    }

    @Test fun echoIsDetected() {
        assertTrue(Echo.isEcho("what would you like to do", "I've opened Chrome. What would you like to do?"))
        assertFalse(Echo.isEcho("open whatsapp", "I've opened Chrome. What would you like to do?"))
        assertEquals(1.0, Echo.similarity("abc", "abc"), 1e-9)
    }

    @Test fun handsFreeOnlyAfterAQuestion() {
        val hf = HandsFree(limit = 2)
        assertFalse(hf.shouldListen("Done."))
        assertTrue(hf.shouldListen("Anything else?"))
        assertTrue(hf.shouldListen("Anything else?"))
        assertFalse(hf.shouldListen("Anything else?"))
        assertEquals("nothing heard", hf.ended("", "Anything else?"))
        assertEquals("stray word", hf.ended("Iwe.", "Anything else?"))
        assertNull(hf.ended("yes", "Anything else?"))
        assertNull(hf.ended("stop", "Anything else?") { it == "stop" })
    }

    @Test fun taskCheck() {
        assertTrue(taskVerified(true, listOf("click 3 -> ok")))
        assertFalse(taskVerified(true, listOf("click 3 -> FAILED")))
        assertFalse(taskVerified(false, emptyList()))
    }
}
