"""Access: the offline accessibility layer, a Voice Access + NVDA hybrid inside Inzwi.

See README.md in this folder and docs/MODULES.md."""

from __future__ import annotations

from src.control.offline.access.grammar import AccessCommand, match
from src.control.offline.access.navigator import (
    AccessContext,
    AccessResult,
    AccessSession,
    describe_window,
    run,
    split_title,
    where_am_i,
)
from src.control.offline.access.presence import ROLE_WORDS, FocusFollower, MouseWatcher, focus_line
from src.control.offline.access.profiles import (
    HYBRID,
    PROFILE,
    PROFILES,
    QUIET,
    READER,
    SMART,
    VOICE_ACCESS,
    Profile,
    ProfileState,
    match_profile,
)
from src.control.offline.access.watcher import ScreenWatcher

__all__ = ["AccessCommand", "AccessContext", "AccessResult", "AccessSession", "FocusFollower", "HYBRID",
           "MouseWatcher", "PROFILE", "PROFILES", "Profile", "ProfileState", "QUIET", "READER", "ROLE_WORDS", "SMART",
           "ScreenWatcher", "VOICE_ACCESS", "describe_window", "focus_line", "match", "match_profile", "run", "split_title",
           "where_am_i"]
