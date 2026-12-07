"""The words of first-run setup, the Inzwi account and credit top-ups (the same keys as Android's
language/SetupPhrases.kt; the setup lines here are worded for a voice-led setup on a computer).

Native-speaker review wanted: Shona and Ndebele are first drafts. Keep the keys and {placeholders}.
"""

from __future__ import annotations

import re

from src.core.contracts import LanguageMode

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND

PHRASES: dict[str, dict[LanguageMode, str]] = {
    # Spoken before a language is chosen, so it says a little in all three.
    "setup_welcome": {
        EN: "Welcome to Inzwi, your voice assistant. Mauya kuInzwi, taurai kuti Shona. Siyakwamukela ku-Inzwi, thi Ndebele. "
            "To talk to me, hold Control and Space while you speak, then let go. "
            "Which language would you like: English, Shona or Ndebele?",
    },
    "setup_language_set": {
        EN: "English it is.",
        SN: "Tichashandisa chiShona.",
        ND: "Sizasebenzisa isiNdebele.",
    },
    "setup_credit": {
        EN: "To think, translate and see for you, I need AI credit. Say 'account' to make an Inzwi account with your phone number "
            "and pay with EcoCash, 'key' if you already have an AI key, or 'later'. Which would you like?",
        SN: "Kuti ndifunge, ndishandure mutauro uye ndione, ndinoda credit yeAI. Taurai kuti 'account' kuti mugadzire account "
            "yeInzwi nenhamba yefoni mobhadhara neEcoCash, 'kiyi' kana muine kiyi yeAI, kana kuti 'gare gare'. Munoda chipi?",
        ND: "Ukuze ngicabange, ngihumushe njalo ngibone, ngidinga i-credit ye-AI. Thi 'account' ukwenza i-account ye-Inzwi "
            "ngenombolo yefoni ubhadale nge-EcoCash, 'ikhiye' nxa ulayo ikhiye ye-AI, kumbe 'ngemva'. Ufunani?",
    },
    "setup_phone": {
        EN: "No password is needed, just the number with your EcoCash or OneMoney wallet. Say it one digit at a time. What's your phone number?",
        SN: "Hapana password inodiwa, nhamba ine EcoCash kana OneMoney chete. Itaurei imwe neimwe. Nhamba yenyu yefoni ndeipi?",
        ND: "Akudingeki i-password, inombolo ele-EcoCash kumbe i-OneMoney kuphela. Yitsho ngayinye ngayinye. Ithini inombolo yakho yefoni?",
    },
    "setup_phone_check": {
        EN: "I heard {number}. Is that right? Say yes or no.",
        SN: "Ndanzwa {number}. Ndizvo here? Taurai kuti hongu kana kwete.",
        ND: "Ngizwe u-{number}. Kuliqiniso yini? Thi yebo kumbe hatshi.",
    },
    "phone_bad": {
        EN: "That doesn't sound like a Zimbabwe mobile number. Can you say it again, one digit at a time, starting with zero seven?",
        SN: "Iyo haisi nhamba yefoni yeZimbabwe. Mungaitaura zvakare here, imwe neimwe, muchitanga ne zero nomwe?",
        ND: "Leyo akusiyo inombolo yefoni ye-Zimbabwe. Ungayitsho futhi yini, ngayinye ngayinye, uqale ngo-zero likhombisa?",
    },
    "setup_account_made": {
        EN: "Your Inzwi account is ready, with a little free credit to try.",
        SN: "Account yenyu yeInzwi yagadzirwa, ine credit shoma yemahara yekuedza.",
        ND: "I-account yakho ye-Inzwi isilungile, lekhredithi encane yamahala yokuzama.",
    },
    "setup_account_failed": {
        EN: "I couldn't make the account just now. Check the internet and say 'set up Inzwi' to try again.",
        SN: "Handina kukwanisa kugadzira account parizvino. Tarisai internet motaura kuti 'set up Inzwi' kuti muedze zvakare.",
        ND: "Angikwazanga ukwenza i-account okwamanje. Hlola i-internet uthi 'set up Inzwi' ukuzama futhi.",
    },
    "accounts_unavailable": {
        EN: "Inzwi accounts aren't available in this version yet. A helper can add a key in App Settings.",
        SN: "MaAccount eInzwi haasati awanikwa mushanduro iyi. Mubatsiri anogona kuisa kiyi muApp Settings.",
        ND: "Ama-account e-Inzwi awakatholakali kule nguqulo. Umsizi angafaka ikhiye ku-App Settings.",
    },
    "setup_own_key": {
        EN: "Ask a sighted helper to open App Settings, go to AI credit, and paste the key there.",
        SN: "Kumbirai mubatsiri anoona kuvhura App Settings, aende kuAI credit, aise kiyi ipapo.",
        ND: "Cela umsizi obonayo avule i-App Settings, aye ku-AI credit, afake ikhiye lapho.",
    },
    "key_ok": {EN: "The key works.", SN: "Kiyi yashanda.", ND: "Ikhiye iyasebenza."},
    "key_bad": {
        EN: "That key didn't work. Check it and try again.",
        SN: "Kiyi iyoyo haina kushanda. Itarisei moedza zvakare.",
        ND: "Leyo khiye ayisebenzanga. Yihlole uzame futhi.",
    },
    "setup_topup": {
        EN: "Most people start with 1 or 2 dollars. How much credit would you like: 1, 2, 5 or 10 dollars, or not now?",
        SN: "Vazhinji vanotanga nedhora 1 kana 2. Munoda credit yakawanda sei: dhora 1, 2, 5 kana 10, kana kwete parizvino?",
        ND: "Abanengi baqala ngedola elilodwa kumbe amabili. Ufuna i-credit engakanani: idola 1, 2, 5 kumbe 10, kumbe hatshi khathesi?",
    },
    "setup_done": {
        EN: "You're all set. Hold Control and Space to talk to me any time. Say 'help' to hear what I can do.",
        SN: "Mapedza. Bataisai Control neSpace kuti mutaure neni chero nguva. Taurai kuti 'batsira' kuti munzwe zvandinogona.",
        ND: "Usuqedile. Bamba u-Control lo-Space ukukhuluma lami nanini. Thi 'nceda' ukuze uzwe engingakwenza.",
    },
    "setup_later": {
        EN: "Okay. I'll do the basic things without AI for now. Say 'set up Inzwi' whenever you're ready.",
        SN: "Zvakanaka. Ndichaita zvinhu zvakareruka pasina AI parizvino. Taurai kuti 'set up Inzwi' kana magadzirira.",
        ND: "Kulungile. Ngizakwenza izinto ezilula ngaphandle kwe-AI okwamanje. Thi 'set up Inzwi' nxa usulungile.",
    },
    "setup_again": {
        EN: "Sorry, I didn't catch that.",
        SN: "Ndine urombo, handina kunzwa.",
        ND: "Uxolo, angizwanga.",
    },

    # ---- top-ups and balance (setup, App Settings and by voice)
    "topup_confirm": {
        EN: "Shall I send a payment request for {amount} through {wallet} to the number ending {ending}? Say yes or no.",
        SN: "Nditumire chikumbiro che{wallet} che{amount} kunhamba inopera ne{ending} here? Taurai kuti hongu kana kwete.",
        ND: "Ngithumele isicelo se-{wallet} sika-{amount} enombolweni ephela ngo-{ending}? Thi yebo kumbe hatshi.",
    },
    "topup_ask_amount": {
        EN: "How much would you like to top up? Say 1, 2, 5 or 10 dollars.",
        SN: "Munoda kuisa marii? Taurai dhora 1, 2, 5 kana 10.",
        ND: "Ufuna ukufaka malini? Thi idola 1, 2, 5 kumbe 10.",
    },
    "topup_sent": {
        EN: "I've sent a payment request for {amount} through {wallet} to the number ending {ending}. Enter your PIN when your phone asks.",
        SN: "Ndatumira chikumbiro che{wallet} che{amount} kunhamba inopera ne{ending}. Isai PIN yenyu kana foni yakumbira.",
        ND: "Sengithumele isicelo se-{wallet} sika-{amount} enombolweni ephela ngo-{ending}. Faka i-PIN yakho nxa ifoni icela.",
    },
    "topup_waiting": {
        EN: "Still waiting for your PIN.",
        SN: "Ndichakamirira PIN yenyu.",
        ND: "Ngisalindele i-PIN yakho.",
    },
    "topup_paid": {
        EN: "Done: {amount} has been added. What would you like to do?",
        SN: "Zvaitika: {amount} yaiswa. Munoda kuitei?",
        ND: "Kwenziwe: u-{amount} usufakiwe. Ufuna ukwenzani?",
    },
    "topup_failed": {
        EN: "The payment didn't go through, so nothing was taken. You can try again, or say 'top up' later.",
        SN: "Kubhadhara hakuna kubudirira, saka hapana chakatorwa. Edzai zvakare, kana taurai kuti 'top up' gare gare.",
        ND: "Ukubhadala akuphumelelanga, ngakho akuthathwanga lutho. Zama futhi, kumbe uthi 'top up' ngemva kwesikhathi.",
    },
    "topup_timeout": {
        EN: "I haven't heard back from {wallet} yet. If you entered your PIN, the credit will arrive soon. Say 'my balance' to check.",
        SN: "Handisati ndanzwa kubva ku{wallet}. Kana maisa PIN, credit ichasvika munguva pfupi. Taurai kuti 'balance' kuti mutarise.",
        ND: "Angikezwa lutho ku-{wallet}. Nxa ufake i-PIN, i-credit izafika masinyane. Thi 'balance' ukuhlola.",
    },
    "topup_cancelled": {
        EN: "Okay, no top-up. What would you like to do?",
        SN: "Zvakanaka, hapana kuisa mari. Munoda kuitei?",
        ND: "Kulungile, akulakufaka imali. Ufuna ukwenzani?",
    },
    "topup_no_account": {
        EN: "Top-ups work with an Inzwi account. Say 'set up Inzwi' to make one.",
        SN: "Kuisa mari kunoshanda neaccount yeInzwi. Taurai kuti 'set up Inzwi' kuti mugadzire.",
        ND: "Ukufaka imali kusebenza nge-account ye-Inzwi. Thi 'set up Inzwi' ukuyenza.",
    },
    "balance": {
        EN: "You have {balance} of AI credit left. Say 'top up' to add more.",
        SN: "Mune {balance} yecredit yeAI yasara. Taurai kuti 'top up' kuti muwedzere.",
        ND: "Usele lo-{balance} we-credit ye-AI. Thi 'top up' ukwengeza.",
    },
    "balance_empty": {
        EN: "Your AI credit has run out. Say 'top up' to add more.",
        SN: "Credit yenyu yeAI yapera. Taurai kuti 'top up' kuti muwedzere.",
        ND: "I-credit yakho ye-AI isiphelile. Thi 'top up' ukwengeza.",
    },
    "balance_ok": {
        EN: "Your AI credit is working. Say 'top up' to add more.",
        SN: "Credit yenyu yeAI iri kushanda. Taurai kuti 'top up' kuti muwedzere.",
        ND: "I-credit yakho ye-AI iyasebenza. Thi 'top up' ukwengeza.",
    },
    "balance_unknown": {
        EN: "I couldn't check your credit just now. Try again in a moment.",
        SN: "Handina kukwanisa kutarisa credit yenyu parizvino. Edzai zvakare munguva pfupi.",
        ND: "Angikwazanga ukuhlola i-credit yakho okwamanje. Zama futhi masinyane.",
    },
}


def say(key: str, language: LanguageMode, **values: str) -> str:
    table = PHRASES.get(key)
    if not table:
        return ""
    text = table.get(language) or table[EN]
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


# ---------------------------------------------------------------------- command words
_SETUP = re.compile(r"\b(set ?up inzwi|run setup|setup inzwi|gadzira inzwi|lungisa inzwi)\b", re.I)
_TOP_UP = re.compile(r"\b(top ?up|buy (?:ai )?credit|add (?:ai )?credit|recharge|(?:ku)?isa mari|(?:ku)?tenga credit|"
                     r"(?:uku)?faka imali|thenga (?:i-)?credit)\b", re.I)
_BALANCE = re.compile(r"\b((?:my|check(?: my)?) balance|balance|how much credit|credit (?:is )?left|mari yasara|imali esele)\b", re.I)


def credit_command(text: str) -> str | None:
    """'setup', 'topup', 'balance' or None. Top-up wins over balance ('top up my balance')."""
    t = text or ""
    if _SETUP.search(t):
        return "setup"
    if _TOP_UP.search(t):
        return "topup"
    if _BALANCE.search(t):
        return "balance"
    return None


# Answers during the spoken setup.
_LANGS = {EN: re.compile(r"\b(english|chirungu|isingisi)\b", re.I),
          SN: re.compile(r"\b(shona|chishona|ishona)\b", re.I),
          ND: re.compile(r"\b(ndebele|isindebele|chindevere)\b", re.I)}
_CREDIT = {
    "account": re.compile(r"\b(account|akaunti|ecocash|one ?money|phone|number|nhamba|inombolo)\b", re.I),
    "own": re.compile(r"\b(key|kiyi|ikhiye|own key|my key|caimex)\b", re.I),
    "later": re.compile(r"\b(later|not now|skip|gare ?gare|kwete parizvino|ngemva|hatshi khathesi|no)\b", re.I),
}
_NOT_NOW = re.compile(r"\b(not now|later|skip|no|kwete|gare ?gare|hatshi|ngemva)\b", re.I)


def language_choice(text: str) -> LanguageMode | None:
    for mode, pattern in _LANGS.items():
        if pattern.search(text or ""):
            return mode
    return None


def credit_choice(text: str) -> str | None:
    """'account', 'own' or 'later' from the answer to setup_credit."""
    for choice, pattern in _CREDIT.items():
        if pattern.search(text or ""):
            return choice
    return None


_STOP = re.compile(r"^\W*(stop|cancel|stop setup|cancel setup|mira|misa|yima|ima)\W*$", re.I)


def is_stop_word(text: str) -> bool:
    """Just 'stop' / 'cancel' (any language): leaves the spoken setup."""
    return bool(_STOP.match(text or ""))


def is_not_now(text: str) -> bool:
    return bool(_NOT_NOW.search(text or ""))
