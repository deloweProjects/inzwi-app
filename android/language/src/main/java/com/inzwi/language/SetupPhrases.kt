package com.inzwi.language

import com.inzwi.core.LanguageMode
import com.inzwi.core.LanguageMode.EN
import com.inzwi.core.LanguageMode.ND
import com.inzwi.core.LanguageMode.SN

/**
 * The words of first-run setup, the Inzwi account and credit top-ups (spoken and shown on screen).
 * Native-speaker review wanted: Shona and Ndebele are first drafts. Keep the keys and {placeholders}.
 */
object SetupPhrases {
    val PHRASES: Map<String, Map<LanguageMode, String>> = mapOf(
        // Spoken before a language is chosen, so it says a little in all three.
        "setup_welcome" to mapOf(
            EN to "Welcome to Inzwi, your voice assistant. Choose your language on the screen: English, Shona or Ndebele. " +
                "Mauya kuInzwi, sarudzai mutauro. Siyakwamukela ku-Inzwi, khetha ulimi.",
        ),
        "setup_permissions" to mapOf(
            EN to "I need your microphone to hear you, and permission for contacts, calls, messages and the camera. Tap Allow on each question.",
            SN to "Ndinoda maikorofoni yenyu kuti ndikunzwei, nemvumo yemacontacts, kufona, mameseji nekamera. Dzvanyai Allow pamubvunzo wega wega.",
            ND to "Ngidinga imakrofoni yakho ukuze ngikuzwe, lemvumo yamacontacts, ukufona, imilayezo lekhamera. Cindezela u-Allow embuzweni ngamunye.",
        ),
        "setup_service" to mapOf(
            EN to "Now turn on Inzwi in Accessibility settings, so I can read and use your screen. Tap Open settings, find Inzwi, turn it on, then come back.",
            SN to "Zvino batidzai Inzwi muAccessibility settings, kuti ndikwanise kuverenga nekushandisa skrini. Dzvanyai Open settings, tsvagai Inzwi, mubatidze, mudzoke.",
            ND to "Manje vula u-Inzwi ku-Accessibility settings, ukuze ngifunde njalo ngisebenzise isikrini. Cindezela u-Open settings, thola u-Inzwi, umvule, ubuye.",
        ),
        "setup_service_done" to mapOf(
            EN to "Thank you, I can now use your screen.",
            SN to "Ndatenda, ndava kukwanisa kushandisa skrini yenyu.",
            ND to "Ngiyabonga, sengingasebenzisa isikrini sakho.",
        ),
        "setup_credit" to mapOf(
            EN to "To think, translate and see for you, I need AI credit. Make an Inzwi account with your phone number and top up with EcoCash, " +
                "use a key you already have, or do this later.",
            SN to "Kuti ndifunge, ndishandure mutauro uye ndione, ndinoda credit yeAI. Gadzirai account yeInzwi nenhamba yefoni mobhadhara neEcoCash, " +
                "shandisai kiyi yamunayo, kana muite izvi gare gare.",
            ND to "Ukuze ngicabange, ngihumushe njalo ngibone, ngidinga i-credit ye-AI. Yenza i-account ye-Inzwi ngenombolo yefoni ubhadale nge-EcoCash, " +
                "sebenzisa ikhiye osulayo, kumbe ukwenze lokhu ngemva kwesikhathi.",
        ),
        "setup_account" to mapOf(
            EN to "Type your phone number, the one with your EcoCash or OneMoney wallet. No password is needed.",
            SN to "Nyorai nhamba yefoni yenyu, ine EcoCash kana OneMoney. Hapana password inodiwa.",
            ND to "Bhala inombolo yefoni yakho, ele-EcoCash kumbe i-OneMoney. Akudingeki i-password.",
        ),
        "setup_account_made" to mapOf(
            EN to "Your Inzwi account is ready.",
            SN to "Account yenyu yeInzwi yagadzirwa.",
            ND to "I-account yakho ye-Inzwi isilungile.",
        ),
        "setup_account_failed" to mapOf(
            EN to "I couldn't make the account just now. Check the internet and try again, or do this later.",
            SN to "Handina kukwanisa kugadzira account parizvino. Tarisai internet moedza zvakare, kana muite gare gare.",
            ND to "Angikwazanga ukwenza i-account okwamanje. Hlola i-internet uzame futhi, kumbe ukwenze ngemva kwesikhathi.",
        ),
        "phone_bad" to mapOf(
            EN to "That doesn't look like a Zimbabwe mobile number. Type it like 0771234567.",
            SN to "Iyo haisi nhamba yefoni yeZimbabwe. Inyorei sezvi: 0771234567.",
            ND to "Leyo akusiyo inombolo yefoni ye-Zimbabwe. Yibhale kanje: 0771234567.",
        ),
        "accounts_unavailable" to mapOf(
            EN to "Inzwi accounts aren't available in this version yet. Use a key you have, or set this up later.",
            SN to "MaAccount eInzwi haasati awanikwa mushanduro iyi. Shandisai kiyi yamunayo, kana muite gare gare.",
            ND to "Ama-account e-Inzwi awakatholakali kule nguqulo. Sebenzisa ikhiye osulayo, kumbe ukwenze ngemva kwesikhathi.",
        ),
        "setup_own_key" to mapOf(
            EN to "Paste or type your CAIMEx key. A sighted helper can do this part.",
            SN to "Isai kana nyorai kiyi yenyu yeCAIMEx. Mubatsiri anoona anogona kuita chikamu ichi.",
            ND to "Faka kumbe ubhale ikhiye yakho ye-CAIMEx. Umsizi obonayo angakwenza lokhu.",
        ),
        "key_ok" to mapOf(EN to "The key works.", SN to "Kiyi yashanda.", ND to "Ikhiye iyasebenza."),
        "key_bad" to mapOf(
            EN to "That key didn't work. Check it and try again.",
            SN to "Kiyi iyoyo haina kushanda. Itarisei moedza zvakare.",
            ND to "Leyo khiye ayisebenzanga. Yihlole uzame futhi.",
        ),
        "setup_topup" to mapOf(
            EN to "How much credit would you like? Most people start with 1 or 2 dollars. When you choose, your phone will ask for your {wallet} PIN.",
            SN to "Munoda credit yakawanda sei? Vazhinji vanotanga nedhora 1 kana 2. Kana masarudza, foni ichakumbirai PIN ye{wallet}.",
            ND to "Ufuna i-credit engakanani? Abanengi baqala ngedola elilodwa kumbe amabili. Nxa usukhethile, ifoni izacela i-PIN ye-{wallet}.",
        ),
        "setup_done" to mapOf(
            EN to "You're all set. To talk to me, double tap the big Talk button, or hold volume up. Say 'help' to hear what I can do.",
            SN to "Mapedza. Kuti mutaure neni, dzvanyai kaviri bhatani guru reTalk, kana bataisai volume up. Taurai kuti 'batsira' kuti munzwe zvandinogona.",
            ND to "Usuqedile. Ukukhuluma lami, cindezela kabili inkinobho enkulu ye-Talk, kumbe ubambe i-volume up. Thi 'nceda' ukuze uzwe engingakwenza.",
        ),

        // ---- top-ups and balance (setup screens, Settings and by voice)
        "topup_confirm" to mapOf(
            EN to "Shall I send a payment request for {amount} through {wallet} to the number ending {ending}? Say yes or no.",
            SN to "Nditumire chikumbiro che{wallet} che{amount} kunhamba inopera ne{ending} here? Taurai kuti hongu kana kwete.",
            ND to "Ngithumele isicelo se-{wallet} sika-{amount} enombolweni ephela ngo-{ending}? Thi yebo kumbe hatshi.",
        ),
        "topup_ask_amount" to mapOf(
            EN to "How much would you like to top up? Say 1, 2, 5 or 10 dollars.",
            SN to "Munoda kuisa marii? Taurai dhora 1, 2, 5 kana 10.",
            ND to "Ufuna ukufaka malini? Thi idola 1, 2, 5 kumbe 10.",
        ),
        "topup_sent" to mapOf(
            EN to "I've sent a payment request for {amount} through {wallet} to the number ending {ending}. Enter your PIN when your phone asks.",
            SN to "Ndatumira chikumbiro che{wallet} che{amount} kunhamba inopera ne{ending}. Isai PIN yenyu kana foni yakumbira.",
            ND to "Sengithumele isicelo se-{wallet} sika-{amount} enombolweni ephela ngo-{ending}. Faka i-PIN yakho nxa ifoni icela.",
        ),
        "topup_waiting" to mapOf(
            EN to "Still waiting for your PIN.",
            SN to "Ndichakamirira PIN yenyu.",
            ND to "Ngisalindele i-PIN yakho.",
        ),
        "topup_paid" to mapOf(
            EN to "Done: {amount} has been added. What would you like to do?",
            SN to "Zvaitika: {amount} yaiswa. Munoda kuitei?",
            ND to "Kwenziwe: u-{amount} usufakiwe. Ufuna ukwenzani?",
        ),
        "topup_failed" to mapOf(
            EN to "The payment didn't go through, so nothing was taken. You can try again, or say 'top up' later.",
            SN to "Kubhadhara hakuna kubudirira, saka hapana chakatorwa. Edzai zvakare, kana taurai kuti 'top up' gare gare.",
            ND to "Ukubhadala akuphumelelanga, ngakho akuthathwanga lutho. Zama futhi, kumbe uthi 'top up' ngemva kwesikhathi.",
        ),
        "topup_timeout" to mapOf(
            EN to "I haven't heard back from {wallet} yet. If you entered your PIN, the credit will arrive soon. Say 'my balance' to check.",
            SN to "Handisati ndanzwa kubva ku{wallet}. Kana maisa PIN, credit ichasvika munguva pfupi. Taurai kuti 'balance' kuti mutarise.",
            ND to "Angikezwa lutho ku-{wallet}. Nxa ufake i-PIN, i-credit izafika masinyane. Thi 'balance' ukuhlola.",
        ),
        "topup_cancelled" to mapOf(
            EN to "Okay, no top-up. What would you like to do?",
            SN to "Zvakanaka, hapana kuisa mari. Munoda kuitei?",
            ND to "Kulungile, akulakufaka imali. Ufuna ukwenzani?",
        ),
        "topup_no_account" to mapOf(
            EN to "Top-ups work with an Inzwi account. Say 'set up Inzwi', or ask a helper to open Settings.",
            SN to "Kuisa mari kunoshanda neaccount yeInzwi. Taurai kuti 'set up Inzwi', kana kumbirai mubatsiri kuvhura Settings.",
            ND to "Ukufaka imali kusebenza nge-account ye-Inzwi. Thi 'set up Inzwi', kumbe ucele umsizi avule i-Settings.",
        ),
        "balance" to mapOf(
            EN to "You have {balance} of AI credit left. Say 'top up' to add more.",
            SN to "Mune {balance} yecredit yeAI yasara. Taurai kuti 'top up' kuti muwedzere.",
            ND to "Usele lo-{balance} we-credit ye-AI. Thi 'top up' ukwengeza.",
        ),
        "balance_empty" to mapOf(
            EN to "Your AI credit has run out. Say 'top up' to add more.",
            SN to "Credit yenyu yeAI yapera. Taurai kuti 'top up' kuti muwedzere.",
            ND to "I-credit yakho ye-AI isiphelile. Thi 'top up' ukwengeza.",
        ),
        "balance_ok" to mapOf(
            EN to "Your AI credit is working. Say 'top up' to add more.",
            SN to "Credit yenyu yeAI iri kushanda. Taurai kuti 'top up' kuti muwedzere.",
            ND to "I-credit yakho ye-AI iyasebenza. Thi 'top up' ukwengeza.",
        ),
        "balance_unknown" to mapOf(
            EN to "I couldn't check your credit just now. Try again in a moment.",
            SN to "Handina kukwanisa kutarisa credit yenyu parizvino. Edzai zvakare munguva pfupi.",
            ND to "Angikwazanga ukuhlola i-credit yakho okwamanje. Zama futhi masinyane.",
        ),
    )

    fun say(key: String, language: LanguageMode, vararg vars: Pair<String, String>): String {
        val table = PHRASES[key] ?: return ""
        var text = table[language] ?: table.getValue(EN)
        for ((k, v) in vars) text = text.replace("{$k}", v)
        return text
    }
}

/** The spoken account commands: "my balance", "top up 2 dollars", "set up Inzwi". */
object CreditWords {
    private val SETUP = Regex("""\b(set ?up inzwi|run setup|setup inzwi|gadzira inzwi|lungisa inzwi)\b""", RegexOption.IGNORE_CASE)
    private val TOP_UP = Regex("""\b(top ?up|buy (?:ai )?credit|add (?:ai )?credit|recharge|(?:ku)?isa mari|(?:ku)?tenga credit|(?:uku)?faka imali|thenga (?:i-)?credit)\b""", RegexOption.IGNORE_CASE)
    private val BALANCE = Regex("""\b((?:my|check(?: my)?) balance|balance|how much credit|credit (?:is )?left|mari yasara|imali esele)\b""", RegexOption.IGNORE_CASE)

    /** "setup", "topup", "balance" or null. Top-up wins over balance ("top up my balance"). */
    fun match(text: String): String? = when {
        SETUP.containsMatchIn(text) -> "setup"
        TOP_UP.containsMatchIn(text) -> "topup"
        BALANCE.containsMatchIn(text) -> "balance"
        else -> null
    }
}
