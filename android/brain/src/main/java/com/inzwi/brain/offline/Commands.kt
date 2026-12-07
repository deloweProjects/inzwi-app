package com.inzwi.brain.offline

import com.inzwi.actions.Apps
import com.inzwi.actions.Executor
import com.inzwi.control.offline.Device
import com.inzwi.control.offline.access.AccessCommand
import com.inzwi.control.offline.access.Grammar
import com.inzwi.control.offline.access.Modes
import com.inzwi.control.offline.access.Navigator
import com.inzwi.control.offline.access.ProfileState
import com.inzwi.control.offline.access.Profiles
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.LanguageMode
import com.inzwi.core.LanguageMode.EN
import com.inzwi.core.LanguageMode.ND
import com.inzwi.core.LanguageMode.SN
import com.inzwi.core.Text
import com.inzwi.language.OfflineCommands
import com.inzwi.providers.ProviderProfile
import com.inzwi.providers.Task
import com.inzwi.screen.Describe
import com.inzwi.screen.ScreenReader
import com.inzwi.sight.Sight
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * Deterministic commands: instant, never wrong, work offline and online
 * (port of windows/src/brain/offline/commands.py, for a phone).
 *
 *     val cmd = Commands.match(text, language, aiDown, numbersShowing)   // null -> intents / the agent
 *     val res = Commands.run(cmd, ctx)
 *
 * [text] is English when the interpreter translated it; offline, raw Shona / Ndebele is matched
 * against closed phrase tables with fuzzy matching. Fixed replies come back in the user's language
 * ([CommandResult.replyLanguage] set); replies with screen content are English (null) so the
 * interpreter may translate them online.
 */
data class Command(val kind: String, val args: Map<String, Any?> = emptyMap(), val language: LanguageMode = EN)

data class CommandResult(
    val reply: String,
    val pending: ActionPlan? = null,            // held by the Safety Lock
    val newLanguage: LanguageMode? = null,
    val replyLanguage: LanguageMode? = null,    // null = English (may be translated); set = speak as is
    val handled: Boolean = true,
    val english: String? = null,                // English version of a fixed reply (voice fallback)
)

class CommandContext(
    val reader: ScreenReader,
    val executor: Executor,
    val navigator: Navigator,
    val device: Device,
    val apps: Apps,
    val profiles: ProfileState,
    val language: LanguageMode,
    val lastReply: String = "",
    val sight: Sight? = null,
    val models: ProviderProfile? = null,
    val stop: () -> Unit = {},
)

object Commands {
    private const val POLITE = "please|inzwi|hey inzwi|okay|ok|can you|could you|would you|i want to|i'd like to|i want you to"

    fun normalize(text: String?): String {
        var t = Text.squash(text)
        repeat(2) {
            t = t.replace(Regex("^(?:$POLITE)\\s+"), "")
            t = t.replace(Regex("\\s+(?:please|for me|now|thanks|thank you)$"), "")
        }
        return t.trim()
    }

    private val KEYS = "back|home|recents|recent apps|notifications|quick settings|power|lock|screenshot"

    private val EN_PATTERNS: List<Pair<String, String>> = listOf(
        "sight_light" to "(?:is|are) the lights? on|is it (?:dark|bright)(?: in here)?|how (?:bright|dark) is it(?: in here)?",
        "sight_colour" to "(?:what|which) colou?r is (?:this|it|that)(?: \\w+)?",
        "sight_read" to "read (?:this|it|that) (?:with|using) the camera|read (?:the |this )?(?:paper|letter|label|sign|page|document) (?:in front of me|i'm holding)|what does (?:this|the) (?:paper|letter|label|sign) say",
        "sight" to "what(?:'s| is) in front of me|what am i (?:looking at|holding)|look (?:through|with) the camera|use the camera|" +
            "what do you see|describe (?:what you see|the room|what's in front of me|my surroundings|where i am)|what(?:'s| is) around me|look around",
        "models_info" to "what models are you using|which (?:ai )?models? (?:are you using|do you use)|what ai are you using|(?:the |my |your )?model settings",
        "models_auto" to "let caimex (?:choose|decide|pick)(?: the models)?|use (?:the )?automatic models?|(?:go|switch) (?:back )?to automatic(?: models)?",
        "models_reset" to "reset (?:the |all |my )?models?(?: settings)?",
        "models_use" to "use (?<provider>caimex|open ?ai|open ?router|ollama) for (?<task>[a-z ]+?)(?: with (?:the )?(?:model )?(?<model>[\\w./:-]+))?",
        "stop" to "stop|stop talking|stop it|be quiet|quiet|shut up|silence|enough|that's enough|hush",
        "repeat" to "repeat|repeat that|repeat it|say (?:that|it) again|what did you say|come again|pardon|sorry what",
        "help" to "help|help me|what can you do|what can i say|what can i ask|list (?:the )?commands|commands",
        "confirm" to "confirm|confirm it",
        "cancel" to "cancel|cancel it",
        "time" to "(?:what's|what is) the time|what time is it|tell me the time|the time|time|current time",
        "date" to "(?:(?:what's|what is) (?:the |today's )?date|what day is (?:it|today)|today's date|the date|date|what's today)(?: today)?",
        "battery" to "battery|battery level|how much battery(?: is left| do i have)?|(?:what's|what is|check) (?:my |the )?battery(?: level)?|how's (?:my |the )?battery",
        "volume_up" to "(?:turn )?(?:the )?volume up|turn up the volume|louder|increase (?:the )?volume",
        "volume_down" to "(?:turn )?(?:the )?volume down|turn down the volume|quieter|softer|lower (?:the )?volume",
        "mute" to "mute|unmute|mute (?:the )?(?:sound|volume)",
        "wifi" to "wi-?fi|(?:am i|are we) (?:online|connected)|is (?:the )?(?:internet|wi-?fi) (?:on|working|connected)|check (?:the )?(?:wi-?fi|internet|connection)",
        "list_apps" to "what apps do i have|list (?:my |the )?apps|which apps are (?:there|installed)",
        "read_title" to "which app am i in|what app is this|what screen is this|(?:what's|what is) the title",
        "focused" to "(?:what's|what is) focused|what has focus|where is the focus|what am i on|what is selected",
        "read_screen" to "read (?:the |this |my )?(?:screen|page)|read (?:it )?(?:all|everything)|read out the (?:screen|page)",
        "list_buttons" to "(?:list|read|what are|tell me) (?:the |all )?(?:the )?buttons|what buttons are there|which buttons",
        "scroll" to "scroll (?<dir>up|down)(?: a bit| more)?",
        "press_key" to "(?:press|go|open|show) (?:the )?(?<key>$KEYS)(?: key| button)?",
        "open_app" to "(?:open|launch|start|run) (?:the |up |my )?(?<app>.+?)(?: app)?",
        "call" to "(?:call|phone|ring|dial) (?<who>.+)",
        "type" to "(?:type|write|enter the text|type in) (?<text>.+)",
        "click" to "(?:tap|click|tap on|click on|press|select|choose|open the link) (?:on )?(?:the )?(?<name>.+?)(?: button| link| tab| item| option)?",
    )
    private val EN_OFFLINE_ONLY: List<Pair<String, String>> = listOf(
        "read_screen" to "(?:what's|what is) on (?:the |my |this )?(?:screen|page)|summari[sz]e (?:this |the )?(?:page|screen)|describe (?:the |this )?(?:screen|page)",
    )

    private val FIXED_TO_COMMAND: Map<String, Pair<String, Map<String, Any?>>> = mapOf(
        "scroll_down" to ("scroll" to mapOf("dir" to "down")), "scroll_up" to ("scroll" to mapOf("dir" to "up")),
        "back" to ("press_key" to mapOf("key" to "back")), "home" to ("press_key" to mapOf("key" to "home")),
        "notifications" to ("press_key" to mapOf("key" to "notifications")),
        "mode_hybrid" to ("mode" to mapOf("name" to Modes.HYBRID)), "mode_smart" to ("mode" to mapOf("name" to Modes.SMART)),
        "mode_quiet" to ("mode" to mapOf("name" to Modes.QUIET)), "mode_which" to ("mode" to mapOf("name" to "which")),
        "mode_reader" to ("mode" to mapOf("name" to Modes.READER)), "mode_voice_access" to ("mode" to mapOf("name" to Modes.VOICE_ACCESS)),
        "show_numbers" to ("access" to mapOf("cmd" to AccessCommand("show_numbers"))),
        "more_numbers" to ("access" to mapOf("cmd" to AccessCommand("more_numbers"))),
        "key_copy" to ("access" to mapOf("cmd" to AccessCommand("shortcut", mapOf("name" to "copy")))),
        "key_paste" to ("access" to mapOf("cmd" to AccessCommand("shortcut", mapOf("name" to "paste")))),
        "key_select_all" to ("access" to mapOf("cmd" to AccessCommand("shortcut", mapOf("name" to "select_all")))),
    )

    /** Online the agent does these better (it understands the page and checks its work). */
    val OFFLINE_ONLY = setOf("read_screen", "click", "type")
    const val FUZZY_MIN = 0.8

    private fun cmd(kind: String, args: Map<String, Any?>, language: LanguageMode): Command {
        val (k, extra) = FIXED_TO_COMMAND[kind] ?: (kind to emptyMap())
        return Command(k, extra + args, language)
    }

    fun match(text: String, language: LanguageMode = EN, aiDown: Boolean = false, numbersShowing: Boolean = false,
              appExists: (String) -> Boolean = { true }): Command? {
        val c = matchAll(text, language, aiDown, numbersShowing, appExists) ?: return null
        return if (c.kind in OFFLINE_ONLY && !aiDown) null else c
    }

    private fun matchAll(text: String, language: LanguageMode, aiDown: Boolean, numbersShowing: Boolean,
                         appExists: (String) -> Boolean): Command? {
        val t = normalize(text)
        if (t.isEmpty()) return null
        Profiles.match(text)?.let { return cmd("mode", mapOf("name" to it), language) }
        Grammar.match(text, numbersShowing)?.let { return cmd("access", mapOf("cmd" to it), language) }
        for ((kind, rx) in EN_PATTERNS + if (aiDown) EN_OFFLINE_ONLY else emptyList()) {
            val m = Regex(rx).matchEntire(t) ?: continue
            fun g(name: String) = runCatching { m.groups[name]?.value }.getOrNull()
            val args: Map<String, Any?> = when (kind) {
                "open_app" -> { val app = g("app").orEmpty(); if (!appExists(app)) continue; mapOf("app" to app) }
                "click" -> { val n = g("name").orEmpty(); if (Regex("\\b(and|then|after)\\b").containsMatchIn(n)) continue; mapOf("name" to n) }
                "scroll" -> mapOf("dir" to g("dir"))
                "press_key" -> mapOf("key" to g("key")?.replace("recent apps", "recents"))
                "call" -> mapOf("who" to g("who"))
                "type" -> {
                    val raw = Regex("(?i)\\b(?:type in|type|write|enter the text)\\s+(.+)$").find(text.trim())?.groupValues?.get(1)
                        ?.replace(Regex("(?i)\\s+(?:please|for me)[.!]?$"), "") ?: g("text").orEmpty()
                    mapOf("text" to if (raw.split(' ').size >= 5) raw else raw.trimEnd('.', '!'))
                }
                "models_use" -> mapOf("provider" to g("provider")?.replace(" ", ""), "task" to g("task"), "model" to g("model"))
                else -> emptyMap()
            }
            return cmd(kind, args, language)
        }
        if (language == SN || language == ND) {
            val (fixed, slots) = if (language == SN) OfflineCommands.SN_FIXED to OfflineCommands.SN_SLOTS
            else OfflineCommands.ND_FIXED to OfflineCommands.ND_SLOTS
            return matchClosed(t, fixed, slots, language, appExists)
        }
        return null
    }

    /** Closed Shona / Ndebele vocabulary with fuzzy matching (robust to recogniser slips). */
    fun matchClosed(t: String, fixed: Map<String, List<String>>, slots: List<Pair<String, List<String>>>,
                    language: LanguageMode, appExists: (String) -> Boolean = { true }): Command? {
        var bestKind = ""
        var best = 0.0
        for ((kind, phrases) in fixed) for (p in phrases) {
            var r = if (t == p) 1.0 else Text.similarity(t, p)
            if (p.length <= 5 && t != p && r < 0.9) r = 0.0
            if (r > best) { best = r; bestKind = kind }
        }
        if (best >= FUZZY_MIN) return cmd(bestKind, emptyMap(), language)
        val words = t.split(' ')
        for ((kind, verbs) in slots) for (verb in verbs.sortedByDescending { it.length }) {
            val vw = verb.split(' ').size
            val head = words.take(vw).joinToString(" ")
            val rest = words.drop(vw).joinToString(" ").trim()
            if (rest.isNotEmpty() && Text.similarity(head, verb) >= 0.85) {
                val arg = mapOf("open_app" to "app", "click" to "name", "type" to "text", "call" to "who").getValue(kind)
                if (arg == "app" && !appExists(rest)) continue
                return cmd(kind, mapOf(arg to rest), language)
            }
        }
        return null
    }

    // =========================================================================== running
    private fun fixed(id: String, ctx: CommandContext, vararg args: Pair<String, Any?>) = CommandResult(
        OfflineCommands.say(id, ctx.language, *args), replyLanguage = ctx.language,
        english = OfflineCommands.say(id, EN, *args),
    )

    private fun english(text: String) = CommandResult(text, replyLanguage = null)

    fun run(c: Command, ctx: CommandContext): CommandResult = try { dispatch(c, ctx) } catch (e: Exception) {
        com.inzwi.core.Log.e("inzwi.commands", "command ${c.kind} failed", e)
        fixed("not_understood", ctx)
    }

    private fun dispatch(c: Command, ctx: CommandContext): CommandResult = when (c.kind) {
        "stop" -> { ctx.stop(); fixed("stopped", ctx) }
        "repeat" -> if (ctx.lastReply.isBlank()) fixed("nothing_to_repeat", ctx) else CommandResult(ctx.lastReply, replyLanguage = ctx.language)
        "help" -> fixed("help", ctx)
        "confirm" -> {
            if (ctx.executor.pending == null) fixed("nothing_pending", ctx)
            else { val r = ctx.executor.confirmPending(); english(if (r.executed) "Done: ${r.message}. What next?" else "That didn't work: ${r.message}.") }
        }
        "cancel" -> if (ctx.executor.pending == null) fixed("nothing_pending", ctx) else { ctx.executor.cancelPending(); fixed("cancelled", ctx) }
        "time" -> fixed("time", ctx, "time" to LocalDateTime.now().format(DateTimeFormatter.ofPattern("H:mm")))
        "date" -> {
            val now = LocalDateTime.now()
            fixed("date", ctx, "weekday" to OfflineCommands.WEEKDAYS.getValue(ctx.language)[now.dayOfWeek.value - 1],
                "day" to now.dayOfMonth, "month" to OfflineCommands.MONTHS.getValue(ctx.language)[now.monthValue - 1], "year" to now.year)
        }
        "battery" -> {
            val b = ctx.device.battery() ?: return english("I couldn't read the battery.")
            fixed("battery", ctx, "pct" to b.percent, "charging" to if (b.charging) OfflineCommands.say("charging", ctx.language) else "")
        }
        "volume_up" -> { ctx.device.volume(true); fixed("volume_up", ctx) }
        "volume_down" -> { ctx.device.volume(false); fixed("volume_down", ctx) }
        "mute" -> { ctx.device.toggleMute(); fixed("mute", ctx) }
        "wifi" -> when (ctx.device.connection()) {
            Device.Connection.WIFI -> fixed("wifi_on", ctx, "ssid" to "Wi-Fi")
            Device.Connection.MOBILE -> fixed("mobile_data", ctx)
            Device.Connection.OTHER -> fixed("mode_full", ctx)
            Device.Connection.NONE -> fixed("wifi_off", ctx)
        }
        "list_apps" -> fixed("apps_list", ctx, "names" to ctx.apps.installed().take(12).joinToString(", ") { it.label })
        "mode" -> mode(c.args["name"] as String, ctx)
        "access" -> {
            val r = ctx.navigator.run(c.args["cmd"] as AccessCommand)
            r.phrase?.let { fixed(it, ctx, *r.args.toList().toTypedArray()) } ?: english(r.text.orEmpty())
        }
        "read_title" -> screen(ctx) { snap -> fixed("title", ctx, "title" to snap.windowTitle.ifBlank { "an app" }) }
        "focused" -> {
            val f = ctx.reader.focused() ?: return fixed("focus_unknown", ctx)
            fixed("focused", ctx, "name" to f.name, "kind" to f.controlType.lowercase())
        }
        "read_screen" -> screen(ctx) { snap ->
            val text = Describe.screen(snap)
            if (text.isBlank()) fixed("empty_screen", ctx) else english(text)
        }
        "list_buttons" -> screen(ctx) { snap ->
            val names = Describe.buttons(snap).take(10).joinToString(", ") { it.name }
            if (names.isBlank()) fixed("none_of", ctx, "what" to "buttons") else english("Buttons: $names. Say 'tap' and a name, or 'show numbers'.")
        }
        "scroll" -> {
            val down = c.args["dir"] != "up"
            val r = ctx.executor.execute(ActionPlan(if (down) Actions.SCROLL_DOWN else Actions.SCROLL_UP))
            if (r.executed) fixed(if (down) "scrolled_down" else "scrolled_up", ctx) else fixed("cant_scroll", ctx)
        }
        "press_key" -> {
            val key = c.args["key"] as? String ?: "back"
            val r = ctx.executor.execute(ActionPlan(Actions.PRESS_KEY, textInput = key))
            if (r.executed) fixed("pressed", ctx, "key" to key) else fixed("cant_press", ctx, "key" to key)
        }
        "open_app" -> {
            val name = c.args["app"] as? String ?: ""
            val label = ctx.apps.launch(name)
            if (label != null) fixed("opened", ctx, "label" to label) else fixed("open_failed", ctx, "label" to name)
        }
        "call" -> {
            val r = ctx.executor.execute(ActionPlan(Actions.CALL, textInput = c.args["who"] as? String, reply = "Calling."))
            when {
                r.blockedBySafetyLock -> CommandResult(OfflineCommands.say("safety_lock", ctx.language, "what" to "call ${c.args["who"]}"),
                    pending = ctx.executor.pending, replyLanguage = ctx.language)
                r.executed -> english("Calling.")
                else -> english("Sorry, ${r.message}.")
            }
        }
        "click" -> screen(ctx) { snap ->
            val name = c.args["name"] as? String ?: ""
            val el = Describe.find(snap, name) ?: return@screen fixed("not_found", ctx, "name" to name)
            val r = ctx.executor.execute(ActionPlan(Actions.CLICK, el.id, reply = "Tapping ${el.name}."))
            when {
                r.blockedBySafetyLock -> CommandResult(r.message, pending = ctx.executor.pending)
                r.executed -> fixed("tapped", ctx, "name" to el.name)
                else -> english("Sorry, ${r.message}.")
            }
        }
        "type" -> screen(ctx) { snap ->
            val field = ctx.reader.focused()?.takeIf { it.editable }
                ?: snap.elements.firstOrNull { it.editable } ?: return@screen fixed("no_field", ctx)
            if (field.isSensitive) return@screen fixed("no_password_typing", ctx)
            val id = snap.elements.firstOrNull { it.editable && it.name == field.name }?.id
            val r = ctx.executor.execute(ActionPlan(Actions.TYPE, id, c.args["text"] as? String))
            if (r.executed) fixed("typed", ctx, "text" to c.args["text"]) else english("Sorry, ${r.message}.")
        }
        "sight", "sight_read", "sight_light", "sight_colour" -> {
            val sight = ctx.sight ?: return fixed("need_camera", ctx)
            val task = mapOf("sight" to "describe", "sight_read" to "read_text", "sight_light" to "light", "sight_colour" to "colour").getValue(c.kind)
            english(sight.look(task, Sight.Source.CAMERA).say)
        }
        "models_info" -> english(ctx.models?.describe() ?: "I can't read the model settings.")
        "models_auto" -> { ctx.models?.useAuto(); english("Okay, CAIMEx will choose the models again.") }
        "models_reset" -> { ctx.models?.reset(); english("Model settings are back to the defaults: CAIMEx chooses.") }
        "models_use" -> {
            val provider = (c.args["provider"] as? String ?: "").lowercase()
            val task = Task.parse(c.args["task"] as? String) ?: return english("Which job? Say for example 'use OpenAI for seeing'.")
            if (ctx.models?.use(provider, task, c.args["model"] as? String) == true)
                english("Okay, ${task.spoken} now uses $provider. If its key is missing I'll keep using CAIMEx.")
            else english("$provider can't do ${task.spoken}. Say 'what models are you using' to hear the current setup.")
        }
        else -> CommandResult("", handled = false)
    }

    private inline fun screen(ctx: CommandContext, body: (com.inzwi.core.ScreenSnapshot) -> CommandResult): CommandResult {
        if (!ctx.reader.available) return fixed("no_window", ctx)
        return body(ctx.reader.capture())
    }

    private fun mode(name: String, ctx: CommandContext): CommandResult {
        if (name == "which") return fixed("profile_which", ctx, "mode" to (Modes.SPOKEN[ctx.profiles.name] ?: ctx.profiles.name))
        ctx.profiles.set(name)
        return fixed("profile_$name", ctx)
    }
}
