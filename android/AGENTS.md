# Instructions for AI agents working on Inzwi for Android

Inzwi for Android is built as independent Gradle modules (`core`, `providers`, `safety`, `language`,
`speech`, `screen`, `actions`, `control`, `skills`, `sight`, `memory`, `conversation`, `brain`,
`appui`, plus the wiring in `app`), mirroring `../windows/src/`.

**Before doing anything a user asks here:**

1. Read [`docs/MODULES.md`](docs/MODULES.md), then the `README.md` of each module you will touch.
2. Assign the request to modules and tell the user (`Modules (android): speech, brain`).
3. Work only inside those modules. Never add a module dependency to make code compile: invert it.
4. Run that module's tests, `ArchitectureTest`, the full suite (`.\gradlew.bat test`) and the build
   (`.\gradlew.bat :app:assembleDebug`). Report results honestly, including what needs a real phone.
5. Update the module README (and `docs/MODULES.md` if you add files, tests or a module).
6. Shared behaviour (words, Safety Lock rules, turn rules) should also change in `../windows/`.
