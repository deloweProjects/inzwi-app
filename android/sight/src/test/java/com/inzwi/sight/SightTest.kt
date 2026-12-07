package com.inzwi.sight

import com.inzwi.core.NetState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class SightTest {
    @Test fun colourNames() {
        assertEquals("red", Offline.colourName(220, 30, 30))
        assertEquals("white", Offline.colourName(250, 250, 248))
        assertEquals("black", Offline.colourName(10, 12, 9))
        assertEquals("blue", Offline.colourName(30, 60, 210))
    }

    @Test fun noCameraIsSaidPlainly() {
        val s = Sight(camera = { null })
        val seen = s.look("describe", Sight.Source.CAMERA)
        assertFalse(seen.ok)
    }

    @Test fun describingNeedsTheInternet() {
        NetState.reset()
        NetState.markDown(NetState.Reason.NO_NETWORK)
        val s = Sight(camera = { ByteArray(10) }, vision = { _, _ -> "a cup" })
        assertFalse(s.look("describe", Sight.Source.CAMERA).ok)
        NetState.reset()
        assertEquals("a cup", s.look("describe", Sight.Source.CAMERA).say)
    }
}
