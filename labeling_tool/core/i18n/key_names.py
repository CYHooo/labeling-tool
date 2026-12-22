"""Key names as the user's keyboard shows them.

The string tables and the tooltips name keys the PC way ("Ctrl+S", "Del").
Qt already maps Ctrl shortcuts to Command on macOS, so only the text differs
there: tr() and the few tooltips built outside it pass through
platform_key_names(), and every other platform keeps its text untouched.
"""

from __future__ import annotations

import re
import sys

# "Ctrl+S" / "Ctrl+Shift+Z": a single key, written the Mac way without "+"
_CTRL_KEY = re.compile(r"Ctrl\+(Shift\+)?([A-Z0-9])(?![A-Za-z0-9])")
# "Ctrl+drag" and its translations: the modifier in front of a word
_CTRL_WORD = re.compile(r"Ctrl\+")
# "Del" as a key name, never the start of "Delete"
_DEL_KEY = re.compile(r"(?<![A-Za-z])Del(?![A-Za-z])")


def is_macos() -> bool:
    """Looked up on every call, so tests can stand in for a Mac."""
    return sys.platform == "darwin"


def mac_key_names(text: str) -> str:
    """Ctrl+S -> ⌘S, Ctrl+Shift+Z -> ⇧⌘Z, Ctrl+drag -> ⌘+drag, Del -> ⌫."""
    text = _CTRL_KEY.sub(
        lambda m: ("⇧" if m.group(1) else "") + "⌘" + m.group(2), text)
    text = _CTRL_WORD.sub("⌘+", text)
    return _DEL_KEY.sub("⌫", text)


def platform_key_names(text: str) -> str:
    """The text with the key names of the platform the tool runs on."""
    return mac_key_names(text) if is_macos() else text
