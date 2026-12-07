# Inzwi

Inzwi ("voice" in Shona) is a voice companion for blind and visually impaired people, in English,
Shona and Ndebele. It talks with you and uses the device for you, and asks before anything
irreversible.

| Folder | What |
|---|---|
| [`windows/`](windows/) | The Windows app (Python, with a C# window). Start with [`windows/README.md`](windows/README.md). |
| [`android/`](android/) | The Android app (Kotlin), built from the same modules. Start with [`android/README.md`](android/README.md). |
| [`server/`](server/) | The Inzwi account server: accounts by phone number, EcoCash top-ups, metered CAIMEx proxy. |

Both apps follow the same module map: `core`, `providers`, `safety`, `language`, `speech`, `screen`,
`actions`, `control`, `skills`, `sight`, `memory`, `conversation`, `brain`, and a UI module, wired
together by the app layer. Each app's `docs/MODULES.md` has the rules.

## Download

The [Releases](../../releases) page has both apps:

- **Windows:** `Inzwi-Setup-<version>.exe`. Run it, then start Inzwi: it talks you through setup by voice
  (hold Ctrl + Space to talk).
- **Android:** `Inzwi-Android-<version>.apk`. Allow installing from your browser or file manager, open it,
  and follow the setup screens. It is a test build, so Play Protect may warn about it.

**AI credit.** Without AI credit, Inzwi still does the basics offline (opening apps, reading the
screen, the time, battery). For conversation, translation and seeing, it needs AI credit. You don't
need to leave the app for it: in setup, choose "make an account", say your phone number, and you
get a small free trial; top up with EcoCash from inside the app (payments are in test mode while
EcoCash approval is pending). If you already have a CAIMEx key, choose "own key" instead.
