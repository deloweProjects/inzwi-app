package com.inzwi.control.offline

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.BatteryManager

/** Device helpers that work with no internet: battery, volume, connection (Android twin of control/offline/system.py). */
class Device(private val context: Context) {
    data class Battery(val percent: Int, val charging: Boolean)

    enum class Connection { WIFI, MOBILE, OTHER, NONE }

    fun battery(): Battery? {
        val status = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return null
        val level = status.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = status.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        if (level < 0 || scale <= 0) return null
        val plugged = status.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
        val charging = plugged == BatteryManager.BATTERY_STATUS_CHARGING || plugged == BatteryManager.BATTERY_STATUS_FULL
        return Battery(level * 100 / scale, charging)
    }

    private val audio get() = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    fun volume(up: Boolean) {
        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC,
            if (up) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI)
    }

    /** Toggles mute on media. Returns true when now muted. */
    fun toggleMute(): Boolean {
        val muted = audio.isStreamMute(AudioManager.STREAM_MUSIC)
        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC,
            if (muted) AudioManager.ADJUST_UNMUTE else AudioManager.ADJUST_MUTE, 0)
        return !muted
    }

    fun connection(): Connection {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return Connection.NONE
        if (!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) return Connection.NONE
        return when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> Connection.WIFI
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> Connection.MOBILE
            else -> Connection.OTHER
        }
    }
}
