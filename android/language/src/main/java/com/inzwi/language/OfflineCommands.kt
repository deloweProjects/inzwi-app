package com.inzwi.language

import com.inzwi.core.LanguageMode
import com.inzwi.core.LanguageMode.EN
import com.inzwi.core.LanguageMode.ND
import com.inzwi.core.LanguageMode.SN

/**
 * Offline command phrases: every reply and command word of the offline brain, in English, Shona
 * and Ndebele (brain.offline uses them). Port of windows/src/language/offline_commands.py, with the
 * computer words changed for a phone ("komputa" -> "foni", windows -> apps).
 *
 * Native-speaker review wanted: Shona and Ndebele here are first drafts. Change the text freely;
 * keep the keys, the {placeholders} and the list shapes.
 */
object OfflineCommands {
    val PHRASES: Map<String, Map<LanguageMode, String>> = mapOf(
        "help" to mapOf(
            EN to "I can open apps, read the screen, tell you what's focused, tap things by name, type, " +
                "scroll, go back or home, and tell you the time, date and battery. Say 'show numbers' to tap by number.",
            SN to "Ndinogona kuvhura maapp, kuverenga skrini, kudzvanya zvinhu nezita, kunyora, kudzika, " +
                "kudzokera shure, nekukuudza nguva, zuva nebhatiri. Taura kuti 'show numbers' kudzvanya nenhamba.",
            ND to "Ngingavula ama-app, ngifunde isikrini, ngicindezele izinto ngebizo, ngibhale, ngehlise, " +
                "ngibuyele emuva, ngikutshele isikhathi, ilanga lebhetri. Thi 'show numbers' ukucindezela ngenombolo.",
        ),
        "offline_help" to mapOf(
            EN to "I can't do that without the internet. I can open apps, read the screen, tap buttons and " +
                "tell you the time. Say 'help' for more.",
            SN to "Handikwanisi kuita izvozvo pasina internet. Ndinogona kuvhura maapp, kuverenga skrini, " +
                "kudzvanya mabhatani nekukuudza nguva. Taura kuti 'batsira' kuti unzwe zvimwe.",
            ND to "Angikwazi ukukwenza lokho ngaphandle kwe-internet. Ngingavula ama-app, ngifunde isikrini, " +
                "ngicindezele izinkinobho, ngikutshele isikhathi. Thi 'nceda' ukuze uzwe okunye.",
        ),
        "mode_basic" to mapOf(
            EN to "I've lost the internet, so I'll stick to basic things for now. Say 'help' to hear what I can do.",
            SN to "Internet yadimbuka, saka ndichaita zvinhu zvakareruka chete parizvino. Taura kuti 'batsira' kuti unzwe zvandinogona kuita.",
            ND to "I-internet ilahlekile, ngakho ngizakwenza izinto ezilula kuphela okwamanje. Thi 'nceda' ukuze uzwe engingakwenza.",
        ),
        "mode_no_credit" to mapOf(
            EN to "The AI credit has run out, so I'll stick to basic things until it's topped up. Say 'help' to hear what I can do.",
            SN to "Kiredhiti yeAI yapera, saka ndichaita zvinhu zvakareruka chete kusvika yawedzerwa. Taura kuti 'batsira'.",
            ND to "Ikhredithi ye-AI isiphelile, ngakho ngizakwenza izinto ezilula kuze kufakwe enye. Thi 'nceda'.",
        ),
        "mode_full" to mapOf(EN to "We're back online.", SN to "Tadzokera painternet.", ND to "Sesibuyele ku-internet."),
        "nothing_to_repeat" to mapOf(EN to "I haven't said anything yet.", SN to "Handisati ndataura chinhu.", ND to "Angikakhulumi lutho."),
        "nothing_pending" to mapOf(EN to "There's nothing waiting for confirmation.", SN to "Hapana chakamirira kusimbiswa.", ND to "Akukho okulindele ukuqinisekiswa."),
        "time" to mapOf(EN to "It's {time}.", SN to "Inguva {time}.", ND to "Yisikhathi {time}."),
        "date" to mapOf(EN to "Today is {weekday}, {day} {month} {year}.", SN to "Nhasi i{weekday}, {day} {month} {year}.", ND to "Lamuhla ngu{weekday}, {day} {month} {year}."),
        "battery" to mapOf(EN to "The battery is at {pct} percent{charging}.", SN to "Bhatiri riri pa{pct} muzana{charging}.", ND to "Ibhetri ikuma-{pct} ekhulwini{charging}."),
        "charging" to mapOf(EN to " and charging", SN to ", riri kuchajwa", ND to ", iyashajwa"),
        "volume_up" to mapOf(EN to "Volume up.", SN to "Ndawedzera izwi.", ND to "Ngikhulise ilizwi."),
        "volume_down" to mapOf(EN to "Volume down.", SN to "Ndaderedza izwi.", ND to "Ngehlise ilizwi."),
        "mute" to mapOf(EN to "Sound muted. Say 'mute' again to unmute.", SN to "Ndadzima izwi. Taura kuti 'dzima izwi' zvakare kuti ridzoke.", ND to "Ngicime ilizwi. Thi 'cima ilizwi' futhi ukuze libuye."),
        "wifi_on" to mapOf(EN to "Wi-Fi is connected to {ssid}.", SN to "Wi-Fi yakabatana ne{ssid}.", ND to "I-Wi-Fi ixhumene le-{ssid}."),
        "mobile_data" to mapOf(EN to "You're online on mobile data.", SN to "Muri painternet nemobile data.", ND to "Use-internet nge-mobile data."),
        "wifi_off" to mapOf(EN to "You're not connected to the internet.", SN to "Hamuna kubatana neinternet.", ND to "Kawuxhumananga le-internet."),
        "opened" to mapOf(EN to "I've opened {label}. What would you like to do in it?", SN to "Ndavhura {label}. Munoda kuitei mairi?", ND to "Ngivule i-{label}. Ufuna ukwenzani kuyo?"),
        "open_failed" to mapOf(EN to "Sorry, I couldn't find an app called {label}.", SN to "Ndine urombo, handina kuwana app inonzi {label}.", ND to "Uxolo, angitholanga i-app ethiwa {label}."),
        "not_found" to mapOf(EN to "I couldn't find '{name}' on this screen.", SN to "Handina kuwana '{name}' pachiratidziri ichi.", ND to "Angitholanga u-'{name}' kulesi sikrini."),
        "no_window" to mapOf(
            EN to "I can't see the screen. Please turn on Inzwi in Accessibility settings. Say 'open accessibility settings' and ask a helper.",
            SN to "Handisi kuona skrini. Ndapota batidzai Inzwi muAccessibility settings. Kumbirai mubatsiri.",
            ND to "Angiboni isikrini. Ngicela uvule u-Inzwi ku-Accessibility settings. Cela umsizi.",
        ),
        "empty_screen" to mapOf(EN to "I can't read any text on this screen.", SN to "Handisi kukwanisa kuverenga chinyorwa pachiratidziri ichi.", ND to "Angikwazi ukufunda umbhalo kulesi sikrini."),
        "none_of" to mapOf(EN to "I don't see any {what} here.", SN to "Handisi kuona {what} pano.", ND to "Angiboni {what} lapha."),
        "end_of_list" to mapOf(EN to "That's the last item.", SN to "Ndicho chinhu chekupedzisira.", ND to "Yiyo into yokucina."),
        "start_of_list" to mapOf(EN to "That's the first item.", SN to "Ndicho chinhu chekutanga.", ND to "Yiyo into yokuqala."),
        "typed" to mapOf(EN to "Typed: {text}", SN to "Ndanyora: {text}", ND to "Ngibhalile: {text}"),
        "no_field" to mapOf(EN to "I don't see a text box to type in. Tap one first, or tell me which.", SN to "Handisi kuona bhokisi rekunyora. Sarudzai rimwe kutanga.", ND to "Angiboni ibhokisi lokubhala. Khetha linye kuqala."),
        "no_password_typing" to mapOf(EN to Privacy_REFUSE, SN to "Nekuda kwekuchengetedzeka kwenyu, handinyore mubhokisi repassword. Ndapota nyorai imi.", ND to "Ukuze uvikeleke, angibhali ebhokisini lephasiwedi. Ngicela ubhale wena."),
        "pressed" to mapOf(EN to "Done: {key}.", SN to "Ndaita: {key}.", ND to "Ngenzile: {key}."),
        "cant_press" to mapOf(EN to "I can't do {key} here. Try back, home, recent apps or notifications.", SN to "Handikwanise kuita {key} pano. Edzai back, home, recent apps kana notifications.", ND to "Angikwazi ukwenza u-{key} lapha. Zama u-back, u-home, u-recent apps kumbe u-notifications."),
        "scrolled_down" to mapOf(EN to "Scrolled down.", SN to "Ndadzika.", ND to "Ngehlile."),
        "scrolled_up" to mapOf(EN to "Scrolled up.", SN to "Ndakwira.", ND to "Ngenyukile."),
        "cant_scroll" to mapOf(EN to "There's nothing more to scroll here.", SN to "Hapana zvekudzika pano.", ND to "Akukho okunye ukwehla lapha."),
        "tapped" to mapOf(EN to "Tapped {name}.", SN to "Ndadzvanya {name}.", ND to "Ngicindezele u-{name}."),
        "title" to mapOf(EN to "You're in {title}.", SN to "Muri mu{title}.", ND to "Use-{title}."),
        "focused" to mapOf(EN to "Focus is on {name}, {kind}.", SN to "Makasarudza {name} ({kind}).", ND to "Ukhethe u-{name} ({kind})."),
        "focus_unknown" to mapOf(EN to "I can't tell what has focus.", SN to "Handizivi kuti chii chakasarudzwa.", ND to "Angazi ukuthi yini ekhethiweyo."),
        "numbers" to mapOf(EN to "{items}. Say a number to tap it, or 'more numbers'.", SN to "{items}. Taurai nhamba kuti ndidzvanye, kana kuti 'dzimwe nhamba'.", ND to "{items}. Thi inombolo ukuze ngicindezele, kumbe 'ezinye izinombolo'."),
        "no_numbers" to mapOf(EN to "Say 'show numbers' first.", SN to "Taurai kuti 'ratidza nhamba' kutanga.", ND to "Thi 'tshengisa izinombolo' kuqala."),
        "okay" to mapOf(EN to "Okay. What would you like to do instead?", SN to "Zvakanaka. Munoda kuitei?", ND to "Kulungile. Ufuna ukwenzani?"),
        "apps_list" to mapOf(EN to "Some of your apps: {names}. Say 'open' and a name.", SN to "Mamwe maapp enyu: {names}. Taurai kuti 'vhura' nezita.", ND to "Amanye ama-app akho: {names}. Thi 'vula' lebizo."),
        "need_camera" to mapOf(EN to "I need the internet to describe what the camera sees. I can still tell you if the light is on, or the main colour.", SN to "Ndinoda internet kuti nditsanangure zvinoonekwa nekamera. Ndinogona kukuudza kana mwenje wakabatidzwa, kana ruvara.", ND to "Ngidinga i-internet ukuchaza okubonwa yikhamera. Ngingakutshela ukuthi ilambu livuliwe yini, kumbe umbala."),
        "profile_quiet" to mapOf(EN to "Okay, I'll stay quiet unless you talk to me. Press the accessibility button whenever you need me.", SN to "Zvakanaka, ndichanyarara kusvika mataura neni. Dzvanyai bhatani reaccessibility pamunondida.", ND to "Kulungile, ngizathula ungakhulumi lami. Cindezela inkinobho ye-accessibility nxa ungidinga."),
        "profile_voice_access" to mapOf(EN to "Voice access mode. You drive by voice: say 'show numbers', then a number, or 'go back'. I won't tap anything by myself.", SN to "Voice access mode. Munoshandisa foni nezwi: taurai kuti 'show numbers', mozotaura nhamba, kana kuti 'go back'. Handidzvanye chinhu ndega.", ND to "Voice access mode. Usebenzisa ifoni ngelizwi: thi 'show numbers', ubusuthi inombolo, kumbe 'go back'. Angizucindezela lutho ngokwami."),
        "profile_reader" to mapOf(EN to "Screen reader mode. I'll read each new screen as it opens. Say 'where am I' any time.", SN to "Screen reader mode. Ndichaverenga skrini itsva yega yega. Taurai kuti 'ndiri kupi' chero nguva.", ND to "Screen reader mode. Ngizafunda isikrini esitsha ngasinye. Thi 'ngingaphi' noma nini."),
        "profile_hybrid" to mapOf(EN to "Okay, the phone is yours. I'll read what changes as you go. Say 'show numbers' to tap by voice, or 'you take over' when you want me back.", SN to "Zvakanaka, foni ndeyenyu. Ndichaverenga zvinochinja. Taurai kuti 'show numbers' kudzvanya nezwi, kana kuti 'itai imi' pamunoda kuti ndidzoke.", ND to "Kulungile, ifoni ngeyakho. Ngizafunda okutshintshayo. Thi 'show numbers' ukucindezela ngelizwi, kumbe 'thatha wena' nxa ufuna ngibuye."),
        "profile_smart" to mapOf(EN to "I'm back in smart mode. Tell me what you'd like done and I'll do it.", SN to "Ndadzoka ku smart mode. Ndiudzei zvamunoda kuti ndiite.", ND to "Sengibuyele ku-smart mode. Ngitshele ofuna ngikwenze."),
        "profile_which" to mapOf(EN to "I'm in {mode} mode. You can say quiet, voice access, screen reader, hybrid or smart.", SN to "Ndiri pa {mode} mode. Munogona kuti quiet, voice access, screen reader, hybrid kana smart.", ND to "Ngiku-{mode} mode. Ungathi quiet, voice access, screen reader, hybrid kumbe smart."),
        "safety_lock" to mapOf(EN to "Safety Lock: this will {what}. Say Confirm to proceed, or Cancel to stop.", SN to "Safety Lock: izvi zvicha{what}. Taurai kuti Simbisa kuti ndienderere, kana Kanzura kuti ndimire.", ND to "Safety Lock: lokhu kuzakwenza {what}. Thi Qinisekisa ukuze ngiqhubeke, kumbe Cancel ukuze ngime."),
        "cancelled" to mapOf(EN to "Cancelled. Nothing was done. What would you like instead?", SN to "Ndakanzura. Hapana chaitwa. Munoda kuitei?", ND to "Ngikhanselile. Akukho okwenziweyo. Ufuna ukwenzani?"),
        "stopped" to mapOf(EN to "Okay, I've stopped.", SN to "Zvakanaka, ndamira.", ND to "Kulungile, ngimile."),
        "not_understood" to mapOf(EN to "Sorry, I didn't catch that. Could you say it again?", SN to "Ndine urombo, handina kunzwa. Mungataurazve here?", ND to "Uxolo, angizwanga. Ungaphinda?"),
        "need_key" to mapOf(EN to "I need AI credit to do that. Say 'set up Inzwi' to get it, or ask a helper. I can still do basic things: say 'help'.", SN to "Ndinoda credit yeAI kuti ndiite izvozvo. Taurai kuti 'set up Inzwi' kuti muiwane, kana kumbirai mubatsiri. Taurai kuti 'batsira'.", ND to "Ngidinga i-credit ye-AI ukwenza lokho. Thi 'set up Inzwi' ukuyithola, kumbe ucele umsizi. Thi 'nceda'."),
        "greeting" to mapOf(EN to "Hello, I'm Inzwi. What would you like to do?", SN to "Mhoro, ndini Inzwi. Munoda kuitei?", ND to "Sawubona, nginguInzwi. Ufuna ukwenzani?"),
    )

    val WEEKDAYS = mapOf(
        EN to listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
        SN to listOf("Muvhuro", "Chipiri", "Chitatu", "China", "Chishanu", "Mugovera", "Svondo"),
        ND to listOf("Mvulo", "Lwesibili", "Lwesithathu", "Lwesine", "Lwesihlanu", "Mgqibelo", "Sonto"),
    )
    val MONTHS = mapOf(
        EN to listOf("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
        SN to listOf("Ndira", "Kukadzi", "Kurume", "Kubvumbi", "Chivabvu", "Chikumi", "Chikunguru", "Nyamavhuvhu", "Gunyana", "Gumiguru", "Mbudzi", "Zvita"),
        ND to listOf("Masingana", "Nhlolanja", "Mbimbitho", "Mabasa", "Nkwenkwezi", "Nhlangula", "Ntulikazi", "Ncwabakazi", "Mpandula", "Mfumfu", "Lwezi", "Zibandlela"),
    )

    // --- Shona: closed vocabulary, fuzzy matched (offline raw text)
    val SN_FIXED: Map<String, List<String>> = mapOf(
        "stop" to listOf("mira", "nyarara", "imbomira", "regai", "chinyarara", "imbonyarara"),
        "repeat" to listOf("dzokorora", "taura zvakare", "dzokorora izvozvo", "dzokororai", "chiiko", "wati chii"),
        "help" to listOf("batsira", "ndibatsire", "ndibatsirei", "unogona kuitei", "ungaitei", "rubatsiro", "ndingati chii"),
        "confirm" to listOf("simbisa", "simbisai"),
        "cancel" to listOf("kanzura", "kanzurai", "regedza"),
        "time" to listOf("inguva yei", "ndeipi nguva", "nguva yakadii", "inguva ngani", "nguva", "ndiudze nguva"),
        "date" to listOf("nhasi ndezvipi", "zuva ranhasi", "nhasi izuva ripi", "nhasi ndiriini", "zuva"),
        "battery" to listOf("bhatiri", "bhatiri rakadii", "bhatiri rasara rakawanda sei", "bhatiri riri papi", "bhatiri rasara"),
        "volume_up" to listOf("wedzera izwi", "kwidza izwi", "simudza izwi", "wedzera ruzha"),
        "volume_down" to listOf("deredza izwi", "dzikisa izwi", "deredza ruzha"),
        "mute" to listOf("dzima izwi", "nyararisa", "dzima ruzha"),
        "wifi" to listOf("wifi", "internet iri kushanda here", "ndakabatana here", "internet"),
        "read_title" to listOf("verenga musoro", "ndiri pai", "ndiri kupi", "ndiri muapp ipi"),
        "focused" to listOf("ndiri pachii", "chii chakasarudzwa"),
        "read_screen" to listOf("verenga skrini", "verenga pachiratidziri", "ndiverengere skrini", "ndiverengere zviri pachiratidziri", "verenga peji", "ndiverengere peji", "chii chiri pachiratidziri", "chii chiri pa skrini"),
        "list_buttons" to listOf("verenga mabhatani", "mabhatani ndeapi", "ndiverengere mabhatani"),
        "next" to listOf("chinotevera", "zvinotevera", "inotevera", "enda kune chinotevera"),
        "previous" to listOf("chakapfuura", "zvakapfuura", "chekumashure"),
        "scroll_down" to listOf("dzika", "enda pasi", "burukira pasi", "dzikira pasi"),
        "scroll_up" to listOf("kwira", "enda kumusoro", "kwira kumusoro"),
        "back" to listOf("dzokera shure", "dzokera", "enda shure"),
        "home" to listOf("enda kumba", "kumba", "skrini yekutanga"),
        "mode_hybrid" to listOf("rega ndishandise foni", "regai ndishandise foni", "ndoda kushandisa foni ndega", "ndichazviita ndega", "bvai munzira"),
        "mode_smart" to listOf("itai imi", "ita iwe", "dzokai", "ndapedza", "tora foni"),
        "mode_quiet" to listOf("ramba wakanyarara", "rambai makanyarara", "nyarara zvachose"),
        "show_numbers" to listOf("ratidza nhamba", "ndiratidze nhamba", "ratidzai nhamba"),
        "more_numbers" to listOf("dzimwe nhamba", "ndiratidze dzimwe", "dzimwe"),
        "sight" to listOf("tsanangura zvakandipoteredza", "ndiudze zvakandipoteredza", "chii chiri pamberi pangu", "chii chiri pedyo neni", "tarisa uone", "unoonei", "tarisa kamera"),
        "sight_light" to listOf("mwenje wakabatidzwa here", "kwakasviba here", "pane chiedza here"),
        "mode_which" to listOf("ndeipi mode", "muri mumode ipi", "mode ipi"),
        "mode_reader" to listOf("verenga pandinofamba", "verenga zvese zvandinosvika", "screen reader mode"),
        "mode_voice_access" to listOf("ndichadzvanya nezwi", "voice access mode"),
        "key_copy" to listOf("kopa", "kopai", "kopa izvi"),
        "key_paste" to listOf("peista", "isa pano", "namira"),
        "key_select_all" to listOf("sarudza zvese", "sarudza zvose"),
        "notifications" to listOf("verenga zviziviso", "zviziviso", "ndiratidze zviziviso"),
    )
    val SN_SLOTS: List<Pair<String, List<String>>> = listOf(
        "open_app" to listOf("vhura", "vura", "vhurai", "tanga"),
        "click" to listOf("dzvanya", "baya", "sarudza", "dzvanyai"),
        "type" to listOf("nyora", "nyorai"),
        "call" to listOf("fonera", "ridza runhare kuna"),
    )

    // --- Ndebele: small closed set
    val ND_FIXED: Map<String, List<String>> = mapOf(
        "stop" to listOf("yima", "thula", "yima kancane"),
        "repeat" to listOf("phinda", "phinda futhi", "uthini"),
        "help" to listOf("nceda", "ngincede", "ungenzani"),
        "confirm" to listOf("qinisekisa"),
        "time" to listOf("yisikhathi bani", "isikhathi"),
        "date" to listOf("lamuhla ngubani", "usuku lwalamuhla"),
        "battery" to listOf("ibhetri", "ibhetri injani"),
        "read_screen" to listOf("funda isikrini", "ngifundela isikrini"),
        "read_title" to listOf("funda isihloko", "ngingaphi"),
        "volume_up" to listOf("khulisa ilizwi"), "volume_down" to listOf("nciphisa ilizwi"), "mute" to listOf("cima ilizwi"),
        "scroll_down" to listOf("yehla"), "scroll_up" to listOf("khwela"),
        "back" to listOf("buyela emuva", "emuva"), "home" to listOf("iya ekhaya", "ekhaya"),
        "mode_hybrid" to listOf("ake ngisebenzise ifoni", "ngizazenzela", "ngifuna ukusebenzisa ifoni ngokwami"),
        "mode_smart" to listOf("thatha wena", "yenza wena", "sengiqedile"),
        "mode_quiet" to listOf("thula njalo", "hlala uthule"),
        "show_numbers" to listOf("tshengisa izinombolo", "ngitshengisa izinombolo"),
        "more_numbers" to listOf("ezinye izinombolo", "ezinye"),
        "sight" to listOf("chaza okungizungezileyo", "kukhona bani phambi kwami", "ubonani", "khangela ngekhamera"),
        "mode_which" to listOf("yimuphi umode", "ukuyiphi imode"),
        "mode_reader" to listOf("funda njengoba ngihamba"),
        "mode_voice_access" to listOf("ngizacindezela ngelizwi"),
        "key_copy" to listOf("khophela", "khopa"),
        "key_paste" to listOf("namathisela"),
        "key_select_all" to listOf("khetha konke"),
        "notifications" to listOf("funda izaziso", "izaziso"),
    )
    val ND_SLOTS: List<Pair<String, List<String>>> = listOf(
        "open_app" to listOf("vula"), "click" to listOf("cindezela"), "type" to listOf("bhala"), "call" to listOf("fonela"),
    )

    /** A fixed phrase in [language] (English if missing), with {placeholders} filled. */
    fun say(id: String, language: LanguageMode, vararg args: Pair<String, Any?>): String {
        val table = PHRASES[id] ?: return id
        var text = table[language] ?: table.getValue(EN)
        for ((k, v) in args) text = text.replace("{$k}", v?.toString() ?: "")
        return text
    }
}

private const val Privacy_REFUSE = "For your safety I won't type into a password field. Please type it yourself."
