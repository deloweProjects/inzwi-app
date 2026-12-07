"""appui: Inzwi's window. The HUD and the App Settings window are a C# app (``windows/``, WPF on
.NET 10); ``AppUI`` starts it and talks to it, with the same calls as the classic Qt HUD.

    from src.appui import AppUI
    hud = AppUI.start()          # None if the window isn't built: use the classic HUD instead

May import: core. See README.md in this folder and docs/MODULES.md."""

from src.appui.bridge import AppUI, find_exe

__all__ = ["AppUI", "find_exe"]
