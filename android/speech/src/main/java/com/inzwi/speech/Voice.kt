package com.inzwi.speech

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.media.ToneGenerator
import android.os.Build
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.NetState
import com.inzwi.core.Speaker
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Talking (the Android twin of windows/src/speech/voice.py + protocols).
 *
 * Each language goes to a voice that speaks it, never an English voice reading Shona:
 * - English: Android's on-device voice (fast, offline).
 * - Shona / Ndebele: the online native voice ([onlineTts], CAIMEx languages-lab by default) first,
 *   then an on-device voice for that language if the phone has one (Ndebele may use isiZulu),
 *   then the English version of the sentence ([englishFallback]) if the caller has one.
 *
 * [speak] blocks until the sentence has been said (or [stop] is called), so the talker can queue.
 */
class Voice(
    private val context: Context,
    private val onlineTts: ((String, LanguageMode) -> ByteArray)? = null,
) : Speaker {
    private var tts: TextToSpeech? = null
    @Volatile private var ready = false
    @Volatile private var player: MediaPlayer? = null
    @Volatile private var latch: CountDownLatch? = null
    @Volatile override var isSpeaking = false
        private set
    private val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val tones = runCatching { ToneGenerator(AudioManager.STREAM_MUSIC, 70) }.getOrNull()
    /** Called with true when Inzwi starts talking and false when it stops (barge-in, echo checks). */
    @Volatile var onSpeaking: ((Boolean) -> Unit)? = null

    init {
        tts = TextToSpeech(context.applicationContext) { status ->
            ready = status == TextToSpeech.SUCCESS
            if (!ready) Log.w(TAG, "on-device text-to-speech failed to start")
            tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(id: String?) {}
                override fun onDone(id: String?) { latch?.countDown() }
                @Deprecated("Deprecated in Java")
                override fun onError(id: String?) { latch?.countDown() }
            })
        }
    }

    /** The on-device locale for a language, or null when the phone has no voice for it. */
    fun localLocale(language: LanguageMode): Locale? {
        val engine = tts ?: return null
        if (!ready) return null
        for (loc in LOCALES.getValue(language)) {
            val r = engine.isLanguageAvailable(loc)
            if (r >= TextToSpeech.LANG_AVAILABLE) return loc
        }
        return null
    }

    override fun speak(text: String, language: LanguageMode, englishFallback: String?) {
        val t = text.trim()
        if (t.isEmpty()) return
        stop()
        isSpeaking = true
        onSpeaking?.invoke(true)
        val focus = requestFocus()
        try {
            when {
                language == LanguageMode.EN -> local(t, LanguageMode.EN) || online(t, language)
                else -> online(t, language) || local(t, language) ||
                    (englishFallback != null && local(englishFallback, LanguageMode.EN)) ||
                    // Nothing can say it in its own language: say it rather than stay silent.
                    local(t, LanguageMode.EN).also { Log.w(TAG, "no ${language.spokenName} voice; read with the English voice") }
            }
        } finally {
            abandonFocus(focus)
            isSpeaking = false
            onSpeaking?.invoke(false)
        }
    }

    private fun local(text: String, language: LanguageMode): Boolean {
        val engine = tts ?: return false
        val loc = localLocale(language) ?: return false
        engine.language = loc
        val l = CountDownLatch(1).also { latch = it }
        val id = UUID.randomUUID().toString()
        if (engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, id) != TextToSpeech.SUCCESS) return false
        l.await(60, TimeUnit.SECONDS)
        return true
    }

    private fun online(text: String, language: LanguageMode): Boolean {
        val fn = onlineTts ?: return false
        if (NetState.aiDown) return false
        val mp3 = try { fn(text, language) } catch (e: Exception) {
            Log.w(TAG, "online voice failed: ${e.message}"); return false
        }
        return play(mp3)
    }

    /** Play MP3 bytes and wait for the end. */
    fun play(mp3: ByteArray): Boolean {
        if (mp3.isEmpty()) return false
        val file = File.createTempFile("inzwi", ".mp3", context.cacheDir)
        return try {
            file.writeBytes(mp3)
            val l = CountDownLatch(1).also { latch = it }
            val mp = MediaPlayer()
            player = mp
            mp.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            mp.setDataSource(file.absolutePath)
            mp.setOnCompletionListener { l.countDown() }
            mp.setOnErrorListener { _, _, _ -> l.countDown(); true }
            mp.prepare()
            mp.start()
            l.await(120, TimeUnit.SECONDS)
            true
        } catch (e: Exception) {
            Log.w(TAG, "playback failed: ${e.message}")
            false
        } finally {
            runCatching { player?.release() }
            player = null
            file.delete()
        }
    }

    override fun stop() {
        runCatching { tts?.stop() }
        runCatching { player?.stop() }
        latch?.countDown()
    }

    /** Earcons: short tones so the user knows what is happening without words. */
    override fun chime(kind: String) {
        val tone = when (kind) {
            "listen" -> ToneGenerator.TONE_PROP_BEEP
            "warning" -> ToneGenerator.TONE_PROP_NACK
            "ok" -> ToneGenerator.TONE_PROP_ACK
            "startup" -> ToneGenerator.TONE_PROP_BEEP2
            else -> ToneGenerator.TONE_PROP_BEEP
        }
        runCatching { tones?.startTone(tone, 150) }
    }

    // Duck other audio (music, TalkBack's own speech stream) while Inzwi talks.
    private fun requestFocus(): Any? = if (Build.VERSION.SDK_INT >= 26) {
        val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).build()).build()
        audio.requestAudioFocus(req); req
    } else null

    private fun abandonFocus(req: Any?) {
        if (Build.VERSION.SDK_INT >= 26 && req is AudioFocusRequest) audio.abandonAudioFocusRequest(req)
    }

    fun shutdown() { stop(); tts?.shutdown(); tones?.release() }

    companion object {
        private const val TAG = "inzwi.voice"
        /** On-device voices per language, best first. Ndebele is close to isiZulu. */
        val LOCALES: Map<LanguageMode, List<Locale>> = mapOf(
            LanguageMode.EN to listOf(Locale("en", "ZA"), Locale.UK, Locale.US, Locale.ENGLISH),
            LanguageMode.SN to listOf(Locale("sn", "ZW"), Locale("sn")),
            LanguageMode.ND to listOf(Locale("nd", "ZW"), Locale("nr", "ZA"), Locale("zu", "ZA"), Locale("zu")),
        )
    }
}
