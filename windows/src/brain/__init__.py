"""Brain: decides what to do with the user's (English) words. Kept apart from speech.

    brain/
      talker.py   the TALKING part: talks to speech, says results like a person ("I've opened
                  Chrome. What would you like to do on it?"), fills long waits, one voice at a time
      notepad.py  the session notepad: every task written down, split ("X, then Y" -> two tasks),
                  ticked off only when verified done, open ones brought up again
      online/     the ACTING part when CAIMEx (the internet) is reachable
        client.py       CaimexClient: model router, JSON plans, translation, summaries
        tool_agent.py   native tool-calling agent (MCP tools, parallel lookups)
        agent_loop.py   AgentLoop: observe -> plan -> act -> verify -> speak
      offline/    works with no internet: deterministic, instant, never wrong
        commands.py     closed command set (time, battery, volume, read screen, Shona phrase table)
        intents.py      quick intents (open apps/sites, language switch, check mail)

Talking and acting run side by side: the acting part works quietly, the talking part tells the
user what happened and asks what's next (for a blind user, Inzwi is the interface).

Speech hands the brain English (``src.speech.online.translate``); main.py tries the offline brain
first (instant commands) and goes to the online brain when CAIMEx is reachable.
"""
