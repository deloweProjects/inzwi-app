package com.inzwi.sight

import android.graphics.BitmapFactory
import com.inzwi.core.Log
import com.inzwi.core.NetState

/**
 * Inzwi's eyes: describe, read text, find, colour, light, from the camera, the screen or a photo.
 * The Android twin of windows/src/sight. Online (the vision model `providers` picks, injected as
 * [vision]) first; offline, colour and light still work on the phone.
 *
 * [camera] takes a photo; [screenshot] gives the screen as JPEG (the app wires the accessibility
 * service's screenshot, Android 11+). Both are injected so this module only needs `core`.
 */
class Sight(
    private val camera: () -> ByteArray?,
    private val screenshot: () -> ByteArray? = { null },
    private val vision: ((ByteArray, String) -> String)? = null,
) {
    enum class Source { CAMERA, SCREEN }

    data class Seen(val say: String, val ok: Boolean = true)

    /** The user's question about what's in front of them (or on screen). */
    fun look(task: String, source: Source, question: String = ""): Seen {
        val jpeg = (if (source == Source.CAMERA) camera() else screenshot())
            ?: return Seen(if (source == Source.CAMERA) "I couldn't use the camera. Is Inzwi allowed to use it?"
                           else "I couldn't take a picture of the screen.", ok = false)
        return when (task) {
            "light" -> Seen(Offline.light(jpeg))
            "colour", "color" -> if (canGoOnline()) online(jpeg, question.ifBlank { "What is the main colour of the thing in the middle?" }) ?: Seen(Offline.colour(jpeg)) else Seen(Offline.colour(jpeg))
            else -> {
                if (!canGoOnline()) return Seen("I need the internet to describe pictures. I can still tell you if the light is on, or the main colour.", ok = false)
                val q = question.ifBlank { QUESTIONS[task] ?: QUESTIONS.getValue("describe") }
                online(jpeg, q) ?: Seen("I couldn't make out the picture. Try holding the phone a little further away.", ok = false)
            }
        }
    }

    private fun canGoOnline() = vision != null && !NetState.aiDown

    private fun online(jpeg: ByteArray, question: String): Seen? = try {
        vision?.invoke(jpeg, question)?.takeIf { it.isNotBlank() }?.let { Seen(it) }
    } catch (e: Exception) {
        Log.w("inzwi.sight", "vision failed: ${e.message}"); null
    }

    companion object {
        val QUESTIONS = mapOf(
            "describe" to "What is in front of me? The most useful thing first.",
            "read_text" to "Read the text in this picture exactly, in reading order. If it is long, read the first part and say how much is left.",
            "find" to "Is the thing I'm looking for in this picture? Where is it, in terms of left, right, near or far?",
        )
    }
}

/** On-phone picture checks that need no internet. */
object Offline {
    /** "It's bright." / "It's dark." from the mean brightness. */
    fun light(jpeg: ByteArray): String {
        val l = luminance(jpeg) ?: return "I couldn't read the picture."
        return when {
            l < 40 -> "It's dark. The light seems to be off."
            l < 90 -> "It's quite dim."
            l < 170 -> "There's light. It's reasonably bright."
            else -> "It's bright. The light is on."
        }
    }

    fun colour(jpeg: ByteArray): String {
        val rgb = centreColour(jpeg) ?: return "I couldn't read the picture."
        return "It looks ${colourName(rgb[0], rgb[1], rgb[2])}."
    }

    private fun decodeSmall(jpeg: ByteArray) = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size,
        BitmapFactory.Options().apply { inSampleSize = 16 })

    fun luminance(jpeg: ByteArray): Double? {
        val bmp = decodeSmall(jpeg) ?: return null
        var sum = 0.0
        for (y in 0 until bmp.height) for (x in 0 until bmp.width) {
            val p = bmp.getPixel(x, y)
            sum += 0.299 * ((p shr 16) and 255) + 0.587 * ((p shr 8) and 255) + 0.114 * (p and 255)
        }
        return sum / (bmp.width * bmp.height)
    }

    private fun centreColour(jpeg: ByteArray): IntArray? {
        val bmp = decodeSmall(jpeg) ?: return null
        val x0 = bmp.width / 3; val y0 = bmp.height / 3
        var r = 0L; var g = 0L; var b = 0L; var n = 0
        for (y in y0 until bmp.height - y0) for (x in x0 until bmp.width - x0) {
            val p = bmp.getPixel(x, y)
            r += (p shr 16) and 255; g += (p shr 8) and 255; b += p and 255; n++
        }
        if (n == 0) return null
        return intArrayOf((r / n).toInt(), (g / n).toInt(), (b / n).toInt())
    }

    /** A plain colour name for an RGB value. */
    fun colourName(r: Int, g: Int, b: Int): String {
        val max = maxOf(r, g, b); val min = minOf(r, g, b)
        val light = (max + min) / 2
        if (max - min < 25) return when { light < 50 -> "black"; light < 110 -> "dark grey"; light < 190 -> "grey"; else -> "white" }
        val hue = when (max) {
            r -> (60.0 * (g - b) / (max - min) + 360) % 360
            g -> 60.0 * (b - r) / (max - min) + 120
            else -> 60.0 * (r - g) / (max - min) + 240
        }
        val name = when {
            hue < 15 || hue >= 345 -> "red"
            hue < 40 -> if (light < 110) "brown" else "orange"
            hue < 70 -> "yellow"
            hue < 160 -> "green"
            hue < 200 -> "turquoise"
            hue < 260 -> "blue"
            hue < 300 -> "purple"
            else -> "pink"
        }
        return if (light < 70) "dark $name" else if (light > 200) "light $name" else name
    }
}
