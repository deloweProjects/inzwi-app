package com.inzwi.app

import android.content.Context
import android.view.accessibility.AccessibilityManager
import com.inzwi.actions.Apps
import com.inzwi.actions.Executor
import com.inzwi.actions.InzwiAccessibilityService
import com.inzwi.appui.AppUi
import com.inzwi.appui.SetupActivity
import com.inzwi.appui.SetupStep
import com.inzwi.brain.AccountDesk
import com.inzwi.brain.Notepad
import com.inzwi.brain.Talker
import com.inzwi.brain.offline.CommandContext
import com.inzwi.brain.offline.Commands
import com.inzwi.brain.offline.Intents
import com.inzwi.brain.online.AgentLoop
import com.inzwi.brain.online.ToolAgent
import com.inzwi.control.offline.Device
import com.inzwi.control.offline.access.Navigator
import com.inzwi.control.offline.access.ProfileState
import com.inzwi.conversation.HandsFree
import com.inzwi.conversation.Replies
import com.inzwi.conversation.TurnTimer
import com.inzwi.core.HudState
import com.inzwi.core.InzwiSettings
import com.inzwi.core.LanguageMode
import com.inzwi.core.Log
import com.inzwi.core.NetState
import com.inzwi.core.Status
import com.inzwi.language.Interpreter
import com.inzwi.language.OfflineCommands
import com.inzwi.language.QuickIntents
import com.inzwi.memory.ConversationMemory
import com.inzwi.memory.ReminderStore
import com.inzwi.memory.UserProfile
import com.inzwi.providers.Phones
import com.inzwi.providers.Providers
import com.inzwi.providers.TopUps
import com.inzwi.screen.ScreenReader
import com.inzwi.sight.Camera
import com.inzwi.sight.Sight
import com.inzwi.skills.Contacts
import com.inzwi.skills.Gmail
import com.inzwi.skills.Phone
import com.inzwi.skills.registerSkills
import com.inzwi.speech.Ears
import com.inzwi.speech.Voice
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

/**
 * Creates every module and connects them: the Android twin of windows/src/main.py.
 * Wiring and turn order only; every rule lives in a module.
 *
 * A turn: talk button -> speech (Ears) -> language (Interpreter, to English) -> Safety Lock answer?
 * -> notepad / intents / offline commands -> online brain (AgentLoop) -> language (back to the user's
 * language) -> talker (Voice) -> hands-free answer if Inzwi asked a question.
 */
class Inzwi(private val context: Context) {
    val settings = InzwiSettings(PrefsStore(context))
    private val providers = Providers(settings)
    private val interpreter = Interpreter({ text, src, tgt, kind -> providers.translate(text, src, tgt, kind) }, settings.englishReplies)
    private val voice = Voice(context) { text, lang -> providers.speech(text, lang) }
    private val ears = Ears(context) { wav, lang -> providers.transcribe(wav, lang) }
    private val apps = Apps(context)
    private val reader = ScreenReader({ InzwiAccessibilityService.rootNode() },
        appLabel = { pkg -> apps.installed().firstOrNull { it.packageName == pkg }?.label ?: pkg.substringAfterLast('.') },
        ownPackage = context.packageName)
    private val executor = Executor(reader, apps)
    private val device = Device(context)
    private val navigator = Navigator(reader, executor)
    private val profiles = ProfileState(settings.accessMode)
    private val sight = Sight(camera = { Camera(context).takePhoto() }, screenshot = { Screenshots.jpeg() },
        vision = { jpeg, q -> providers.vision(jpeg, q) })
    private val memory = ConversationMemory()
    private val profile = UserProfile(File(context.filesDir, "user_profile.json"))
    private val notepad = Notepad(ReminderStore(File(context.filesDir, "tasks.json")))
    private val agent = ToolAgent(providers, ToolAgent.InfoTools(
        webSearch = providers::webSearch,
        see = { task, source, q -> sight.look(task, if (source == "screen") Sight.Source.SCREEN else Sight.Source.CAMERA, q).say },
        remember = profile::remember,
        forget = profile::forget,
        listApps = { apps.installed().map { it.label } },
    ))
    private val loop = AgentLoop(agent, reader, executor, aiDrives = { profiles.current.aiDrives })
    private val talker = Talker(voice, { language })
    private val account = AccountDesk(settings, providers,
        say = { text, lang, english -> say(text, lang, english) },
        accountUrl = { settings.accountUrl.ifBlank { BuildConfig.ACCOUNT_URL } },
        deviceId = { settings["INZWI_DEVICE_ID"] ?: java.util.UUID.randomUUID().toString().also { settings["INZWI_DEVICE_ID"] = it } },
        background = { work -> tasks.execute(work) })
    private val handsFree = HandsFree()
    private val timer = TurnTimer()

    private val turns = Executors.newSingleThreadExecutor { r -> Thread(r, "inzwi-turn") }
    private val tasks = Executors.newCachedThreadPool { r -> Thread(r, "inzwi-task") }
    private val listening = AtomicBoolean(false)
    private val stopAll = AtomicBoolean(false)
    private val jobs = java.util.concurrent.CopyOnWriteArrayList<AtomicBoolean>()
    private val runningTasks = AtomicInteger(0)
    @Volatile private var state = HudState(languageMode = settings.language, accessMode = settings.accessMode)

    val language: LanguageMode get() = settings.language

    init {
        executor.registerSkills(Phone(context, Contacts(context), apps), Gmail(Contacts(context), apps, reader, executor))
    }

    fun start() {
        AppUi.settings = settings
        AppUi.onTalk = ::talk
        AppUi.onText = { text -> turns.execute { handle(text, fromVoice = false) } }
        AppUi.onConfirm = { turns.execute { confirm() } }
        AppUi.onCancel = { turns.execute { cancel() } }
        AppUi.onLanguage = { lang -> settings.language = lang; publish { copy(languageMode = lang) } }
        AppUi.onSettingsSaved = { interpreter.englishReplies = settings.englishReplies }
        AppUi.serviceRunning = { InzwiAccessibilityService.running }
        AppUi.openAccessibilitySettings = { apps.openAccessibilitySettings() }
        AppUi.onStarted = { greetOnce() }
        bindSetup()

        voice.onSpeaking = { on -> publish { copy(status = if (on) Status.SPEAKING else if (listening.get()) Status.LISTENING else Status.READY) } }
        profiles.listen { p -> settings.accessMode = p.name; publish { copy(accessMode = p.name) } }

        InzwiAccessibilityService.onTalkButton(::talk)
        InzwiAccessibilityService.onConnected { on -> publish { this }; if (on) sayFixed("ready_service") }
        InzwiAccessibilityService.onWindowChanged { pkg, _ -> announceWindow(pkg) }

        NetState.listen { down, reason -> onNetwork(down, reason) }
        watchNetwork(context) { NetState.networkChanged(it) }
        publish { copy(online = !NetState.aiDown) }
    }

    // ------------------------------------------------------------------ the talk button
    /** Press: start listening. Press while listening: stop. Press while Inzwi talks: interrupt and listen. */
    fun talk() {
        if (listening.get()) { ears.stop(); return }
        if (!talker.idle) talker.cancel()
        turns.execute { listenTurn() }
    }

    private fun listenTurn(maxSeconds: Double = 12.0): String {
        listening.set(true)
        publish { copy(status = Status.LISTENING) }
        voice.chime("listen")
        Thread.sleep(250)  // let the beep leave the speaker before the mic opens
        timer.start()
        val text = try { ears.listen(language, maxSeconds) } finally { listening.set(false) }
        timer.mark("stt")
        publish { copy(status = Status.READY, transcript = text) }
        if (text.isBlank()) { voice.chime("warning"); return "" }
        handle(text, fromVoice = true)
        return text
    }

    // ------------------------------------------------------------------ one turn
    private fun handle(raw: String, fromVoice: Boolean) {
        val text = raw.trim()
        if (text.isEmpty()) return
        if (!fromVoice) handsFree.reset()
        publish { copy(transcript = text, status = Status.THINKING, errorMessage = null) }

        // 1. An answer to the Safety Lock.
        if (executor.pending != null) {
            when {
                Replies.isConfirmation(text) -> { confirm(); return }
                Replies.isDecline(text) -> { cancel(); return }
                else -> { executor.cancelPending(); AppUi.hideSafetyLock() }  // anything else cancels, then is a new request
            }
        }

        // 2. The interpreter: English for the brain, the user's language for the reply.
        val heard = interpreter.toBrain(text, language)
        val replyLang = interpreter.replyLanguage(heard.spoken)
        timer.mark("translate")

        // 2b. An answer to an open top-up question ("how much?", "shall I send it?").
        if (account.answer(text, replyLang, { Replies.isConfirmation(it) }, { Replies.isDecline(it) })) { publish { copy(status = Status.READY) }; return }

        // 3. Stop always works at once.
        val quick = Commands.match(heard.english, if (heard.translated) LanguageMode.EN else heard.spoken, NetState.aiDown,
            navigator.numbersShowing) { apps.resolve(it) != null }
        if (quick?.kind == "stop") { account.cancel(); stopEverything(); sayFixed("stopped", replyLang); return }

        // 4. The notepad: "what's left?"
        when (Notepad.matchCommand(heard.english)) {
            "summary" -> { reply(notepad.spokenSummary(), heard.spoken, text); return }
            "clear" -> { notepad.clear(); reply("I've cleared the task list. What would you like to do?", heard.spoken, text); return }
        }

        // 4b. AI credit: "my balance", "top up 2 dollars", "set up Inzwi".
        account.command(text, heard.english)?.let { cmd ->
            if (account.onCommand(cmd, "$text ${heard.english}", replyLang) == "setup") openSetup()
            publish { copy(status = Status.READY) }
            memory.add(text, "credit: $cmd")
            return
        }

        // 5. Quick intents: language switch, the most used apps.
        Intents.match(heard.english)?.let { intent ->
            if (intent.kind == "language" && intent.language != null) {
                settings.language = intent.language!!
                publish { copy(languageMode = intent.language!!) }
                val lang = intent.language!!
                talker.say(QuickIntents.LANGUAGE_SWITCHED.getValue(lang), lang, QuickIntents.LANGUAGE_SWITCHED.getValue(LanguageMode.EN))
                memory.add(text, QuickIntents.LANGUAGE_SWITCHED.getValue(lang))
                return
            }
            val label = apps.launch(intent.target.orEmpty())
            if (label != null) {
                val key = Intents.whatNextKey(intent.target.orEmpty())
                say(QuickIntents.opened(key, label, replyLang), replyLang, QuickIntents.opened(key, label, LanguageMode.EN))
                memory.add(text, "Opened $label.", listOf("open_app $label"))
                followUp(QuickIntents.opened(key, label, replyLang))
                return
            }
        }

        // 6. Offline commands: instant and deterministic.
        if (quick != null) {
            val ctx = CommandContext(reader, executor, navigator, device, apps, profiles, replyLang, memory.lastReply(), sight,
                providers.profile) { stopEverything() }
            val res = Commands.run(quick, ctx)
            if (res.handled) {
                if (res.pending != null) AppUi.showSafetyLock(res.pending!!)
                if (res.replyLanguage != null) say(res.reply, res.replyLanguage!!, res.english) else reply(res.reply, heard.spoken, text, record = false)
                memory.add(text, res.reply, listOf(quick.kind))
                followUp(res.reply)
                return
            }
        }

        // 7. The online brain.
        if (!providers.configured) { sayFixed("need_key", replyLang); return }
        if (NetState.aiDown) { sayFixed("offline_help", replyLang); return }
        runAgent(heard.english, heard.spoken, text)
    }

    private fun runAgent(goal: String, spoken: LanguageMode, original: String) {
        val task = notepad.add(goal)
        notepad.start(task)
        stopAll.set(false)
        // A new request either runs beside the old task (background tasks) or replaces it.
        if (!settings.backgroundTasks) jobs.forEach { it.set(true) }
        val stopped = AtomicBoolean(false).also { jobs += it }
        val context = buildString {
            if (memory.size > 0) append("CONVERSATION:\n").append(memory.context()).append("\n\n")
            val facts = profile.asList()
            if (facts.isNotEmpty()) append("USER_PROFILE: ").append(facts.joinToString("; ")).append("\n\n")
            val open = notepad.asContext(task)
            if (open.isNotEmpty()) append("SESSION_TASKS:\n").append(open.joinToString("\n")).append("\n\n")
            append("ACCESS MODE: ${profiles.name}")
        }
        val background = settings.backgroundTasks && runningTasks.get() > 0
        val job = Runnable {
            talker.working(true, goal.take(40))
            try {
                val out = loop.run(goal, spoken, context, shouldStop = { stopped.get() || stopAll.get() })
                if (stopped.get()) return@Runnable
                timer.mark("brain")
                out.newLanguage?.let { lang -> settings.language = lang; publish { copy(languageMode = lang) } }
                if (out.pending != null) {
                    AppUi.showSafetyLock(out.pending!!)
                    publish { copy(status = Status.SAFETY_LOCK, pendingConfirmation = out.pending) }
                    notepad.waiting(task, "waiting for Confirm")
                } else if (out.succeeded) notepad.done(task) else notepad.failed(task, out.steps.lastOrNull().orEmpty())
                val said = out.reply.ifBlank { "Sorry, something went wrong on my side. Could you try again?" }
                val prefix = if (background) "About ${goal.take(40)}: " else ""
                reply(prefix + said, out.newLanguage ?: spoken, original, actions = out.steps)
                Log.i("inzwi.turn", timer.line().orEmpty())
                followUp(said)
            } finally {
                if (runningTasks.decrementAndGet() == 0) talker.working(false)
                jobs -= stopped
            }
        }
        runningTasks.incrementAndGet()
        tasks.execute(job)
    }

    // ------------------------------------------------------------------ the Safety Lock
    private fun confirm() {
        AppUi.hideSafetyLock()
        val r = executor.confirmPending()
        publish { copy(pendingConfirmation = null, status = Status.READY) }
        voice.chime(if (r.executed) "ok" else "warning")
        val english = if (r.executed) "Done: ${r.message}. What would you like to do next?" else "That didn't work: ${r.message}. What would you like to do?"
        reply(english, language, "confirm")
    }

    private fun cancel() {
        executor.cancelPending()
        AppUi.hideSafetyLock()
        publish { copy(pendingConfirmation = null, status = Status.READY) }
        sayFixed("cancelled", interpreter.replyLanguage(language))
    }

    private fun stopEverything() {
        stopAll.set(true)
        jobs.forEach { it.set(true) }
        ears.stop()
        talker.cancel()
        handsFree.reset()
    }

    // ------------------------------------------------------------------ talking
    /** An English reply: translated to the user's language, spoken by that language's voice. */
    private fun reply(english: String, spoken: LanguageMode, userText: String, actions: List<String> = emptyList(), record: Boolean = true) {
        val target = interpreter.replyLanguage(spoken)
        val translated = interpreter.toUser(english, spoken)
        val (text, lang) = if (translated != null) translated to target else english to LanguageMode.EN
        say(text, lang, english)
        if (record) memory.add(userText, english, actions)
    }

    private fun say(text: String, lang: LanguageMode = language, english: String? = null) {
        publish { copy(reply = text) }
        talker.say(text, lang, english)
    }

    private fun sayFixed(id: String, lang: LanguageMode = interpreter.replyLanguage(language)) {
        if (id == "ready_service") {
            say("Inzwi can see the screen now. Press the accessibility button whenever you want to talk to me.", LanguageMode.EN)
            return
        }
        say(OfflineCommands.say(id, lang), lang, OfflineCommands.say(id, LanguageMode.EN))
    }

    /** After a question, the mic opens by itself so the user can just answer. */
    private fun followUp(spoken: String) {
        if (!handsFree.shouldListen(spoken, settings.followUp)) return
        turns.execute {
            talker.drain()
            Thread.sleep(HandsFree.SETTLE_MS)
            if (stopAll.get() || listening.get()) return@execute
            listening.set(true)
            publish { copy(status = Status.LISTENING) }
            voice.chime("listen")
            Thread.sleep(250)
            val heard = try { ears.listen(language, HandsFree.FOLLOW_UP_SECONDS) } finally { listening.set(false) }
            publish { copy(status = Status.READY) }
            val why = handsFree.ended(heard, talker.lastSaid()) { Commands.match(it) != null }
            if (why != null) { Log.i("inzwi.handsfree", "ended: $why"); return@execute }
            handle(heard, fromVoice = true)
        }
    }

    private var greeted = false
    private fun greetOnce() {
        if (greeted) return
        greeted = true
        turns.execute {
            voice.chime("startup")
            if (!settings.setupDone) return@execute  // the setup screens speak for themselves
            if (!providers.configured) sayFixed("need_key") else sayFixed("greeting")
        }
    }

    // ------------------------------------------------------------------ setup, account, top-ups
    /** The setup screens call these; the work runs off the main thread, in [AccountDesk]. */
    private fun bindSetup() {
        val englishOf = java.util.concurrent.ConcurrentHashMap<String, String>()
        AppUi.words = { key, vars ->
            val pairs = vars.map { it.key to it.value }.toTypedArray()
            account.words(key, language, *pairs).also { englishOf[it] = account.words(key, LanguageMode.EN, *pairs) }
        }
        AppUi.speak = { text -> talker.cancel(); say(text, language, englishOf[text] ?: text) }
        AppUi.accountsAvailable = { account.accountsAvailable }
        AppUi.hasAccount = { account.hasAccount }
        AppUi.normalizePhone = { Phones.normalizeZw(it) }
        AppUi.walletName = { Phones.walletName(settings.phone) }
        AppUi.topUpAmounts = TopUps.AMOUNTS_USD
        AppUi.amountLabel = { TopUps.spoken(it) }
        AppUi.createAccount = { phone, done -> tasks.execute { done(account.createAccount(phone)) } }
        AppUi.saveOwnKey = { key, done -> tasks.execute { done(account.saveOwnKey(key)) } }
        AppUi.topUp = { usd, shown, done -> tasks.execute { done(account.topUp(usd, language, shown)) } }
        AppUi.balanceLine = { done -> tasks.execute { done(account.balanceLine(language)) } }
        AppUi.onSetupDone = { publish { copy(online = !NetState.aiDown) } }
    }

    /** "set up Inzwi" / "top up" with no account: open the setup screens where they're needed. */
    private fun openSetup() {
        val start = when {
            !settings.setupDone -> null
            account.accountsAvailable && !account.hasAccount -> SetupStep.TOP_UP  // goes to the phone number first
            else -> SetupStep.CREDIT
        }
        SetupActivity.open(context, start)
    }

    // ------------------------------------------------------------------ the world changing
    private fun onNetwork(down: Boolean, reason: NetState.Reason) {
        publish { copy(online = !down) }
        val lang = interpreter.replyLanguage(language)
        when {
            !down -> sayFixed("mode_full", lang)
            reason == NetState.Reason.NO_CREDIT -> sayFixed("mode_no_credit", lang)
            else -> sayFixed("mode_basic", lang)
        }
        if (down && reason != NetState.Reason.NO_NETWORK) tasks.execute {
            // Come back online by ourselves once the gateway answers again (or the credit is topped up).
            while (NetState.aiDown && NetState.reason != NetState.Reason.NO_NETWORK) {
                Thread.sleep(60_000)
                providers.probe()
            }
        }
    }

    private var lastPackage = ""
    private fun announceWindow(pkg: String) {
        if (pkg == lastPackage || pkg == context.packageName || pkg.isBlank()) return
        lastPackage = pkg
        if (!profiles.current.announceWindows || !talker.idle || runningTasks.get() > 0) return
        val am = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
        if (am.isTouchExplorationEnabled) return  // TalkBack already says where the user is
        val label = apps.installed().firstOrNull { it.packageName == pkg }?.label ?: return
        talker.say(label, language)
    }

    private fun publish(change: HudState.() -> HudState) {
        state = state.change()
        AppUi.update(state)
    }
}
