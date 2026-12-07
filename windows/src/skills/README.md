# skills: whole jobs for one site or app

A skill knows one site or app well and does a complete job there, so the agent doesn't have to
work it out click by click: "email my lecturer" becomes one reliable flow. May import: **core**,
**screen**, **actions**, **safety**. Used by: the app layer (`main.py`) and the agent loop
(passed in, not imported).

| File | Skill |
|---|---|
| `gmail.py` | `EmailSkill(desktop, reader, profile)`: finds the recipient (name, "my mom", or a spoken address), opens a Gmail draft, reads it back and hands **Send** to the Safety Lock. Helpers: `spoken_to_email`, `find_emails`, `from_profile`, `parse_suggestion`, `leaf_rows`. |

**Adding a skill** (one person or agent per skill):

1. One file, `src/skills/<site>.py`, with one class that takes what it needs (desktop, reader,
   profile) in its constructor: no global state.
2. Anything irreversible (send, submit, pay) goes through the executor so the Safety Lock asks
   first. Never press the final button yourself.
3. Spoken replies are short and end with what the user can do next.
4. Wire it in `main.py` and give the agent a tool for it in the brain.
5. Tests in `tests/test_skills_<site>.py` (Gmail's are in `test_gmail.py`).

**Tests:** `tests/test_gmail.py`.
