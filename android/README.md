# Inzwi for Android

Inzwi ("voice" in Shona) is a voice companion for blind and visually impaired people. It talks
with you in English, Shona or Ndebele, and uses the phone for you: opens apps, reads the screen, taps
and types, calls and texts, sends email, looks through the camera, and answers questions from the
web. It asks before anything that sends, pays or deletes, and never reads password fields.

This is the Android version of the Windows app in [`../windows/`](../windows/), with the same modules.
See [`docs/MODULES.md`](docs/MODULES.md) for how it is organised.

## Build

```powershell
cd android
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat test
.\gradlew.bat :app:assembleDebug     # app\build\outputs\apk\debug\app-debug.apk
```

`local.properties` must point at the Android SDK (`sdk.dir=C:/Users/<you>/AppData/Local/Android/Sdk`);
Android Studio writes it for you.

## First start on the phone

1. Install the APK and open **Inzwi**. Allow the microphone (camera, contacts, phone and SMS are optional).
2. Turn on **Settings > Accessibility > Inzwi**. This lets Inzwi read and use the screen, and adds an
   accessibility button you can press from any app to talk to Inzwi.
3. In Inzwi's **Settings**, enter the CAIMEx API key (a sighted helper can do this once).
4. Press the accessibility button, the big **Talk to Inzwi** button, or hold volume up, and speak.

Without the internet (or the key), Inzwi still opens apps, reads the screen, taps by name or number,
goes back and home, and tells the time, date and battery.
