"""Offline command phrases: every reply and command word of the offline brain, in English, Shona
and Ndebele (brain/offline/commands.py uses them).

Native-speaker review wanted: Shona and Ndebele here are first drafts. Change the text freely;
keep the keys, the {placeholders} and the list shapes.
"""

from __future__ import annotations

from src.core.contracts import LanguageMode

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


# =========================================================================== replies
PHRASES: dict[str, dict[LanguageMode, str]] = {
    "help": {
        EN: "I can open, close and switch apps, read the screen or the window title, list buttons and "
            "links, click things by name, type, press keys, scroll, and tell you the time, date and "
            "battery. I can also open your Documents, Downloads or Desktop, and find files.",
        SN: "Ndinogona kuvhura, kuvhara nekuchinja maapp, kuverenga skrini kana musoro wehwindo, "
            "kuverenga mabhatani nemalinks, kudzvanya zvinhu nezita, kunyora, nekukuudza nguva, zuva "
            "nebhatiri. Ndinogona zvakare kuvhura Documents, Downloads kana Desktop, uye kutsvaga mafaira.",
        ND: "Ngingavula, ngivale, ngintshintshe ama-app, ngifunde isikrini kumbe isihloko sewindi, "
            "ngicindezele izinto ngebizo, ngibhale, ngikutshele isikhathi, ilanga lebhetri. Ngingavula "
            "lama-Documents, Downloads kumbe Desktop, ngidinge lamafayili.",
    },
    "offline_help": {
        EN: "I can't do that without the internet. I can open apps, read the screen, click buttons and "
            "tell you the time. Say 'help' for more.",
        SN: "Handikwanisi kuita izvozvo pasina internet. Ndinogona kuvhura maapp, kuverenga skrini, "
            "kudzvanya mabhatani nekukuudza nguva. Taura kuti 'batsira' kuti unzwe zvimwe.",
        ND: "Angikwazi ukukwenza lokho ngaphandle kwe-internet. Ngingavula ama-app, ngifunde isikrini, "
            "ngicindezele izinkinobho, ngikutshele isikhathi. Thi 'nceda' ukuze uzwe okunye.",
    },
    "mode_basic": {
        EN: "I've lost the internet, so I'll stick to basic things for now. Say 'help' to hear what I can do.",
        SN: "Internet yadimbuka, saka ndichaita zvinhu zvakareruka chete parizvino. "
            "Taura kuti 'batsira' kuti unzwe zvandinogona kuita.",
        ND: "I-internet ilahlekile, ngakho ngizakwenza izinto ezilula kuphela okwamanje. "
            "Thi 'nceda' ukuze uzwe engingakwenza.",
    },
    "mode_full": {
        EN: "We're back online.",
        SN: "Tadzokera painternet.",
        ND: "Sesibuyele ku-internet.",
    },
    "nothing_to_repeat": {EN: "I haven't said anything yet.", SN: "Handisati ndataura chinhu.",
                          ND: "Angikakhulumi lutho."},
    "nothing_pending": {EN: "There's nothing waiting for confirmation.",
                        SN: "Hapana chakamirira kusimbiswa.", ND: "Akukho okulindele ukuqinisekiswa."},
    "time": {EN: "It's {time}.", SN: "Inguva {time}.", ND: "Yisikhathi {time}."},
    "date": {EN: "Today is {weekday}, {day} {month} {year}.", SN: "Nhasi i{weekday}, {day} {month} {year}.",
             ND: "Lamuhla ngu{weekday}, {day} {month} {year}."},
    "battery": {EN: "The battery is at {pct} percent{charging}.", SN: "Bhatiri riri pa{pct} muzana{charging}.",
                ND: "Ibhetri ikuma-{pct} ekhulwini{charging}."},
    "charging": {EN: " and charging", SN: ", riri kuchajwa", ND: ", iyashajwa"},
    "no_battery": {EN: "This computer has no battery; it's running on mains power.",
                   SN: "Komputa iyi haina bhatiri; iri kushandisa magetsi.",
                   ND: "Le khompyutha kayilabhetri; isebenzisa ugesi."},
    "volume_up": {EN: "Volume up.", SN: "Ndawedzera izwi.", ND: "Ngikhulise ilizwi."},
    "volume_down": {EN: "Volume down.", SN: "Ndaderedza izwi.", ND: "Ngehlise ilizwi."},
    "mute": {EN: "Sound muted. Say 'mute' again to unmute.", SN: "Ndadzima izwi. Taura kuti 'dzima izwi' zvakare kuti ridzoke.",
             ND: "Ngicime ilizwi. Thi 'cima ilizwi' futhi ukuze libuye."},
    "wifi_on": {EN: "Wi-Fi is connected to {ssid}.", SN: "Wi-Fi yakabatana ne{ssid}.",
                ND: "I-Wi-Fi ixhumene le-{ssid}."},
    "wifi_off": {EN: "Wi-Fi is not connected.", SN: "Wi-Fi haina kubatana.", ND: "I-Wi-Fi kayixhumananga."},
    "wifi_unknown": {EN: "I couldn't check the Wi-Fi.", SN: "Handina kukwanisa kutarisa Wi-Fi.",
                     ND: "Angikwazanga ukuhlola i-Wi-Fi."},
    "opened": {EN: "I've opened {label}. What would you like to do in it?",
               SN: "Ndavhura {label}. Munoda kuitei mairi?",
               ND: "Ngivule i-{label}. Ufuna ukwenzani kuyo?"},
    "open_failed": {EN: "Sorry, I couldn't open {label}.", SN: "Ndine urombo, handina kukwanisa kuvhura {label}.",
                    ND: "Uxolo, angikwazanga ukuvula i-{label}."},
    "closed": {EN: "Closed {label}.", SN: "Ndavhara {label}.", ND: "Ngivale i-{label}."},
    "not_running": {EN: "{label} isn't open.", SN: "{label} haina kuvhurwa.", ND: "I-{label} kayivulekanga."},
    "switched": {EN: "Now in {label}.", SN: "Zvino tiri mu{label}.", ND: "Khathesi sise-{label}."},
    "not_found": {EN: "I couldn't find '{name}' on this screen.", SN: "Handina kuwana '{name}' pachiratidziri ichi.",
                  ND: "Angitholanga u-'{name}' kulesi sikrini."},
    "no_window": {EN: "I can't see a window to work with.", SN: "Handisi kuona hwindo rekushandisa.",
                  ND: "Angiboni iwindi engingasebenzisa."},
    "empty_screen": {EN: "I can't read any text in this window.", SN: "Handisi kukwanisa kuverenga chinyorwa muhwindo rino.",
                     ND: "Angikwazi ukufunda umbhalo kuleli windi."},
    "none_of": {EN: "I don't see any {what} here.", SN: "Handisi kuona {what} pano.", ND: "Angiboni {what} lapha."},
    "end_of_list": {EN: "That's the last item.", SN: "Ndicho chinhu chekupedzisira.", ND: "Yiyo into yokucina."},
    "start_of_list": {EN: "That's the first item.", SN: "Ndicho chinhu chekutanga.", ND: "Yiyo into yokuqala."},
    "app_on_page": {EN: "{app}, on {page}", SN: "{app}, pane {page}", ND: "{app}, kulo {page}"},
    "typed": {EN: "Typed: {text}", SN: "Ndanyora: {text}", ND: "Ngibhalile: {text}"},
    "no_password_typing": {EN: "For your safety I won't type into a password field. Please type it yourself.",
                           SN: "Nekuda kwekuchengetedzeka kwenyu, handinyore mubhokisi repassword. Ndapota nyorai imi.",
                           ND: "Ukuze uvikeleke, angibhali ebhokisini lephasiwedi. Ngicela ubhale wena."},
    "pressed": {EN: "Pressed {key}.", SN: "Ndadzvanya {key}.", ND: "Ngicindezele u-{key}."},
    "cant_press": {EN: "I can't press {key} here. Try a key like enter, tab, or control s.",
                   SN: "Handikwanise kudzvanya {key} pano. Edzai kiyi yakaita se enter, tab, kana control s.",
                   ND: "Angikwazi ukucindezela u-{key} lapha. Zama u-enter, u-tab, kumbe u-control s."},
    "scrolled_down": {EN: "Scrolled down.", SN: "Ndadzika.", ND: "Ngehlile."},
    "scrolled_up": {EN: "Scrolled up.", SN: "Ndakwira.", ND: "Ngenyukile."},
    "folder_open": {EN: "I've opened your {name} folder. Shall I read out what's in it?",
                    SN: "Ndavhura folder ye{name}. Ndiverenge zviri mairi here?",
                    ND: "Ngivule i-folder ye-{name}. Ngifunde okukuyo?"},
    "folder_items": {EN: "The first {n} things in it are: {names}. Say 'open the first one', or ask me to find a file.",
                     SN: "Zvinhu {n} zvekutanga zviri mairi ndezvi: {names}. Taura kuti 'vhura yekutanga', kana kuti nditsvage faira.",
                     ND: "Izinto ezingu-{n} zokuqala kuyo yilezi: {names}. Yithi 'vula eyokuqala', kumbe ngidinge ifayili."},
    "folder_empty": {EN: "Your {name} folder is empty.", SN: "Folder ye{name} haina chinhu.",
                     ND: "I-folder ye-{name} ayilalutho."},
    # Access modes (control/offline/access/profiles.py). Mode names stay in English: they are what
    # the user says to switch ("hybrid mode"). Every reply ends with what the user can do next.
    "profile_quiet": {
        EN: "Okay, I'll stay quiet unless you talk to me. Hold Ctrl and Space whenever you need me.",
        SN: "Zvakanaka, ndichanyarara kusvika mataura neni. Batai Ctrl ne Space pamunondida.",
        ND: "Kulungile, ngizathula ungakhulumi lami. Bamba u-Ctrl lo-Space nxa ungidinga.",
    },
    "profile_voice_access": {
        EN: "Voice access mode. You drive by voice: say 'show numbers', then a number, or 'copy', 'paste', "
            "'go back'. I won't click anything by myself.",
        SN: "Voice access mode. Munoshandisa komputa nezwi: taurai kuti 'show numbers', mozotaura nhamba, "
            "kana kuti 'copy', 'paste', 'go back'. Handidzvanye chinhu ndega.",
        ND: "Voice access mode. Usebenzisa ikhompyutha ngelizwi: thi 'show numbers', ubusuthi inombolo, "
            "kumbe 'copy', 'paste', 'go back'. Angizucindezela lutho ngokwami.",
    },
    "profile_reader": {
        EN: "Screen reader mode. I'll read new windows, and wherever the focus goes as you press Tab and "
            "the arrows. Say 'next heading' or 'where am I' any time.",
        SN: "Screen reader mode. Ndichaverenga mahwindo matsva, nepanenge pane focus pamunodzvanya Tab "
            "nemaarrow. Taurai kuti 'next heading' kana kuti 'ndiri kupi' chero nguva.",
        ND: "Screen reader mode. Ngizafunda amawindi amatsha, lalapho i-focus ikhona ngesikhathi ucindezela "
            "u-Tab lama-arrow. Thi 'next heading' kumbe 'ngingaphi' noma nini.",
    },
    "profile_hybrid": {
        EN: "Okay, the computer is yours. I've moved to the corner and I'll read what changes as you go. "
            "Say 'show numbers' to click by voice, or 'you take over' when you want me back.",
        SN: "Zvakanaka, komputa ndeyenyu. Ndaenda kukona uye ndichaverenga zvinochinja. Taurai kuti "
            "'show numbers' kudzvanya nezwi, kana kuti 'itai imi' pamunoda kuti ndidzoke.",
        ND: "Kulungile, ikhompyutha ngeyakho. Sengiye ekhoneni, ngizafunda okutshintshayo. Thi "
            "'show numbers' ukucindezela ngelizwi, kumbe 'thatha wena' nxa ufuna ngibuye.",
    },
    "profile_smart": {
        EN: "I'm back in smart mode. Tell me what you'd like done and I'll do it.",
        SN: "Ndadzoka ku smart mode. Ndiudzei zvamunoda kuti ndiite.",
        ND: "Sengibuyele ku-smart mode. Ngitshele ofuna ngikwenze.",
    },
    "profile_which": {
        EN: "I'm in {mode} mode. You can say quiet, voice access, screen reader, hybrid or smart.",
        SN: "Ndiri pa {mode} mode. Munogona kuti quiet, voice access, screen reader, hybrid kana smart.",
        ND: "Ngiku-{mode} mode. Ungathi quiet, voice access, screen reader, hybrid kumbe smart.",
    },
    "hands_on_ask": {
        EN: "I noticed you moving the mouse. Would you like to use the computer yourself? Say yes and I'll step back.",
        SN: "Ndaona muchifambisa mouse. Munoda kushandisa komputa imi pachenyu here? Taurai kuti hongu ndichabva munzira.",
        ND: "Ngibone uhambisa i-mouse. Uyafuna ukusebenzisa ikhompyutha wena ngokwakho? Thi yebo ngizasuka endleleni.",
    },
    "okay": {EN: "Okay. What would you like to do instead?", SN: "Zvakanaka. Munoda kuitei?",
             ND: "Kulungile. Ufuna ukwenzani?"},
    "files_found": {EN: "I found {n}: {names}. Say 'open the first one' to open it.",
                    SN: "Ndawana {n}: {names}. Taura kuti 'vhura yekutanga' kuti ndiivhure.",
                    ND: "Ngithole {n}: {names}. Thi 'vula eyokuqala' ukuze ngiyivule."},
    "no_files": {EN: "I couldn't find a file called {name}.", SN: "Handina kuwana faira rinonzi {name}.",
                 ND: "Angitholanga ifayili elithiwa {name}."},
    "no_results": {EN: "Ask me to find a file first.", SN: "Tanga wandikumbira kutsvaga faira.",
                   ND: "Qala ungicele ukudinga ifayili."},
    "file_opened": {EN: "Opened {name}.", SN: "Ndavhura {name}.", ND: "Ngivule u-{name}."},
    "windows_open": {EN: "Open windows: {names}.", SN: "Mahwindo akavhurwa: {names}.",
                     ND: "Amawindi avuliweyo: {names}."},
    "title": {EN: "You're in {title}.", SN: "Muri mu{title}.", ND: "Use-{title}."},
    "focused": {EN: "Focus is on {name}, {kind}.", SN: "Makasarudza {name} ({kind}).",
                ND: "Ukhethe u-{name} ({kind})."},
    "focus_unknown": {EN: "I can't tell what has focus.", SN: "Handizivi kuti chii chakasarudzwa.",
                      ND: "Angazi ukuthi yini ekhethiweyo."},
}

WEEKDAYS = {
    EN: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    SN: ["Muvhuro", "Chipiri", "Chitatu", "China", "Chishanu", "Mugovera", "Svondo"],
    ND: ["Mvulo", "Lwesibili", "Lwesithathu", "Lwesine", "Lwesihlanu", "Mgqibelo", "Sonto"],
}
MONTHS = {
    EN: ["January", "February", "March", "April", "May", "June", "July", "August", "September",
         "October", "November", "December"],
    SN: ["Ndira", "Kukadzi", "Kurume", "Kubvumbi", "Chivabvu", "Chikumi", "Chikunguru", "Nyamavhuvhu",
         "Gunyana", "Gumiguru", "Mbudzi", "Zvita"],
    ND: ["Masingana", "Nhlolanja", "Mbimbitho", "Mabasa", "Nkwenkwezi", "Nhlangula", "Ntulikazi",
         "Ncwabakazi", "Mpandula", "Mfumfu", "Lwezi", "Zibandlela"],
}


# =========================================================================== command words
# --- Shona: closed vocabulary, fuzzy matched (offline raw text)
SN_FIXED: dict[str, list[str]] = {
    "stop": ["mira", "nyarara", "imbomira", "regai", "chinyarara", "imbonyarara"],
    "repeat": ["dzokorora", "taura zvakare", "dzokorora izvozvo", "dzokororai", "chiiko", "wati chii"],
    "help": ["batsira", "ndibatsire", "ndibatsirei", "unogona kuitei", "ungaitei", "rubatsiro", "ndingati chii"],
    "confirm": ["simbisa", "simbisai"],
    "cancel": ["kanzura", "kanzurai", "regedza"],
    "time": ["inguva yei", "ndeipi nguva", "nguva yakadii", "inguva ngani", "nguva", "ndiudze nguva"],
    "date": ["nhasi ndezvipi", "zuva ranhasi", "nhasi izuva ripi", "nhasi ndiriini", "zuva"],
    "battery": ["bhatiri", "bhatiri rakadii", "bhatiri rasara rakawanda sei", "bhatiri riri papi", "bhatiri rasara"],
    "volume_up": ["wedzera izwi", "kwidza izwi", "simudza izwi", "wedzera ruzha"],
    "volume_down": ["deredza izwi", "dzikisa izwi", "deredza ruzha"],
    "mute": ["dzima izwi", "nyararisa", "dzima ruzha"],
    "wifi": ["wifi", "internet iri kushanda here", "ndakabatana here", "internet"],
    "whats_open": ["chii chakavhurwa", "zvakavhurwa ndezvipi", "mahwindo akavhurwa", "chii chiri kushanda"],
    "read_title": ["verenga musoro", "ndiri pahwindo ripi", "ndiri kupi", "ndiri muapp ipi"],
    "focused": ["ndiri pachii", "chii chakasarudzwa"],
    "read_screen": ["verenga skrini", "verenga pachiratidziri", "ndiverengere skrini", "ndiverengere zviri pachiratidziri",
                    "verenga peji", "ndiverengere peji", "chii chiri pachiratidziri", "chii chiri pa skrini"],
    "list_buttons": ["verenga mabhatani", "mabhatani ndeapi", "ndiverengere mabhatani"],
    "list_links": ["verenga malinks", "malinks ndeapi", "ndiverengere malinks"],
    "next": ["chinotevera", "zvinotevera", "inotevera", "enda kune chinotevera"],
    "previous": ["chakapfuura", "zvakapfuura", "dzokera shure", "chekumashure"],
    "scroll_down": ["dzika", "enda pasi", "burukira pasi", "dzikira pasi"],
    "scroll_up": ["kwira", "enda kumusoro", "kwira kumusoro"],
    "close_window": ["vhara hwindo", "vhara izvi", "vhara"],
    "open_documents": ["vhura documents", "vhura magwaro"],
    "open_downloads": ["vhura downloads", "vhura zvawakadhaunirodha"],
    "open_desktop": ["vhura desktop"],
    # access modes and voice access (control/offline/access)
    "mode_hybrid": ["rega ndishandise komputa", "regai ndishandise komputa", "ndoda kushandisa komputa ndega",
                    "ndichazviita ndega", "ndichashandisa komputa ndega", "bvai munzira"],
    "mode_smart": ["itai imi", "ita iwe", "dzokai", "ndapedza", "tora komputa"],
    "mode_quiet": ["ramba wakanyarara", "rambai makanyarara", "nyarara zvachose"],
    "show_numbers": ["ratidza nhamba", "ndiratidze nhamba", "ratidzai nhamba"],
    "sight": ["tsanangura zvakandipoteredza", "ndiudze zvakandipoteredza", "chii chiri pamberi pangu",
              "chii chiri pedyo neni", "tarisa uone", "unoonei", "ndiri kupi chaipo", "tarisa kamera"],
    "mode_which": ["ndeipi mode", "muri mumode ipi", "iri mumode ipi", "mode ipi", "ndiri mumode ipi"],
    "mode_reader": ["verenga pandinofamba", "verenga zvese zvandinosvika", "screen reader mode"],
    "mode_voice_access": ["ndichadzvanya nezwi", "ndichashandisa izwi kudzvanya", "voice access mode"],
    "more_numbers": ["dzimwe nhamba", "ndiratidze dzimwe", "dzimwe"],
    "hide_numbers": ["bvisa nhamba", "dzima nhamba"],
    "activate": ["dzvanya icho", "dzvanya ichocho", "vhura icho"],
    "key_save": ["chengetedza", "chengetedzai", "sevha", "sevhai", "chengeta basa"],
    "key_new_tab": ["tab itsva", "vhura tab itsva", "peji itsva"],
    "key_copy": ["kopa", "kopai", "kopa izvi"],
    "key_paste": ["peista", "isa pano", "namira"],
    "key_undo": ["dzosera", "dzosa", "dzosera shure"],
    "key_select_all": ["sarudza zvese", "sarudza zvose"],
}
SN_SLOTS: list[tuple[str, tuple[str, ...]]] = [
    ("open_app", ("vhura", "vura", "vhurai", "tanga")),
    ("close_app", ("vhara", "vharai")),
    ("switch_app", ("enda ku", "enda kwa", "chinja ku")),
    ("press_key", ("tinya", "tinya kiyi")),
    ("click", ("dzvanya", "baya", "sarudza", "dzvanyai")),
    ("type", ("nyora", "nyorai")),
    ("find_file", ("tsvaga faira", "tsvaga file", "tsvaga")),
]
# --- Ndebele: small closed set (typed, offline; there is no Ndebele speech recognition offline)
ND_FIXED: dict[str, list[str]] = {
    "stop": ["yima", "thula", "yima kancane"],
    "repeat": ["phinda", "phinda futhi", "uthini"],
    "help": ["nceda", "ngincede", "ungenzani"],
    "time": ["yisikhathi bani", "isikhathi"],
    "date": ["lamuhla ngubani", "usuku lwalamuhla"],
    "battery": ["ibhetri", "ibhetri injani"],
    "read_screen": ["funda isikrini", "ngifundela isikrini"],
    "read_title": ["funda isihloko", "ngingaphi"],
    "volume_up": ["khulisa ilizwi"], "volume_down": ["nciphisa ilizwi"], "mute": ["cima ilizwi"],
    "scroll_down": ["yehla"], "scroll_up": ["khwela"],
    "mode_hybrid": ["ake ngisebenzise ikhompyutha", "ngizazenzela", "ngifuna ukusebenzisa ikhompyutha ngokwami"],
    "mode_smart": ["thatha wena", "yenza wena", "sengiqedile"],
    "mode_quiet": ["thula njalo", "hlala uthule"],
    "show_numbers": ["tshengisa izinombolo", "ngitshengisa izinombolo"],
    "sight": ["chaza okungizungezileyo", "kukhona bani phambi kwami", "ubonani", "khangela ngekhamera"],
    "mode_which": ["yimuphi umode", "ukuyiphi imode"],
    "mode_reader": ["funda njengoba ngihamba"],
    "mode_voice_access": ["ngizacindezela ngelizwi"],
    "more_numbers": ["ezinye izinombolo", "ezinye"],
    "hide_numbers": ["susa izinombolo"],
    "activate": ["cindezela yona", "vula yona"],
    "key_save": ["gcina", "londoloza", "seyva"],
    "key_new_tab": ["ithebhu entsha"],
    "key_copy": ["khophela", "khopa"],
    "key_paste": ["namathisela"],
    "key_undo": ["buyisela"],
    "key_select_all": ["khetha konke"],
}
ND_SLOTS: list[tuple[str, tuple[str, ...]]] = [
    ("open_app", ("vula",)), ("close_app", ("vala",)), ("click", ("cindezela",)), ("type", ("bhala",)),
]
