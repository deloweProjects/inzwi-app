# appui: Inzwi's window

The HUD (what Inzwi is doing, what you said, what she answered, Safety Lock, talk and type) and
the **App Settings** window for a sighted helper. Written in **C# (WPF on .NET 10, Windows 11 Fluent
theme)**: native Windows UI, smooth GPU animation, and full UI Automation, so NVDA and Narrator
can read every control. Python starts the window and talks to it; the window decides nothing.
May import: **core**.

| Path | What it is |
|---|---|
| `bridge.py` | `AppUI`: starts `Inzwi.AppUI.exe --bridge`, sends it the state, turns its messages into the same callbacks the classic HUD had (`on_text_submit`, `on_push_to_talk`, `on_confirm`...). Global Ctrl+Space hotkey, found by polling the key state every 25 ms (no keyboard hook: a hook in Python made every key press on the computer wait for Inzwi). Minimise / restore. Restarts the window if it crashes (quietly, and minimised again if it was). |
| `protocol.py` | The messages, one JSON object per line on stdin/stdout, documented in one place. Pure functions. |
| `windows/` | The C# app. `Views/HudWindow` (the panel and the corner dot), `Views/StageWindow` (the full-screen click-through layer for the launch and the glides), `Views/SettingsWindow` (App Settings), `Controls/AgentOrb` (the animated dot), `Core/Phase` (status to look and words), `Core/Appearance` (size, motion, sound, saved per user), `Core/Sounds` (the synthesised launch and minimise sounds), `Core/Native` (Win32: click-through, no-activate, screen snapshot, Ctrl+Alt+I), `Ipc/Bridge` (the line to Python), `Themes/Inzwi.xaml` (colours and styles). |

**Public API:** `AppUI` (`AppUI.start()` returns `None` if the window isn't built or doesn't start),
`find_exe`. On top of the classic HUD's calls: `minimise()`, `restore()`, `is_minimised()` and
`on_view_change(callback)` (`callback(True)` when it goes to the corner, `False` when it opens), for a
voice command like "hide Inzwi".

## The design

Black and white, maximum contrast (#000 and #FFF, 21:1). No colour hues anywhere in the HUD.

1. **Launch.** A short sound plays (a water droplet opening into a soft chord, synthesised in
   `Core/Sounds.cs`, no audio file). A big white dot drops into the centre of the screen; the rest
   of the screen softens towards the edges (blurred and dimmed, sharp in the middle) and a droplet
   ripple warps the screen around the dot. Then the dot opens into the panel at the bottom of the
   screen. About 2 seconds.
2. **The panel.** Docked at the bottom centre, grows upwards as the text grows, always fully on
   screen, draggable. Orb and status, language, App Settings (gear), Minimise, the Safety Lock
   (inverted: a white panel with black Confirm and white Cancel), what you said and what Inzwi
   answered, hold-to-talk (Ctrl+Space) and the command box.
3. **Minimise.** The minimise button, **Ctrl+Alt+I** from anywhere, or Python's `minimise()`: the
   panel shrinks into the dot and glides to the bottom-right corner. The corner dot stays on top,
   never takes focus (even when clicked) and still shows what Inzwi is doing, so the user carries on
   with the laptop and NVDA as usual. Ctrl+Space still talks to Inzwi (the hotkey is global).
   Click the dot, press Enter on it, press Ctrl+Alt+I or call `restore()` to open the panel with the
   reverse glide. Drag the dot to move it. A new Safety Lock opens the panel by itself (without
   taking focus) so Confirm and Cancel are in reach. Soft two-note sounds say which way it went.
4. **State is motion, shape and brightness.** Ready: a white dot breathing. Listening: a bigger
   dot with rings rippling outwards. Thinking: a smaller dot with a satellite circling it (Working:
   two). Speaking: the dot pulses like a voice with an echo ring. Safety Lock / problem: a thick hollow
   ring with "?" / "!" and a thicker panel border. Offline: a dimmer grey dot in a dashed ring.
   Every motion is under 1 Hz and smooth; nothing flashes.
5. **Reduced motion.** With Windows animation effects off, or *Animate Inzwi* unticked in App
   Settings, there's no launch, warp or glide: the panel and the corner dot just appear, and the
   dot holds still. The sounds still play unless *Play window sounds* is unticked.
6. **Low vision:** nothing smaller than 18 pt (24 px), **Size** (Large, Extra large, Huge) scales the
   whole HUD, and keyboard focus is a thick white ring edged in black, visible on black and on white.

How the launch layer works: `StageWindow` is a separate transparent, topmost window over the primary
screen, with `WS_EX_TRANSPARENT | WS_EX_NOACTIVATE` (the mouse goes through it, it never becomes
the active window) and hidden from UI Automation (it's decoration; the HUD is the window). It's shown
only while a moment plays. DWM blur-behind (`SetWindowCompositionAttribute`) blurs a whole window
and can't be faded towards the edges, so the launch takes **one snapshot of the screen in memory**,
draws it blurred with a radial mask (sharp centre, blurred edges) under a radial dim, and makes the
droplet by drawing rings of that snapshot slightly magnified. The snapshot is dropped as soon as the
launch ends. If Windows refuses the snapshot, the launch keeps the dim and the ripple rings.

Replies are not a screen-reader live region on purpose: Inzwi already speaks them, and NVDA is
quieted while she talks.

## App Settings (for a sighted helper)

A normal window (title bar, taskbar, resizable), opened from the gear on the HUD or with Ctrl +
comma. Pages: **General** (microphone, language), **AI credit** (the Inzwi account: make it from the
user's phone number, top up with EcoCash or OneMoney, the balance; or paste your own key; run the
spoken setup again. Messages `account` both ways, see `protocol.py`; the key is never sent back to the window), **AI models** (who chooses, a provider and model
per job, offline voice and chat; see `providers`), **Appearance** (size, animation, window sounds),
**Quick launch**, **System** (restart, quit). Everything a blind user needs day to day also works by voice.

## Building

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_appui.ps1
```

Needs the .NET 10 SDK. Without a build Inzwi uses the classic Qt HUD (`src/ui`); `INZWI_UI=classic`
forces it. Run `Inzwi.AppUI.exe` on its own for a design preview: the launch, then every state every
3 seconds, then a minimise to the corner and back (`--settings` also opens App Settings,
`--quiet-start` skips the launch).

**Tests:** `test_appui.py` (the bridge, with the window faked).
