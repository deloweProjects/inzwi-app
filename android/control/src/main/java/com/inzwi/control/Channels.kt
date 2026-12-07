package com.inzwi.control

/**
 * Which hands to use, as ordered channels (port of windows/src/control/channels.py).
 * Android has no MCP servers or keyboard shortcuts in the Windows sense: the tree comes first,
 * then system keys, then apps and links, then vision.
 */
enum class Channel(val about: String) {
    TREE("the accessibility tree: tap, type and scroll elements by id"),
    SYSTEM("system keys: back, home, recent apps, notifications, copy and paste"),
    APPS("apps and links: open an app, open a web page"),
    VISION("vision: wait for the screen, or look at it with the camera model"),
}

val ONLINE_ORDER = listOf(Channel.TREE, Channel.SYSTEM, Channel.APPS, Channel.VISION)

fun priorityRules(order: List<Channel> = ONLINE_ORDER): String =
    "CONTROL PRIORITY (best first): " + order.mapIndexed { i, c -> "${i + 1}. ${c.about}" }.joinToString("; ") +
        ". Use a later channel only when an earlier one can't do the job."
