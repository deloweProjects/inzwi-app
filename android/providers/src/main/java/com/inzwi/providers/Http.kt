package com.inzwi.providers

import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

/** An HTTP error from a provider, with its status code and body (the key is never in it). */
class ProviderError(val status: Int, val body: String) : IOException("HTTP $status: ${body.take(300)}")

/**
 * The tiny OpenAI-compatible transport (no SDK on Android). Every provider speaks this API, so
 * switching is a base URL, a key and a model name. Swappable in tests via [Http.transport].
 */
fun interface Transport {
    fun send(method: String, url: String, headers: Map<String, String>, body: ByteArray?, timeoutMs: Int): Pair<Int, ByteArray>
}

object Http {
    @Volatile var transport: Transport = Transport { method, url, headers, body, timeoutMs ->
        val conn = URL(url).openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 8000
            conn.readTimeout = timeoutMs
            headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
            if (body != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(body) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            code to (stream?.use { it.readBytes() } ?: ByteArray(0))
        } finally {
            conn.disconnect()
        }
    }

    private fun auth(key: String) = if (key.isBlank()) emptyMap() else mapOf("Authorization" to "Bearer $key")

    fun postJson(route: Route, path: String, json: JSONObject, timeoutMs: Int = 60_000): JSONObject {
        val bytes = postRaw(route, path, json, timeoutMs)
        return JSONObject(String(bytes, Charsets.UTF_8))
    }

    fun postRaw(route: Route, path: String, json: JSONObject, timeoutMs: Int = 60_000): ByteArray {
        val headers = auth(route.apiKey) + ("Content-Type" to "application/json")
        val (code, bytes) = transport.send("POST", route.baseUrl.trimEnd('/') + path, headers,
            json.toString().toByteArray(Charsets.UTF_8), timeoutMs)
        if (code !in 200..299) throw ProviderError(code, String(bytes, Charsets.UTF_8))
        return bytes
    }

    fun get(route: Route, path: String, timeoutMs: Int = 4000): JSONObject {
        val (code, bytes) = transport.send("GET", route.baseUrl.trimEnd('/') + path, auth(route.apiKey), null, timeoutMs)
        if (code !in 200..299) throw ProviderError(code, String(bytes, Charsets.UTF_8))
        return JSONObject(String(bytes, Charsets.UTF_8))
    }

    /** multipart/form-data upload (speech-to-text). */
    fun postMultipart(route: Route, path: String, fields: Map<String, String>, fileField: String,
                      fileName: String, fileType: String, file: ByteArray, timeoutMs: Int = 60_000): JSONObject {
        val boundary = "inzwi" + UUID.randomUUID().toString().replace("-", "")
        val out = ByteArrayOutputStream()
        fun line(s: String) = out.write((s + "\r\n").toByteArray(Charsets.UTF_8))
        for ((k, v) in fields) {
            line("--$boundary"); line("Content-Disposition: form-data; name=\"$k\""); line(""); line(v)
        }
        line("--$boundary")
        line("Content-Disposition: form-data; name=\"$fileField\"; filename=\"$fileName\"")
        line("Content-Type: $fileType"); line("")
        out.write(file); line("")
        line("--$boundary--")
        val headers = auth(route.apiKey) + ("Content-Type" to "multipart/form-data; boundary=$boundary")
        val (code, bytes) = transport.send("POST", route.baseUrl.trimEnd('/') + path, headers, out.toByteArray(), timeoutMs)
        if (code !in 200..299) throw ProviderError(code, String(bytes, Charsets.UTF_8))
        return JSONObject(String(bytes, Charsets.UTF_8))
    }
}
