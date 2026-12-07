package com.inzwi.actions

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import com.inzwi.core.Log
import com.inzwi.core.Text

/** An installed app Inzwi can open. */
data class AppInfo(val label: String, val packageName: String)

/**
 * Launching apps, web pages and system settings (the Android twin of windows/src/actions/desktop.py).
 * Apps are found by their spoken name with fuzzy matching, plus common aliases.
 */
class Apps(private val context: Context) {
    @Volatile private var cache: List<AppInfo>? = null

    /** Every launchable app, sorted by name. */
    fun installed(refresh: Boolean = false): List<AppInfo> {
        cache?.takeIf { !refresh }?.let { return it }
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val list = pm.queryIntentActivities(intent, 0)
            .map { AppInfo(it.loadLabel(pm).toString(), it.activityInfo.packageName) }
            .distinctBy { it.packageName }
            .sortedBy { it.label.lowercase() }
        cache = list
        return list
    }

    /** The app the user means by [spoken] ("whatsapp", "the camera", "my messages"), or null. */
    fun resolve(spoken: String): AppInfo? {
        val want = spoken.lowercase().trim().removePrefix("the ").removePrefix("my ").removeSuffix(" app").trim()
        if (want.isEmpty()) return null
        val apps = installed()
        ALIASES[want]?.let { pkgs -> apps.firstOrNull { it.packageName in pkgs }?.let { return it } }
        apps.firstOrNull { it.label.equals(want, true) }?.let { return it }
        apps.firstOrNull { it.label.lowercase().startsWith(want) }?.let { return it }
        val best = apps.maxByOrNull { Text.similarity(it.label.lowercase(), want) } ?: return null
        return best.takeIf { Text.similarity(it.label.lowercase(), want) >= 0.75 }
    }

    /** Opens the app. Returns its label, or null if no such app. */
    fun launch(spoken: String): String? {
        SETTINGS_PAGES[spoken.lowercase().trim()]?.let { action ->
            return if (start(Intent(action))) "Settings" else null
        }
        val app = resolve(spoken) ?: return null
        val intent = context.packageManager.getLaunchIntentForPackage(app.packageName) ?: return null
        return if (start(intent)) app.label else null
    }

    fun openUrl(url: String): Boolean {
        val u = if (url.startsWith("http://") || url.startsWith("https://")) url else "https://$url"
        return start(Intent(Intent.ACTION_VIEW, Uri.parse(u)))
    }

    fun openAccessibilitySettings(): Boolean = start(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))

    fun start(intent: Intent): Boolean = try {
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true
    } catch (e: ActivityNotFoundException) {
        Log.w("inzwi.apps", "no activity for $intent")
        false
    } catch (e: SecurityException) {
        Log.w("inzwi.apps", "not allowed: ${e.message}")
        false
    }

    companion object {
        /** Spoken names -> packages, best first. */
        val ALIASES: Map<String, List<String>> = mapOf(
            "chrome" to listOf("com.android.chrome"), "browser" to listOf("com.android.chrome", "org.mozilla.firefox"),
            "internet" to listOf("com.android.chrome"), "google" to listOf("com.google.android.googlequicksearchbox"),
            "whatsapp" to listOf("com.whatsapp", "com.whatsapp.w4b"), "gmail" to listOf("com.google.android.gm"),
            "email" to listOf("com.google.android.gm"), "mail" to listOf("com.google.android.gm"),
            "youtube" to listOf("com.google.android.youtube"), "maps" to listOf("com.google.android.apps.maps"),
            "phone" to listOf("com.google.android.dialer", "com.android.dialer", "com.samsung.android.dialer"),
            "dialer" to listOf("com.google.android.dialer", "com.android.dialer"),
            "messages" to listOf("com.google.android.apps.messaging", "com.samsung.android.messaging", "com.android.mms"),
            "sms" to listOf("com.google.android.apps.messaging", "com.android.mms"),
            "contacts" to listOf("com.google.android.contacts", "com.android.contacts", "com.samsung.android.contacts"),
            "camera" to listOf("com.google.android.GoogleCamera", "com.android.camera", "com.sec.android.app.camera"),
            "settings" to listOf("com.android.settings"), "calculator" to listOf("com.google.android.calculator", "com.android.calculator2"),
            "clock" to listOf("com.google.android.deskclock", "com.android.deskclock"),
            "files" to listOf("com.google.android.apps.nbu.files", "com.android.documentsui"),
            "play store" to listOf("com.android.vending"), "facebook" to listOf("com.facebook.katana", "com.facebook.lite"),
            "ecocash" to listOf("com.econet.ecocash"), "talkback" to listOf("com.google.android.marvin.talkback"),
        )

        val SETTINGS_PAGES: Map<String, String> = mapOf(
            "accessibility settings" to Settings.ACTION_ACCESSIBILITY_SETTINGS,
            "wifi settings" to Settings.ACTION_WIFI_SETTINGS, "wi-fi settings" to Settings.ACTION_WIFI_SETTINGS,
            "bluetooth settings" to Settings.ACTION_BLUETOOTH_SETTINGS,
            "sound settings" to Settings.ACTION_SOUND_SETTINGS, "display settings" to Settings.ACTION_DISPLAY_SETTINGS,
            "battery settings" to Intent.ACTION_POWER_USAGE_SUMMARY,
        )
    }
}
