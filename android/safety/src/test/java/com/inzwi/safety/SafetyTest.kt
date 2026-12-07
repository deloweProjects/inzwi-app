package com.inzwi.safety

import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.RiskLevel
import com.inzwi.core.UIElement
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SafetyTest {
    @Test fun riskKeywordsMatchWordStarts() {
        assertTrue(Risk.isHighRiskText("Make payment"))
        assertFalse(Risk.isHighRiskText("Display settings"))
        assertTrue(Risk.isHighRiskText("tumira meseji"))
        assertTrue(Risk.isHighRiskText(null, "Thumela"))
        assertFalse(Risk.isHighRiskText(null, ""))
    }

    @Test fun riskyElementNeedsConfirm() {
        val send = UIElement("3", "Send", "Button", clickable = true)
        val open = UIElement("4", "Inbox", "Button", clickable = true)
        assertTrue(Risk.needsConfirmation(ActionPlan(Actions.CLICK, "3"), send))
        assertFalse(Risk.needsConfirmation(ActionPlan(Actions.CLICK, "4"), open))
        assertTrue(Risk.needsConfirmation(ActionPlan(Actions.CLICK, "4", risk = RiskLevel.HIGH), open))
        assertTrue(Risk.needsConfirmation(ActionPlan(Actions.CALL, textInput = "Rudo"), null))
    }

    @Test fun privateFieldsAreRedacted() {
        assertTrue(Privacy.isSensitiveField("Enter PIN"))
        assertTrue(Privacy.isSensitiveField("", "com.bank:id/txtPassword"))
        assertFalse(Privacy.isSensitiveField("Shopping"))
        assertFalse(Privacy.isSensitiveField("Cards"))
        assertTrue(Privacy.isSensitiveField("anything", isPassword = true))
        assertEquals("PIN field: [REDACTED_SENSITIVE_FIELD]", Privacy.redactedName("Your PIN 1234"))
        val field = UIElement("1", "x", "EditText", isSensitive = true)
        assertEquals(Privacy.REFUSE_TYPING, Privacy.typingRefusal(field))
        assertNull(Privacy.typingRefusal(null))
    }

    @Test fun lockWording() {
        assertEquals("Safety Lock: this will tap 'Send'. Say Confirm to proceed, or Cancel to stop.",
            Lock.holdMessage(Lock.describe(ActionPlan(Actions.CLICK, "1"), UIElement("1", "Send", "Button"))))
    }
}
