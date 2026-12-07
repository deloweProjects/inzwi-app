package com.inzwi.brain

import com.inzwi.core.LanguageMode
import com.inzwi.core.Speaker
import com.inzwi.language.Waiting
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * The talking part of the brain (port of windows/src/brain/talker.py): one queue, one thread, so
 * sentences never talk over each other. While a long task runs it says "Still working on it" in
 * the user's language when things go quiet, so the user never wonders whether anything happens.
 */
class Talker(
    private val speaker: Speaker,
    private val language: () -> LanguageMode = { LanguageMode.EN },
    private val heartbeatMs: Long = HEARTBEAT_MS,
) {
    private data class Line(val text: String, val language: LanguageMode, val english: String?)

    private val queue = LinkedBlockingQueue<Line>()
    @Volatile private var working = false
    @Volatile private var task = ""
    @Volatile private var lastSound = System.currentTimeMillis()
    @Volatile private var waits = 0
    @Volatile private var closed = false
    private val said = ArrayDeque<String>()

    private val thread = Thread({ loop() }, "inzwi-talker").apply { isDaemon = true; start() }

    /** Queue a sentence. [english] is spoken if no voice can say [text] in its own language. */
    fun say(text: String, lang: LanguageMode? = null, english: String? = null) {
        if (text.isBlank()) return
        queue.put(Line(text.trim(), lang ?: language(), english))
    }

    /** Say it now, cutting off whatever was being said. */
    fun speakNow(text: String, lang: LanguageMode? = null, english: String? = null) {
        cancel()
        say(text, lang, english)
    }

    fun working(on: Boolean, taskName: String = "") {
        working = on
        task = taskName
        waits = 0
        lastSound = System.currentTimeMillis()
    }

    fun cancel() {
        queue.clear()
        speaker.stop()
    }

    val idle: Boolean get() = queue.isEmpty() && !speaker.isSpeaking

    /** Did Inzwi just say this? (echo checks) */
    fun wasSaid(text: String): Boolean = synchronized(said) { said.any { it.equals(text.trim(), true) } }
    fun lastSaid(): String = synchronized(said) { said.lastOrNull().orEmpty() }

    /** Wait until everything queued has been said (at most [timeoutMs]). */
    fun drain(timeoutMs: Long = 30_000) {
        val end = System.currentTimeMillis() + timeoutMs
        while (!idle && System.currentTimeMillis() < end) Thread.sleep(50)
    }

    fun close() { closed = true; cancel(); thread.interrupt() }

    private fun loop() {
        while (!closed) {
            val line = try { queue.poll(250, TimeUnit.MILLISECONDS) } catch (e: InterruptedException) { return }
            if (line != null) {
                speaker.speak(line.text, line.language, line.english)
                synchronized(said) { said.addLast(line.text); while (said.size > 10) said.removeFirst() }
                lastSound = System.currentTimeMillis()
            } else if (working && System.currentTimeMillis() - lastSound > heartbeatMs) {
                waits++
                speaker.speak(Waiting.stillWorking(language(), waits, task), language(), null)
                lastSound = System.currentTimeMillis()
            }
        }
    }

    companion object { const val HEARTBEAT_MS = 7000L }
}
