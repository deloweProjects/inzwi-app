package com.inzwi.speech

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.NetState
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.sqrt

/**
 * Hearing: the microphone and speech-to-text (Android twin of windows/src/speech/capture.py + protocols).
 *
 * Per language, like Windows:
 * - English: Android's recognizer (on-device when the phone has it), then the online model.
 * - Shona / Ndebele: the online model ([onlineStt], CAIMEx languages-lab by default) first, because
 *   phones rarely recognise them; then Android's recognizer with that language, if any.
 *
 * [listen] blocks the calling thread (never the main thread) and returns the text, or "" for silence.
 */
class Ears(
    private val context: Context,
    private val onlineStt: ((ByteArray, LanguageMode) -> String)? = null,
) {
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var recognizer: SpeechRecognizer? = null
    @Volatile private var stopFlag = false

    fun listen(language: LanguageMode, maxSeconds: Double = 12.0): String {
        stopFlag = false
        val canOnline = onlineStt != null && !NetState.aiDown
        return if (language == LanguageMode.EN || !canOnline) {
            val heard = recognize(language, maxSeconds)
            if (heard != null) heard else if (canOnline) online(language, maxSeconds) else ""
        } else {
            online(language, maxSeconds).ifBlank { recognize(language, maxSeconds).orEmpty() }
        }
    }

    /** Stop listening now (the user let go of the button, or said stop). */
    fun stop() {
        stopFlag = true
        main.post { runCatching { recognizer?.stopListening() } }
    }

    private fun online(language: LanguageMode, maxSeconds: Double): String {
        val wav = record(maxSeconds) ?: return ""
        return try { onlineStt?.invoke(wav, language).orEmpty() } catch (e: Exception) {
            Log.w(TAG, "online speech-to-text failed: ${e.message}"); ""
        }
    }

    // ------------------------------------------------------------------ Android's recognizer
    /** Text, "" for silence, or null when no recogniser can take this language. */
    private fun recognize(language: LanguageMode, maxSeconds: Double): String? {
        if (!SpeechRecognizer.isRecognitionAvailable(context)) return null
        val result = AtomicReference<String?>(null)
        val done = CountDownLatch(1)
        main.post {
            val r = SpeechRecognizer.createSpeechRecognizer(context)
            recognizer = r
            r.setRecognitionListener(object : RecognitionListener {
                override fun onResults(results: Bundle?) {
                    result.set(results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty())
                    done.countDown()
                }
                override fun onError(error: Int) {
                    result.set(if (error == SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED ||
                        error == SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE) null else "")
                    done.countDown()
                }
                override fun onReadyForSpeech(params: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onPartialResults(partialResults: Bundle?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, TAGS.getValue(language))
                .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, language == LanguageMode.EN && NetState.aiDown)
                .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1500L)
            r.startListening(intent)
        }
        done.await((maxSeconds + 6).toLong(), TimeUnit.SECONDS)
        main.post { runCatching { recognizer?.destroy() }; recognizer = null }
        return result.get()
    }

    // ------------------------------------------------------------------ raw recording (online STT)
    /** 16 kHz mono WAV until 1.2 s of silence after speech, [maxSeconds], or [stop]. Null on no mic. */
    @SuppressLint("MissingPermission")
    fun record(maxSeconds: Double): ByteArray? {
        val minBuf = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuf <= 0) return null
        val rec = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, maxOf(minBuf, RATE))
        } catch (e: Exception) { return null }
        if (rec.state != AudioRecord.STATE_INITIALIZED) { rec.release(); return null }
        val pcm = ByteArrayOutputStream()
        val buf = ShortArray(RATE / 10) // 100 ms
        var heardSpeech = false
        var silentMs = 0
        var totalMs = 0
        rec.startRecording()
        try {
            while (!stopFlag && totalMs < maxSeconds * 1000) {
                val n = rec.read(buf, 0, buf.size)
                if (n <= 0) break
                val bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
                var sum = 0.0
                for (i in 0 until n) { bb.putShort(buf[i]); sum += buf[i] * buf[i].toDouble() }
                pcm.write(bb.array())
                val rms = sqrt(sum / n)
                totalMs += 100
                if (rms > SPEECH_RMS) { heardSpeech = true; silentMs = 0 } else silentMs += 100
                if (heardSpeech && silentMs >= END_SILENCE_MS) break
                if (!heardSpeech && totalMs >= NO_SPEECH_MS) break
            }
        } finally {
            runCatching { rec.stop() }
            rec.release()
        }
        if (!heardSpeech) return null
        return Wav.fromPcm16(pcm.toByteArray(), RATE)
    }

    companion object {
        private const val TAG = "inzwi.ears"
        const val RATE = 16000
        const val SPEECH_RMS = 900.0
        const val END_SILENCE_MS = 1200
        const val NO_SPEECH_MS = 6000
        val TAGS = mapOf(LanguageMode.EN to "en-ZA", LanguageMode.SN to "sn-ZW", LanguageMode.ND to "zu-ZA")
    }
}

/** WAV helpers. */
object Wav {
    fun fromPcm16(pcm: ByteArray, rate: Int): ByteArray {
        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray()); putInt(36 + pcm.size); put("WAVE".toByteArray())
            put("fmt ".toByteArray()); putInt(16); putShort(1); putShort(1); putInt(rate); putInt(rate * 2)
            putShort(2); putShort(16)
            put("data".toByteArray()); putInt(pcm.size)
        }
        return header.array() + pcm
    }

    /** Seconds of audio in a 16-bit mono WAV (0.0 if unreadable). */
    fun seconds(wav: ByteArray): Double {
        if (wav.size < 44) return 0.0
        val bb = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        val rate = bb.getInt(24)
        val channels = bb.getShort(22).toInt().coerceAtLeast(1)
        if (rate <= 0) return 0.0
        return (wav.size - 44) / (rate * 2.0 * channels)
    }
}
