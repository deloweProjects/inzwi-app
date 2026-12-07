# Real-microphone test (about 10 minutes)

The automated tests can't hear your speakers or your room. Do this once with a **headset** and
once with the **laptop speakers**, before a demo and after any change to `speech` or hands-free
answers. Run Inzwi with `python -m src.main` and keep the console visible: each turn logs a
`[latency]` line, and hands-free answers log `[follow-up]`.

## 1. Echo check (1 minute)

```
.venv\Scripts\python scripts\echo_check.py
```

Stay silent. `OK` means the mic doesn't hear Inzwi. `ECHO` means it does: use a headset, turn the
speakers down, or set `INZWI_FOLLOW_UP=0` in `.env`.

## 2. Say these, in order

| Say | Expect | Module |
|---|---|---|
| (Ctrl+Space) "Open Chrome" | "I've opened Google Chrome. I can search..., What would you like to do?" then the mic opens by itself | brain, speech |
| (no key) "Open YouTube" | YouTube opens. The hands-free answer worked | app |
| (stay silent) | After about 5 s the mic closes quietly (`[follow-up] ended`) | app |
| "Where am I?" | The app, the page, the focus, what's there, what to say next | access |
| "Show numbers", then "3" | Numbered list read in eights; item 3 clicked | access |
| "Next link" (x3), "click it" | Links read one by one with "n of m"; the last one opened | access |
| "Go back", "new tab" | Back a page; a new tab, then "Where would you like to go?" | access |
| "Remind me to email my lecturer" | "I've written that down... Shall I do it now?", then "not now" | brain |
| Restart Inzwi | After the greeting: "From last time, you asked me to remind you to email my lecturer..." | memory, brain |
| Open Notepad, type something, press Alt+F4 yourself | "A window opened: Notepad. It says: Do you want to save changes...? Your choices are Save, Don't Save or Cancel." | access |
| Turn Wi-Fi off. "Open my documents", then "yes" | The folder opens; "yes" reads out what's in it | brain (offline) |

## 3. What to write down

- The `[latency]` lines (time to first sound) for "Open Chrome" and one question to the brain.
- Anything Inzwi said that a blind user couldn't act on.
- Any time the mic heard Inzwi itself, or cut you off.

Report back with the module name from the table, so the right person or agent picks it up.
