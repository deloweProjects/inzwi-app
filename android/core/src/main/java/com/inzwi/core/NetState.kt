package com.inzwi.core

import java.util.concurrent.CopyOnWriteArrayList

/**
 * Online / offline state, shared by every module (port of windows/src/core/netstate.py).
 *
 * The AI gateway is "down" when the network is gone, a request failed with a connection error,
 * or the credit ran out. Modules ask [NetState.aiDown]; the providers module reports failures and
 * successes; the app layer reports network changes from Android's ConnectivityManager.
 */
object NetState {
    enum class Reason { NONE, NO_NETWORK, UNREACHABLE, NO_CREDIT }

    @Volatile var reason: Reason = Reason.NONE
        private set

    val aiDown: Boolean get() = reason != Reason.NONE

    private val listeners = CopyOnWriteArrayList<(Boolean, Reason) -> Unit>()

    /** Called with (down, reason) whenever the state changes. */
    fun listen(listener: (Boolean, Reason) -> Unit) { listeners += listener }

    fun markDown(why: Reason) = set(why)
    fun markUp() = set(Reason.NONE)

    fun networkChanged(available: Boolean) {
        if (!available) set(Reason.NO_NETWORK)
        else if (reason == Reason.NO_NETWORK) set(Reason.NONE)
    }

    @Synchronized
    private fun set(value: Reason) {
        if (value == reason) return
        val wasDown = aiDown
        reason = value
        if (wasDown != aiDown || value != Reason.NONE) listeners.forEach { runCatching { it(aiDown, value) } }
    }

    /** For tests. */
    fun reset() { reason = Reason.NONE; listeners.clear() }
}
