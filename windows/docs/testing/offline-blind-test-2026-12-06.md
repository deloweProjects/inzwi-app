# Offline blind-user test: 6 December 2026

**What was tested.** Inzwi was run fully offline: CAIMEx pointed at a dead address, so every turn used
the offline brain, the offline voices and offline sight. It was driven the way a blind user would
drive it: by commands only, never by looking at the screen or clicking a target. The flow was:

1. Open Notepad.
2. Open a new tab.
3. Type a paragraph.
4. Save it.
5. Describe the surroundings.

This was done in English and in Shona, and in every access mode (quiet, voice access, screen
reader, hybrid, smart).

**How it was driven.** Commands were typed into Inzwi's command box, because a test machine can't
speak into the microphone. That changes one thing compared with voice: typing into the box gives
Inzwi's own window the keyboard focus, which hold-Ctrl+Space never does. Findings caused only by
that are marked *(typed only)*.

**Result.** Both paragraphs were saved correctly in the end:

- `inzwi offline test.txt` (English)
- `inzwi shona test.txt` (Shona, with capitals and the full stop)

Getting there turned up 9 real bugs, which are now fixed and covered by tests (951 pass). It also
turned up a list of smaller problems and ideas, below.

---

## Fixed in this pass

Each fix has a test named after what went wrong.

| # | What a blind user would have hit | Cause | Fix |
|---|---|---|---|
| 1 | **"Done, I clicked Save as text file"**, but nothing happened. The dialog stayed open and the user was told it worked. | Inzwi's own panel covered the button, so the mouse click landed on Inzwi. | `actions/executor.py`: if another window covers the target, activate it through UI Automation (Invoke, Select, Toggle or Expand) without the mouse. If that's impossible, say "I couldn't click it: something is covering it on screen." Verified live: the same command now worked with the panel on top. |
| 2 | **The first 21 letters of the paragraph were lost** ("Today I tested Inzwi " never arrived). | Focusing a window pressed and released Alt to get past Windows' foreground lock. In Windows 11 Notepad an Alt tap turns on the menu key tips, which ate the next letters. | `actions/desktop.py`: an empty mouse input instead of the Alt tap (it counts as user input but presses no key). |
| 3 | **Shona text came out garbled**: "nhasi eeeee…" for a full sentence, and "mangwanani oooooooooora". | Notepad's autocorrect races typing done at machine speed, right after a word it doesn't know. Every Shona word is one it doesn't know. English sentences of correctly spelt words came through fine, which hid the problem. | `paste_text`: a multi-word text goes in as one paste, and the user's clipboard is put back afterwards. If the clipboard holds a picture or files, Inzwi types instead (with `send_text`: one atomic batch of Unicode characters). Verified live: the Shona paragraph arrived exactly. |
| 4 | **Shona dictation lost its capitals** ("nhasi ndaedza inzwi"). | The Shona and Ndebele command matcher lowercases the text. | "nyora …" / "bhala …" now take the text as it was said. A dictated sentence (5+ words) keeps its full stop; a short "type hello" still drops the full stop the recogniser adds. |
| 5 | **No word when the Save as window opened** after a click. | The window watcher stays quiet for 3 s after Inzwi acts, assuming Inzwi's reply covers what appeared. "Done, I clicked Save" doesn't say a question is waiting. | `access/watcher.py`: dialogs are always announced, waiting until Inzwi stops talking. |
| 6 | **The dialog read like noise**: "It says: oldd. Your choices are &Help, Tiles, View Slider, Organise or New folder." | It read a folder name and the toolbar. | `describe_window` names the real answers first (Save, Cancel…), drops the "&" shortcut marks, and says "The File name box is ready: say 'type' and the name, then 'press enter'." |
| 7 | **"Where am I" read raw text** such as "*without the internet. It opened Not" and "[Open dialog]", and buried the dialog. | The window title and the reader's internal marker were read as they were. | It leads with "A dialog is open: Save as Markdown to keep formatting. Your choices are …". Notepad's "*" becomes "(not saved yet)". Only the first line is read, not every label run together. |
| 8 | **"Tinya control n" was refused**: "I can't press controln here". | Only single keys were known, and that reply was English only. | `key_code`: "control s", "alt f4", "control plus shift t", "windows d", F1–F12, in any language. The refusal is now in the user's language and says what does work. |
| 9 | **The mouse check-in fired when the user reached for Inzwi's own panel.** | The mouse watcher counted all movement. | `MouseWatcher(on_own_window=…)`: movement that ends on Inzwi's own window doesn't count. Verified live: clicking the panel all through the run never set it off, and moving over Notepad did (in Shona). |

Smaller fixes made at the same time:

- **Notepad named.** "Open Notepad" now says which document is in front ("I've opened Notepad, on
  inzwi offline test.txt"), so the user knows before typing into a real file. In Shona: "Ndavhura
  Notepad, pane …".
- **Read-back.** "Typed it." became "Typed: Today I tested Inzwi without the internet…" (first 8
  words).
- **"Save" is checked.** It no longer says "Saved." on faith:
  - If a save window opened, it says "A save window opened…".
  - If the title still shows unsaved changes, it says "it doesn't look saved yet".
- **"New tab" wording.** It no longer uses browser wording ("Where would you like to go?").
- **Focus wording.** "Focus is on Type a command, a edit." became "Focus is on Send, button" (NVDA
  wording). The focus questions no longer describe Inzwi's own text box *(typed only)*.
- **Push-to-talk without a keyboard hook.** Ctrl+Space is now found by polling the key state. The
  old hook ran in Python, so every key press on the whole computer waited for Inzwi whenever
  Python was busy. (This wasn't the cause of #3, but it could only ever slow typing down.)
- **New Shona phrases:**
  - save: "chengetedza", "sevha"
  - new tab: "tab itsva"
  - copy: "kopa"
  - paste: "peista"
  - undo: "dzosera"
  - select all: "sarudza zvese"
  - which mode: "ndeipi mode"
  - reader mode: "verenga pandinofamba"
  - voice access: "ndichadzvanya nezwi"
  - camera: "tsanangura zvakandipoteredza", "chii chiri pamberi pangu"
- **New Ndebele phrases:** "gcina", "khophela", "yimuphi umode", "ubonani" and others.
- **"Describe my surroundings".** It and "what's around me" now reach the camera; before, Inzwi
  said it couldn't do that without the internet. When the offline object finder sees nothing, the
  reply now gives the light level ("I can't name any objects, but here's what I can tell: it's
  dim, about 31 percent light") instead of only "I can't make out any everyday objects".

---

## What worked well

- **Out of credit.** The switch to offline was announced kindly and the dead address never left the
  user in silence.
- **Modes by voice, in English and Shona.** All of these switched and answered in the right
  language:
  - "ramba wakanyarara" (quiet)
  - "voice access mode"
  - "screen reader mode"
  - "hybrid mode"
  - "let me use the computer"
  - "itai imi" (smart)

  The hands-on modes sent the window to the corner.
- **"Show numbers".** It put the dialog's buttons first ("1, Save as Markdown file button. 2, Save
  as text file button…").
- **Typing into the right box.** "Type …" in the Save as window went into the File name box,
  replacing the default name, and "press enter" saved the file.
- **Reader navigation.** "next button" moved the focus and said "Close Tab button, 1 of 8. Say
  'click it' to open it."
- **Mouse check-in in Shona.** "Ndaona muchifambisa mouse. Munoda kushandisa komputa imi pachenyu
  here?" The answer "aiwa" got "Zvakanaka. Munoda kuitei?"

---

## Still open (not fixed in this pass)

### Errors

1. **Done (same day): access-layer replies now come in Shona and Ndebele** through `core/phrases.py` and `language/access_phrases.py`. Object and colour names and read-out text stay English. The original note:
   **Access-layer replies are English only.** The shortcut replies, "show numbers", "click N",
   "where am I", dialog announcements, "next button" and the camera answers stay in English when
   Shona or Ndebele is selected. Examples:
   - "I've opened a new tab. What next?" after "tab itsva".
   - "(not saved yet)".
   - "A window opened: Save as…".

   These replies live in `control/offline/access/navigator.py` and `sight/offline`. They should
   move to phrase tables in the language module, like `offline_commands.PHRASES`. **This is the
   biggest remaining gap for a Shona user.**
2. **"next button" counts wrongly.** It said "1 of 8", then "1 of 1" on the next try. The list is
   rebuilt after the focus moves, and the position resets.
3. **"show numbers" is slow on busy windows**: 3.8–4.6 s of reading the accessibility tree before
   any sound.
4. **The first Shona turn after starting took 8.6 s.** The Shona voice and recogniser load on the
   first use, not at start-up.
5. **The window module has a timing-flaky test.**
   `tests/test_appui.py::test_a_restarted_window_starts_quietly_and_stays_minimised` fails about one
   run in three when run with other tests (that code was not touched in this pass).
6. **The old Qt HUD (`src/ui/hud.py`) still installs the `keyboard` hook.** Only the C# window
   moved to polling.
7. **Pasting goes through the clipboard.** A clipboard manager such as CopyQ will record dictated
   text in its history. Pasting is off when the clipboard holds a picture or files, but typed text
   can still end up in history.

### Improvements for blind users

1. **Verify every action, then say the result.** After a click or key press, Inzwi should read what
   changed (a dialog appeared, the title changed) rather than "Done". The save check above is the
   pattern to copy for close, send and delete.
2. **Never cover what Inzwi is about to act on.** Before a mouse action, Inzwi could move its panel
   off the target rectangle, or minimise it to the corner (UI Automation handles most cases now; the
   mouse fallback still doesn't).
3. **One "what can I say here?" per window.** In a dialog, offer the dialog's own choices by name
   ("say 'save', 'cancel'"), not generic help. Bare answers should work: "save", "cancel", "don't
   save".
4. **Confirm before typing into a document that already has text,** when the user didn't just open
   it: "Notepad is showing damien.txt. Type into it, or open a new tab?" Today it only names the
   document.
5. **"Read back what I wrote" / "read the last sentence"** for proofreading by ear, plus "delete the
   last word" and "undo that".
6. **File names by voice in Shona.** "Nyora inzwi shona test" worked. A "chengetedza se …" (save as
   …) phrase would do the whole save in one go.
7. **Say where a file went:** "Saved as inzwi shona test.txt on the Desktop."

---

## Making the AI interface snappy

**Measured over 48 offline turns, from the end of the command to the first sound:**

| | Time |
|---|---|
| Median | 1.8 s |
| Slowest 10% | 4.6 s or more |
| Worst | 6.6 s |

The offline brain itself is fast, usually 0.05–0.5 s. The time goes to:

- **The voice.** Synthesising the first sentence takes 0.7–4.3 s, and Shona (MMS) is slower than
  English.
- **Reading big windows** for "show numbers" and "where am I": 3.8–4.6 s.
- **Cold model loads** on the first Shona turn: 8.6 s.

Sentence streaming, earcons and pre-rendered fixed replies already exist. In order of payoff:

1. **Answer in two beats, and pre-render the first.**
   - Every reply starts with a 1–3 word sentence from a fixed list, pre-rendered in each language
     at start-up, such as "Done." / "Ndazviita.", "Typed." / "Ndanyora.", "Saved." / "Zvachengetwa.",
     "One moment." The details follow as the next streamed sentence.
   - The first sound would then come in about 0.1 s for every command, not 1–4 s.
   - This is the single biggest win, and needs no new model.
2. **Cache synthesised speech by (text, language)**, with a small cache of recently used replies.
   Repeated replies ("Pressed enter.", "Okay, numbers are off.", mode replies) would play
   instantly.
3. **Earcon on receipt, earcon on done.** Play the "listening" blip the moment a typed or spoken
   command arrives, and "done" when an action has been verified. A blind user then knows Inzwi heard
   them even while it's thinking.
4. **Read the window ahead of time.** The watcher already notices window changes. It could
   capture the new window's accessibility tree in the background, so "show numbers" and "where am
   I" answer from a snapshot under half a second old (re-reading only if it's stale).
5. **Warm up the saved language at start-up.** If the last language was Shona, load the MMS voice
   and the Shona recogniser in the background while the window opens. The 8.6 s first turn becomes
   an ordinary one.
6. **Shorter replies.** Drop the "What next?" tails on routine replies: the earcon says Inzwi is
   ready. Keep the tails only after mode changes and errors, where the next step isn't obvious.
7. **Online: stream the model's first sentence to the voice** as soon as it arrives (the plan loop
   already streams), and let the pre-rendered "One moment." cover tool calls that take over 0.7 s.
