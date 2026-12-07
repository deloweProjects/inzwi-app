package com.inzwi.screen

import com.inzwi.core.ScreenSnapshot
import com.inzwi.core.UIElement
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DescribeTest {
    private val snap = ScreenSnapshot(
        "WhatsApp", listOf(
            UIElement("0", "Chats", "Heading"),
            UIElement("1", "Send message", "Button", clickable = true),
            UIElement("2", "Send", "Button", clickable = true),
        ), "Chats\nRudo\nHello",
    )

    @Test fun findsBySpokenName() {
        assertEquals("2", Describe.find(snap, "the send button")?.id)
        assertEquals("1", Describe.find(snap, "send mess")?.id)
        assertNull(Describe.find(snap, "camera"))
    }

    @Test fun describesTheScreen() {
        assertEquals("WhatsApp. Chats. Rudo. Hello", Describe.screen(snap))
        assertEquals("Send, button", Describe.element(snap.elements[2]))
    }
}
