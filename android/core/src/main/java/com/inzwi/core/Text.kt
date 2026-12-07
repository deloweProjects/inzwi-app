package com.inzwi.core

/** Small text helpers several modules share. */
object Text {
    /** Ratcliff/Obershelp ratio, the same number as Python's difflib.SequenceMatcher(None, a, b).ratio(). */
    fun similarity(a: String, b: String): Double {
        if (a.isEmpty() && b.isEmpty()) return 1.0
        return 2.0 * matches(a, b) / (a.length + b.length)
    }

    private fun matches(a: String, b: String): Int {
        if (a.isEmpty() || b.isEmpty()) return 0
        var bestI = 0
        var bestJ = 0
        var best = 0
        val prev = IntArray(b.length + 1)
        val cur = IntArray(b.length + 1)
        for (i in 1..a.length) {
            for (j in 1..b.length) {
                cur[j] = if (a[i - 1] == b[j - 1]) prev[j - 1] + 1 else 0
                if (cur[j] > best) { best = cur[j]; bestI = i; bestJ = j }
            }
            cur.copyInto(prev)
            cur.fill(0)
        }
        if (best == 0) return 0
        return best + matches(a.substring(0, bestI - best), b.substring(0, bestJ - best)) +
            matches(a.substring(bestI), b.substring(bestJ))
    }

    /** "  Hello,   WORLD! " -> "hello world" */
    fun squash(text: String?): String =
        (text ?: "").lowercase().replace('’', '\'').replace(Regex("[^\\w\\s'.-]"), " ").replace(Regex("\\s+"), " ").trim(' ', '.')
}
