"""Shona and Ndebele for the replies the access layer, the actions and the offline eyes build.

Those modules may not import this one, so they build each reply as a ``core.phrases.Phrase``: the
English text plus a phrase id and its values. ``render(text, language)`` looks the id up here and
fills the same values in, offline and instantly. The app calls it before falling back to the
translator, so a Shona user hears Shona even with no internet.

Rules for these tables (data, for native-speaker review):
- Same ``{names}`` as the English text; a translation may leave a value out, never invent one.
- Names read off the screen (buttons, files, windows) stay as they are.
- Commands in quotes are the ones that work in that language ('ratidza nhamba', 'ndiri kupi').
  Where a language has no word for a command yet ('next heading'), the English command is kept.
- A Phrase with no row here (or a row missing a language) is never half-translated: ``render``
  returns None and the app uses the translator, or the English voice.
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.core.phrases import Phrase

SN, ND = LanguageMode.SN, LanguageMode.ND

# --------------------------------------------------------------------------- control: the access layer
_ACCESS: dict[str, dict[LanguageMode, str]] = {
    "failed": {SN: "Ndine urombo, hazvina kushanda. Edzai zvakare, kana kuti mutaure neimwe nzira.",
               ND: "Uxolo, akusebenzanga. Zama futhi, kumbe ukutsho ngenye indlela."},
    "nothing_to_click": {SN: "Handioni chinhu chekudzvanya pahwindo rino. Taurai kuti 'ndiri kupi' kuti munzwe zviripo.",
                         ND: "Angiboni lutho olungacindezelwa kuleli windi. Yithi 'ngingaphi' ukuzwa okukhona."},
    "numbers_intro": {SN: "Pane zvinhu {n} zvamunogona kudzvanya.", ND: "Kulezinto ezingu-{n} ongazicindezela."},
    "numbered": {SN: "{n}, {what}", ND: "{n}, {what}"},
    "numbers_list": {SN: "{listed}. Taurai nhamba kuti ndidzvanye.", ND: "{listed}. Tsho inombolo ukuze ngiyicindezele."},
    "numbers_more": {SN: "Taurai kuti 'dzimwe nhamba' kuti munzwe dzasara.",
                     ND: "Yithi 'ezinye izinombolo' ukuzwa ezisele."},
    "numbers_all": {SN: "Ndidzo dzese. Taurai kuti 'dzvanya' nenhamba kuti musarudze.",
                    ND: "Yizo zonke. Yithi 'cindezela' lenombolo ukukhetha."},
    "numbers_off": {SN: "Zvakanaka, nhamba dzabviswa.", ND: "Kulungile, izinombolo sezisusiwe."},
    "numbers_first": {SN: "Tangai mati 'ratidza nhamba', mozosarudza nhamba.",
                      ND: "Qala uthi 'tshengisa izinombolo', ubusukhetha inombolo."},
    "no_number": {SN: "Hapana nhamba {n}. Sarudzai pakati pe1 ne{top}.",
                  ND: "Ayikho inombolo {n}. Khetha phakathi kuka-1 lo-{top}."},
    "click_gone": {SN: "Handichawani {what}; skrini yachinja. Taurai kuti 'ratidza nhamba' kuti munzwe zviripo zvino.",
                   ND: "Angisayitholi i-{what}; isikrini sesintshintshile. Yithi 'tshengisa izinombolo' ukuzwa "
                       "okukhona khathesi."},
    "cant_click": {SN: "Handikwanise kudzvanya zvinhu pakombiyuta ino izvozvi.",
                   ND: "Angikwazi ukucindezela izinto kulekhompyutha khathesi."},
    "click_failed": {SN: "Handina kukwanisa kudzvanya {what}.", ND: "Angikwazanga ukucindezela i-{what}."},
    "try_numbers": {SN: "Taurai kuti 'ratidza nhamba' kuti muedze zvakare.",
                    ND: "Yithi 'tshengisa izinombolo' ukuzama futhi."},
    "clicked": {SN: "Ndadzvanya {name}. Toita chii zvino?", ND: "Sengicindezele u-{name}. Kulandela ini?"},
    "cant_read": {SN: "Handikwanise kuverenga hwindo iri izvozvi.", ND: "Angikwazi ukufunda leli windi khathesi."},
    "none_of_kind": {SN: "Hapana {kinds} pahwindo rino.", ND: "Akula {kinds} kuleli windi."},
    "nav_first": {SN: "Ichi ndicho chekutanga. {what}, {i} pa{n}.", ND: "Le yiyo yokuqala. {what}, {i} ku-{n}."},
    "nav_last": {SN: "Ichi ndicho chekupedzisira. {what}, {i} pa{n}.", ND: "Le yiyo yokucina. {what}, {i} ku-{n}."},
    "nav_at": {SN: "{what}, {i} pa{n}.", ND: "{what}, {i} ku-{n}."},
    "click_it_hint": {SN: "Taurai kuti 'dzvanya icho' kuti ndichivhure.", ND: "Yithi 'cindezela yona' ukuyivula."},
    "no_shortcuts": {SN: "Handikwanise kushandisa makiyi emapfupi pakombiyuta ino izvozvi.",
                     ND: "Angikwazi ukusebenzisa izinqamuleli zekhibhodi kulekhompyutha khathesi."},
    "shortcut_failed": {SN: "Kiyi iyoyo haina kushanda pahwindo rino.",
                        ND: "Leso sinqamuleli asisebenzanga kuleli windi."},
    "save_window": {SN: "Hwindo rekuchengetedza rabuda. Taurai kuti 'ndiri kupi' kuti murinzwe, kana 'ratidza nhamba'.",
                    ND: "Kuvuleke iwindi lokugcina. Yithi 'ngingaphi' ukulizwa, kumbe 'tshengisa izinombolo'."},
    "not_saved": {SN: "Ndadzvanya save, asi hazviratidzi kuti zvachengetwa. Taurai kuti 'ndiri kupi' kuti mutarise.",
                  ND: "Ngicindezele u-save, kodwa akubonakali kugciniwe. Yithi 'ngingaphi' ukuhlola."},
    "shortcut_copy": {SN: "Ndakopa.", ND: "Ngikhophile."},
    "shortcut_paste": {SN: "Ndaisa.", ND: "Nginamathiselile."},
    "shortcut_cut": {SN: "Ndadimbura.", ND: "Ngisikile."},
    "shortcut_undo": {SN: "Ndadzosera.", ND: "Ngibuyisele emuva."},
    "shortcut_redo": {SN: "Ndadzorera zvakare.", ND: "Ngiphinde ngakwenza."},
    "shortcut_select_all": {SN: "Zvese zvasarudzwa.", ND: "Konke kukhethiwe."},
    "shortcut_save": {SN: "Zvachengetwa.", ND: "Kugciniwe."},
    "shortcut_find": {SN: "Bhokisi rekutsvaga rakavhurika. Nditsvage chii?", ND: "Ibhokisi lokudinga livulekile. Ngidinge ini?"},
    "shortcut_new_tab": {SN: "Ndavhura tab itsva. Toita chii?", ND: "Ngivule ithebhu entsha. Kulandela ini?"},
    "shortcut_close_tab": {SN: "Tab yavharwa.", ND: "Ithebhu ivaliwe."},
    "shortcut_next_tab": {SN: "Tab inotevera.", ND: "Ithebhu elandelayo."},
    "shortcut_previous_tab": {SN: "Tab yapfuura.", ND: "Ithebhu edlulileyo."},
    "shortcut_back": {SN: "Ndiri kudzokera shure.", ND: "Ngibuyela emuva."},
    "shortcut_forward": {SN: "Ndiri kuenda mberi.", ND: "Ngiya phambili."},
    "shortcut_refresh": {SN: "Ndiri kuvandudza peji.", ND: "Ngivuselela ikhasi."},
    "shortcut_zoom_in": {SN: "Ndakudza.", ND: "Ngikhulisile."},
    "shortcut_zoom_out": {SN: "Ndadzikisa.", ND: "Nginciphisile."},
    "shortcut_switch_window": {SN: "Ndachinja hwindo.", ND: "Ngintshintshe iwindi."},
    "shortcut_show_desktop": {SN: "Heino desktop.", ND: "Nansi i-desktop."},
    "named": {SN: "{kind} {name}", ND: "{kind} {name}"},
    "unnamed": {SN: "{kind} isina zita", ND: "{kind} engelabizo"},
    "unsaved": {SN: "{page} (hazvisati zvachengetwa)", ND: "{page} (akukagcinwa)"},
    "where_no_window": {SN: "Handizivi kuti muri pahwindo ripi izvozvi. Edzai kudzvanya pahwindo, kana mutaure kuti "
                            "'enda ku' nezita reapp.",
                        ND: "Angazi ukuthi ukuliphi iwindi khathesi. Zama ukucindezela iwindi, kumbe uthi 'switch to' "
                            "lebizo le-app."},
    "where_app_page": {SN: "Muri mu{app}, pane {page}.", ND: "Use-{app}, ku-{page}."},
    "where_app": {SN: "Muri mu{app}.", ND: "Use-{app}."},
    "dialog_open_says": {SN: "Pane hwindo remubvunzo: {said}", ND: "Kuvuleke iwindi lombuzo: {said}"},
    "dialog_open": {SN: "Pane hwindo remubvunzo.", ND: "Kuvuleke iwindi lombuzo."},
    "choices": {SN: "Zvamunogona kusarudza: {choices}.", ND: "Ongakukhetha: {choices}."},
    "dialog_hint": {SN: "Taurai kuti 'dzvanya' nesarudzo, kana 'ratidza nhamba'.",
                    ND: "Yithi 'cindezela' lokukhethayo, kumbe 'tshengisa izinombolo'."},
    "focus_named": {SN: "Makasarudza {kind} {name}.", ND: "Ukhethe {kind} {name}."},
    "focus_unnamed": {SN: "Makasarudza {kind}.", ND: "Ukhethe {kind}."},
    "count_one": {SN: "{kind} {n}", ND: "{kind} {n}"},
    "count_many": {SN: "{kinds} {n}", ND: "{kinds} {n}"},
    "there_are_like": {SN: "Pane {summary}, zvakaita se {examples}.", ND: "Kukhona {summary}, njengo {examples}."},
    "there_are": {SN: "Pane {summary}.", ND: "Kukhona {summary}."},
    "it_says": {SN: "Zvinoti: {said}", ND: "Kuthi: {said}"},
    "where_hint": {SN: "Taurai kuti 'ratidza nhamba' kuti musarudze chinhu, 'verenga peji' kuti munzwe zvese, kana kuti "
                       "mundiudze zvamunoda kuita.",
                   ND: "Yithi 'tshengisa izinombolo' ukukhetha okuthile, 'funda isikrini' ukuzwa konke, kumbe ungitshele "
                       "ofuna ukukwenza."},
    "window_opened": {SN: "Hwindo ravhurika: {title}.", ND: "Kuvuleke iwindi: {title}."},
    "window_opened_untitled": {SN: "Hwindo idzva ravhurika.", ND: "Kuvuleke iwindi elitsha."},
    "file_box_ready": {SN: "Bhokisi re{box} ragadzirira: taurai kuti 'nyora' nezita, mozoti 'tinya enter'.",
                       ND: "Ibhokisi le-{box} selilungile: yithi 'bhala' lebizo, ubusuthi 'press enter'."},
    "now_in_page": {SN: "Zvino muri mu{app}: {page}.", ND: "Khathesi use-{app}: {page}."},
    "now_in": {SN: "Zvino muri mu{app}.", ND: "Khathesi use-{app}."},
    "join_or": {SN: "{head} kana {last}", ND: "{head} kumbe {last}"},
    "join_and": {SN: "{head}, uye {last}", ND: "{head} lo-{last}"},
    # headings (NVDA H): no Shona / Ndebele command words yet, so the hints keep the English commands
    "heading_level": {SN: "{name}, musoro wedanho {level}", ND: "{name}, isihloko sezinga {level}"},
    "heading": {SN: "{name}, musoro", ND: "{name}, isihloko"},
    "which_level": {SN: "musoro wedanho {level}", ND: "isihloko sezinga {level}"},
    "which_heading": {SN: "musoro", ND: "isihloko"},
    "no_heading_reader": {SN: "Handikwanise kuverenga misoro pahwindo rino.",
                          ND: "Angikwazi ukufunda izihloko kuleli windi."},
    "no_headings_hint": {SN: "Hapana misoro papeji rino. Taurai kuti 'ndiri kupi' kana 'verenga peji'.",
                         ND: "Azikho izihloko kuleli khasi. Yithi 'ngingaphi' kumbe 'funda isikrini'."},
    "no_headings": {SN: "Hapana misoro papeji rino.", ND: "Azikho izihloko kuleli khasi."},
    "no_level_headings": {SN: "Hapana misoro yedanho {level} papeji rino.",
                          ND: "Azikho izihloko zezinga {level} kuleli khasi."},
    "heading_none_before": {SN: "Hapana {which} pamberi peuyu.", ND: "Asikho {which} ngaphambi kwalesi."},
    "heading_top": {SN: "Muri kumusoro. Taurai kuti 'next heading' kuti titange.",
                    ND: "Usephezulu. Yithi 'next heading' ukuqala."},
    "heading_last": {SN: "Uyu ndiwo {which} wekupedzisira. Taurai kuti 'previous heading' kuti mudzokere.",
                     ND: "Lesi yisona {which} sokucina. Yithi 'previous heading' ukubuyela emuva."},
    "heading_at": {SN: "{label}. {i} pa{n}.", ND: "{label}. {i} ku-{n}."},
    "section_hint": {SN: "Taurai kuti 'read this section' kuti munzwe zviri pasi pawo.",
                     ND: "Yithi 'read this section' ukuzwa okungaphansi kwaso."},
    "level_name": {SN: "Danho {level}, {name}", ND: "Izinga {level}, {name}"},
    "listed": {SN: "{listed}.", ND: "{listed}."},
    "and_more": {SN: "Nemamwe {n}.", ND: "Lezinye ezingu-{n}."},
    "headings_one": {SN: "Peji rino rine musoro 1.", ND: "Leli khasi lesihloko esisodwa."},
    "headings_many": {SN: "Peji rino rine misoro {n}.", ND: "Leli khasi lezihloko ezingu-{n}."},
    "headings_hint": {SN: "Taurai kuti 'next heading' kuti mufambe nayo, kana 'heading level 2' kuti musvetuke nedanho.",
                      ND: "Yithi 'next heading' ukuhamba phakathi kwazo, kumbe 'heading level 2' ukweqa ngezinga."},
    "section_first": {SN: "Tangai maenda kumusoro, muchiti 'next heading'. Mozoti 'read this section'.",
                      ND: "Qala uye esihlokweni, ngokuthi 'next heading'. Ubusuthi 'read this section'."},
    "section_unseen": {SN: "Handioni zvinyorwa zviri pasi pe{name} izvozvi. Taurai kuti 'verenga peji' kuti munzwe zvese.",
                       ND: "Angiboni umbhalo ongaphansi kuka-{name} khathesi. Yithi 'funda isikrini' ukuzwa konke."},
    "section_empty": {SN: "Hapana zvinyorwa pasi pe{name}. Taurai kuti 'next heading' kuti tienderere.",
                      ND: "Akulambhalo ngaphansi kuka-{name}. Yithi 'next heading' ukuqhubeka."},
    "section_rest": {SN: "Taurai kuti 'verenga peji' kuti munzwe zvasara.", ND: "Yithi 'funda isikrini' ukuzwa okuseleyo."},
    "section_under": {SN: "Pasi pe{name}: {body}", ND: "Ngaphansi kuka-{name}: {body}"},
}

# What kind of thing an element is (TYPE_WORDS / KIND_PLURALS in the navigator): kind_<word>, kinds_<plural>
_KINDS: dict[str, tuple[str, str]] = {  # English word: (Shona, Ndebele)
    "button": ("bhatani", "inkinobho"), "link": ("link", "ilinki"), "text field": ("bhokisi rekunyora", "ibhokisi lokubhala"),
    "field": ("bhokisi rekunyora", "ibhokisi lokubhala"), "checkbox": ("bhokisi rekusarudza", "ibhokisi lokukhetha"),
    "option": ("sarudzo", "okukhethwayo"), "radio button": ("sarudzo", "okukhethwayo"), "list": ("rondedzero", "uhlu"),
    "menu item": ("chinhu chemenu", "into yemenyu"), "tab": ("tab", "ithebhu"), "text": ("mavara", "umbhalo"),
    "item": ("chinhu", "into"), "page": ("peji", "ikhasi"), "heading": ("musoro", "isihloko"),
    "buttons": ("mabhatani", "izinkinobho"), "links": ("malinks", "amalinki"),
    "text fields": ("mabhokisi ekunyora", "amabhokisi okubhala"), "checkboxes": ("mabhokisi ekusarudza", "amabhokisi okukhetha"),
    "options": ("sarudzo", "okukhethwayo"), "lists": ("marondedzero", "uhlu"), "menu items": ("zvinhu zvemenu", "izinto zemenyu"),
    "tabs": ("matab", "amathebhu"), "texts": ("mavara", "imibhalo"), "items": ("zvinhu", "izinto"), "pages": ("mapeji", "amakhasi"),
}
for _word, (_sn, _nd) in _KINDS.items():
    _key = _word.replace(" ", "_")
    _ACCESS[f"kind_{_key}"] = _ACCESS[f"kinds_{_key}"] = {SN: _sn, ND: _nd}

# --------------------------------------------------------------------------- actions
_ACTIONS: dict[str, dict[LanguageMode, str]] = {
    "couldnt_click_why": {SN: "Handina kukwanisa kudzvanya {name}: {why}.", ND: "Angikwazanga ukucindezela u-{name}: {why}."},
    "covered": {SN: "pane chinhu chakachifukidza pachiratidziri", ND: "kukhona into eyimbozileyo esikrinini"},
}

# --------------------------------------------------------------------------- sight: the offline eyes
_SIGHT: dict[str, dict[LanguageMode, str]] = {
    "sight_no_image": {SN: "Handina kuwana mufananidzo. Tarisai kuti kamera kana skrini zviripo, moedza zvakare.",
                       ND: "Angikutholanga isithombe. Hlola ukuthi ikhamera kumbe isikrini kuyatholakala, ubusuzama futhi."},
    "sight_no_camera": {SN: "Handiwani kamera. Isai imwe, kana muise rubatsiro rwekamera (opencv-python), mozondibvunza "
                            "zvakare. Ndinogona kutarisa skrini yenyu panzvimbo pacho.",
                        ND: "Angiyitholi ikhamera. Faka eyodwa, kumbe ufake usizo lwekhamera (opencv-python), ubusungibuza "
                            "futhi. Ngingakhangela isikrini sakho esikhundleni."},
    "sight_covered": {SN: "Kamera iri kushanda asi ndinongoona dema. Ingave yakafukidzwa kana yakadzimwa: tarisai chivharo "
                          "chayo kana kiyi yekamera, mozondibvunza zvakare.",
                      ND: "Ikhamera iyasebenza kodwa ngibona umnyama kuphela. Ingabe imboziwe kumbe icinyiwe: hlola isivalo "
                          "sayo kumbe ikhiye yekhamera, ubusungibuza futhi."},
    "sight_no_file": {SN: "Handina kukwanisa kuvhura mufananidzo iwoyo. Taurai zita refaira zvakare, kana mundikumbire "
                          "kutarisa skrini.",
                      ND: "Angikwazanga ukuvula leso sithombe. Phinda ibizo lefayili, kumbe ungicele ukukhangela isikrini."},
    "sight_find_offline": {SN: "Pasina internet ndinogona kutsvaga zvinhu zvemazuva ese chete kana chitsvagi chezvinhu "
                               "chaiswa. Ndinogona kuverenga mavara, nekukuudzai chiedza kana ruvara. Edzai zvakare tadzoka "
                               "painternet.",
                           ND: "Ngaphandle kwe-internet ngingadinga izinto zansuku zonke kuphela uma isidingi sezinto "
                               "sifakiwe. Ngisengafunda umbhalo, ngikutshele ukukhanya kumbe umbala. Zama futhi sesibuyele "
                               "ku-internet."},
    "sight_needs_internet": {SN: "Kutsanangura mifananidzo kunoda internet izvozvi. Ndinogona kuverenga mavara, nekukuudzai "
                                 "chiedza kana ruvara. Edzai zvakare tadzoka painternet.",
                             ND: "Ukuchaza izithombe kudinga i-internet khathesi. Ngisengafunda umbhalo, ngikutshele "
                                 "ukukhanya kumbe umbala. Zama futhi sesibuyele ku-internet."},
    "sight_failed": {SN: "Handina kunzwisisa mufananidzo. Edzai zvakare, pamwe nechiedza chakawanda kana muchiswedera.",
                     ND: "Angisizwisisanga isithombe. Zama futhi, mhlawumbe lokukhanya okunengi kumbe usondele."},
    "light": {SN: "Pane {words}, chiedza chinenge {pct} muzana.",
              ND: "Kukhona {words}, ukukhanya okungaba ngamaphesenti angu-{pct}."},
    "light_very_dark": {SN: "rima guru", ND: "umnyama omkhulu"},
    "light_dark": {SN: "rima", ND: "umnyama"},
    "light_dim": {SN: "chiedza chishoma", ND: "ukukhanya okuncane"},
    "light_moderately_lit": {SN: "chiedza chiri pakati", ND: "ukukhanya okuphakathi"},
    "light_bright": {SN: "chiedza", ND: "ukukhanya"},
    "light_very_bright": {SN: "chiedza chakawanda", ND: "ukukhanya okukhulu"},
    "light_extremely_bright": {SN: "chiedza chakanyanya", ND: "ukukhanya okweqileyo"},
    "light_hint_very_dark": {SN: "Pamwe rambi radzimwa, kana kamera yakafukidzwa.",
                             ND: "Mhlawumbe isibane sicinyiwe, kumbe ikhamera imboziwe."},
    "light_hint_dark": {SN: "Pamwe rambi radzimwa.", ND: "Mhlawumbe isibane sicinyiwe."},
    "light_hint_extremely_bright": {SN: "Pamwe kamera yakanangana nerambi kana hwindo.",
                                    ND: "Mhlawumbe ikhamera ikhangele isibane kumbe iwindi."},
    "colour": {SN: "Zvinoita kunge {colour}. Isai chinhu pakati pekamera kuti nditarise rumwe ruvara.",
               ND: "Kukhangeleka {colour}. Bamba into phakathi kwekhamera ukuhlola omunye umbala."},
    "left": {SN: "kuruboshwe kwenyu", ND: "ngakwesobunxele sakho"},
    "right": {SN: "kurudyi kwenyu", ND: "ngakwesokudla sakho"},
    "ahead": {SN: "pamberi penyu chaipo", ND: "phambi kwakho khona"},
    "side_close": {SN: "{side}, pedyo nemi", ND: "{side}, eduze lawe"},
    "side_far": {SN: "{side}, kure zvishoma", ND: "{side}, khatshana kancane"},
    "a_thing_where": {SN: "{thing} {where}", ND: "{thing} {where}"},
    "i_see": {SN: "Ndiri kuona {things}.", ND: "Ngibona {things}."},
    "might_also_see": {SN: "Ndingangoonawo {things}, asi handina chokwadi.",
                       ND: "Ngingabuye ngibone {things}, kodwa angiqinisekanga."},
    "might_see": {SN: "Ndingangoona {things}, asi handina chokwadi.", ND: "Ngingabona {things}, kodwa angiqinisekanga."},
    "find_one_hint": {SN: "Ndikumbirei kutsvaga chimwe chazvo, kana kutarisa chimwe chinhu.",
                      ND: "Ngicele ukudinga enye yazo, kumbe ukukhangela okunye."},
    "look_else_hint": {SN: "Ndikumbirei kutarisa chimwe chinhu, sechigaro kana foni yenyu.",
                       ND: "Ngicele ukukhangela okunye, njengesitulo kumbe ifoni yakho."},
    "nothing_seen": {SN: "Handioni zvinhu zvemazuva ese. Fambisai kamera zvishoma nezvishoma, nechiedza chakawanda, mobvunza "
                         "zvakare.",
                     ND: "Angiboni zinto zansuku zonke. Hambisa ikhamera kancane, lokukhanya okunengi, ubusubuza futhi."},
    "find_everyday_only": {SN: "Pasina internet ndinogona kutsvaga zvinhu zvemazuva ese chete, sekapu, chigaro, foni, "
                               "bhodhoro kana munhu. Taurai chimwe chazvo, kana mubvunze tadzoka painternet.",
                           ND: "Ngaphandle kwe-internet ngingadinga izinto zansuku zonke kuphela, njengenkomitsho, isitulo, "
                               "ifoni, ibhodlela kumbe umuntu. Tsho enye yazo, kumbe ubuze futhi sesibuyele ku-internet."},
    "find_none": {SN: "Handioni {thing}. Tendeukai zvishoma nezvishoma mobvunza zvakare.",
                  ND: "Angiboni {thing}. Phenduka kancane ubusubuza futhi."},
    "find_maybe": {SN: "Ndinofunga pangave ne{thing} {where}, asi handina chokwadi. Swederai zvishoma mobvunza zvakare.",
                   ND: "Ngicabanga ukuthi kungaba lo-{thing} {where}, kodwa angiqinisekanga. Sondela kancane ubusubuza futhi."},
    "find_yes": {SN: "Hongu, pane {thing} {where}.", ND: "Yebo, kukhona {thing} {where}."},
    "no_text": {SN: "Handioni mavara. Batai peji rakati sandara, muchiedza chakanaka, pakureba kweruoko, moedza zvakare.",
                ND: "Angiboni mbhalo. Bamba ikhasi licatshile, ekukhanyeni okuhle, ubude bengalo, ubusuzama futhi."},
    "nothing_but_light": {SN: "Handikwanise kudoma zvinhu, asi ndizvo zvandinoona: {light}",
                          ND: "Angikwazi ukubiza izinto, kodwa nanku engikubonayo: {light}"},
}

PHRASES: dict[str, dict[LanguageMode, str]] = {**_ACCESS, **_ACTIONS, **_SIGHT}


def render(text: Any, language: LanguageMode) -> str | None:
    """``text`` said in ``language``, or None when it can't be fully (English, not a Phrase, or a
    part with no row here): the caller then translates it or speaks the English."""
    try:
        language = LanguageMode(language)
    except ValueError:
        return None
    if language is LanguageMode.EN or not isinstance(text, Phrase):
        return None
    complete = True

    def say(x: Any) -> Any:
        nonlocal complete
        if not isinstance(x, Phrase):
            return x  # data: a name from the screen, a number
        if x.parts is not None:
            return x.sep.join(str(say(p)) for p in x.parts)
        template = PHRASES.get(x.pid, {}).get(language)
        if template is None:
            complete = False
            return str(x)
        try:
            return template.format(**{k: say(v) for k, v in x.kw.items()})
        except (KeyError, IndexError, ValueError):
            complete = False
            return str(x)

    out = str(say(text))
    return out if complete else None
