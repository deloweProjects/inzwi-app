package com.inzwi.app

import android.content.Context
import android.graphics.Bitmap
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.view.Display
import com.inzwi.actions.InzwiAccessibilityService
import com.inzwi.core.KeyValueStore
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** Settings saved in SharedPreferences (core only knows KeyValueStore). */
class PrefsStore(context: Context) : KeyValueStore {
    private val prefs = context.getSharedPreferences("inzwi", Context.MODE_PRIVATE)
    override fun get(key: String): String? = prefs.getString(key, null)
    override fun put(key: String, value: String?) {
        prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply()
    }
}

/** The screen as JPEG through the accessibility service (Android 11+), for sight's "look at the screen". */
object Screenshots {
    private val pool = Executors.newSingleThreadExecutor()

    fun jpeg(): ByteArray? {
        if (Build.VERSION.SDK_INT < 30) return null
        val svc = InzwiAccessibilityService.instance ?: return null
        val out = AtomicReference<ByteArray?>(null)
        val done = CountDownLatch(1)
        svc.takeScreenshot(Display.DEFAULT_DISPLAY, pool, object : android.accessibilityservice.AccessibilityService.TakeScreenshotCallback {
            override fun onSuccess(result: android.accessibilityservice.AccessibilityService.ScreenshotResult) {
                runCatching {
                    val hw = Bitmap.wrapHardwareBuffer(result.hardwareBuffer, result.colorSpace)
                    val soft = hw?.copy(Bitmap.Config.ARGB_8888, false)
                    result.hardwareBuffer.close()
                    val bytes = ByteArrayOutputStream()
                    soft?.compress(Bitmap.CompressFormat.JPEG, 80, bytes)
                    out.set(bytes.toByteArray().takeIf { it.isNotEmpty() })
                }
                done.countDown()
            }
            override fun onFailure(errorCode: Int) { done.countDown() }
        })
        done.await(5, TimeUnit.SECONDS)
        return out.get()
    }
}

/** Tells NetState when the phone gains or loses the internet. */
fun watchNetwork(context: Context, changed: (Boolean) -> Unit) {
    val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    changed(cm.activeNetwork != null)
    cm.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = changed(true)
        override fun onLost(network: Network) = changed(false)
    })
}
