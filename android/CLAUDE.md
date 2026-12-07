# Inzwi for Android: Claude instructions

This is the **Android** app (`android/` in the repository): the Windows app in `../windows/`
rebuilt for a phone with the same modules. **For every request, first read
[`docs/MODULES.md`](docs/MODULES.md)**, assign the request to modules, tell the user the
assignment, then work module by module inside those folders only. Full rules: [`AGENTS.md`](AGENTS.md).

- Tests: `.\gradlew.bat test` (PowerShell, in `android/`). Build: `.\gradlew.bat :app:assembleDebug`.
  Module boundaries: each module's `build.gradle.kts` plus `app/src/test/java/com/inzwi/app/ArchitectureTest.kt`.
- Needs a JDK 17+ (`JAVA_HOME`, e.g. Android Studio's `jbr`) and `local.properties` with `sdk.dir`.
- Inzwi is for blind users: every feature must work by voice alone. Spoken replies are short,
  human, in the user's language, and end with what the user can do next.
