package com.inzwi.speech

import org.junit.Assert.assertEquals
import org.junit.Test

class WavTest {
    @Test fun headerAndDuration() {
        val wav = Wav.fromPcm16(ByteArray(32000), 16000)
        assertEquals(44 + 32000, wav.size)
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals(1.0, Wav.seconds(wav), 1e-9)
        assertEquals(0.0, Wav.seconds(ByteArray(3)), 1e-9)
    }
}
