"""Quick-intent replies ("I've opened Chrome. What would you like to do?", Gmail replies), in
English, Shona and Ndebele (brain/offline/intents.py uses them).

Native-speaker review wanted: keep the keys and {placeholders}, change the words freely.
"""

from __future__ import annotations

from src.core.contracts import LanguageMode

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


OPENING: dict[LanguageMode, str] = {
    LanguageMode.EN: "I've opened {label}.",
    LanguageMode.SN: "Ndavhura {label}.",
    LanguageMode.ND: "Ngivule i-{label}.",
}
# The user can't see what just opened, so Inzwi IS the interface: say it's open, then ask what's next
# with the things people usually do there.
WHAT_NEXT: dict[str, dict[LanguageMode, str]] = {
    "chrome": {
        LanguageMode.EN: "I can search for something, open a website, or check your email. What would you like to do?",
        LanguageMode.SN: "Ndinogona kutsvaga chimwe chinhu, kuvhura website, kana kutarisa ma-email enyu. Munoda kuitei?",
        LanguageMode.ND: "Ngingadinga okuthile, ngivule i-website, kumbe ngihlole ama-email akho. Ufuna ukwenzani?",
    },
    "gmail": {
        LanguageMode.EN: "Would you like me to read your latest emails, or write a new one?",
        LanguageMode.SN: "Munoda kuti ndiverenge ma-email matsva, kana kunyora imwe itsva?",
        LanguageMode.ND: "Ufuna ngifunde ama-email amatsha, kumbe ngibhale elitsha?",
    },
    "youtube": {
        LanguageMode.EN: "What would you like to watch or listen to?",
        LanguageMode.SN: "Munoda kuona kana kuteerera chii?",
        LanguageMode.ND: "Ufuna ukubukela kumbe ukulalela ini?",
    },
    "whatsapp": {
        LanguageMode.EN: "Who would you like to message, or shall I check for new messages?",
        LanguageMode.SN: "Munoda kutumira meseji kuna ani, kana kuti nditarise meseji itsva?",
        LanguageMode.ND: "Ufuna ukuthumela umlayezo kubani, kumbe ngihlole imilayezo emitsha?",
    },
    "settings": {
        LanguageMode.EN: "I can help with sound, display, Wi-Fi or Bluetooth. What would you like to change?",
        LanguageMode.SN: "Ndinogona kubatsira neinzwi, screen, Wi-Fi kana Bluetooth. Munoda kuchinja chii?",
        LanguageMode.ND: "Ngingasiza ngomsindo, isikrini, i-Wi-Fi kumbe i-Bluetooth. Ufuna ukuguqula ini?",
    },
}
OPEN_FAILED: dict[LanguageMode, str] = {
    LanguageMode.EN: "Sorry, I couldn't open {label}.",
    LanguageMode.SN: "Ndine urombo, handina kukwanisa kuvhura {label}.",
    LanguageMode.ND: "Uxolo, angikwazanga ukuvula i-{label}.",
}
NO_MAIL: dict[LanguageMode, str] = {
    LanguageMode.EN: "Your inbox is open. I don't see any unread emails.",
    LanguageMode.SN: "Inbox yako yavhurwa. Handisi kuona ma-email matsva.",
    LanguageMode.ND: "I-inbox yakho ivuliwe. Angiboni ama-email amatsha.",
}
SIGN_IN: dict[LanguageMode, str] = {
    LanguageMode.EN: "Gmail is asking you to sign in. Please ask a helper to sign in to Gmail in Chrome first.",
    LanguageMode.SN: "Gmail iri kuda kuti mupinde. Ndapota kumbirai mubatsiri kuti apinde muGmail muChrome.",
    LanguageMode.ND: "I-Gmail ifuna ukuthi ungene. Ngicela umsizi angene ku-Gmail ku-Chrome kuqala.",
}
UNREAD_COUNT: dict[LanguageMode, str] = {
    LanguageMode.EN: "You have {n} unread emails.",
    LanguageMode.SN: "Mune ma-email {n} amusati maverenga.",
    LanguageMode.ND: "Ulama-email angu-{n} ongakafundwa.",
}
