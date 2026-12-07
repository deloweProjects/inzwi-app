package com.inzwi.language

import com.inzwi.core.LanguageMode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LanguageTest {
    @Test fun detectsTheLanguageActuallySpoken() {
        assertEquals(LanguageMode.EN, Detect.detect("open WhatsApp please", LanguageMode.SN))
        assertEquals(LanguageMode.SN, Detect.detect("ndiri kuda kuopen Chrome"))
        assertEquals(LanguageMode.ND, Detect.detect("ngicela uvule i-WhatsApp"))
        assertEquals(LanguageMode.SN, Detect.detect("WhatsApp", LanguageMode.SN))
    }

    @Test fun englishPassesThroughWithoutTranslation() {
        var calls = 0
        val i = Interpreter({ _, _, _, _ -> calls++; "x" })
        val heard = i.toBrain("what time is it", LanguageMode.SN)
        assertEquals("what time is it", heard.english)
        assertFalse(heard.translated)
        assertEquals(0, calls)
    }

    @Test fun shonaIsTranslatedAndCached() {
        var calls = 0
        val i = Interpreter({ _, src, tgt, _ -> calls++; if (tgt == "en") "open chrome" else "ndavhura chrome ($src)" })
        val a = i.toBrain("ndapota vhura chrome", LanguageMode.EN)
        val b = i.toBrain("ndapota vhura chrome", LanguageMode.EN)
        assertTrue(a.translated)
        assertEquals("open chrome", b.english)
        assertEquals(LanguageMode.SN, a.spoken)
        assertEquals(1, calls)
        assertEquals("ndavhura chrome (en)", i.toUser("Chrome is open", LanguageMode.SN))
    }

    @Test fun failedTranslationKeepsTheWords() {
        val i = Interpreter({ _, _, _, _ -> throw RuntimeException("offline") })
        val heard = i.toBrain("ndapota vhura chrome", LanguageMode.EN)
        assertTrue(heard.failed)
        assertEquals("ndapota vhura chrome", heard.english)
    }

    @Test fun everyPhraseHasAllThreeLanguages() {
        for ((id, table) in OfflineCommands.PHRASES) {
            for (lang in LanguageMode.entries) assertTrue("$id missing $lang", !table[lang].isNullOrBlank())
        }
        assertEquals("It's 10:30.", OfflineCommands.say("time", LanguageMode.EN, "time" to "10:30"))
    }

    @Test fun stillWorkingRotates() {
        assertEquals("Still working on opening Gmail.", Waiting.stillWorking(LanguageMode.EN, 1, "opening Gmail"))
        assertEquals("Ndichiri kuzviita.", Waiting.stillWorking(LanguageMode.SN, 1, "x"))
        assertEquals("Ndichiri kuzviita.", Waiting.stillWorking(LanguageMode.SN, 5))
    }
}

class CreditWordsTest {
    @org.junit.Test fun accountCommands() {
        org.junit.Assert.assertEquals("topup", CreditWords.match("top up my balance with 2 dollars"))
        org.junit.Assert.assertEquals("balance", CreditWords.match("how much credit do I have left"))
        org.junit.Assert.assertEquals("setup", CreditWords.match("set up Inzwi"))
        org.junit.Assert.assertEquals("topup", CreditWords.match("ndoda kuisa mari"))
        org.junit.Assert.assertEquals(null, CreditWords.match("open WhatsApp"))
        org.junit.Assert.assertTrue(SetupPhrases.say("topup_sent", com.inzwi.core.LanguageMode.ND, "wallet" to "EcoCash").contains("EcoCash"))
    }
}
