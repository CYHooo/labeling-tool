"""Remember when we last checked for updates and which version was skipped.

last_check is a record, not a throttle: every launch checks. A 24-hour
throttle used to sit here, and it hid a release published a few hours after
the day's first launch until the next day -- users ended up pressing the
manual check button instead."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from labeling_tool.core.app_paths import user_data_home

STATE_NAME = "update-state.json"


@dataclass(frozen=True)
class UpdateState:
    last_check: str | None = None
    skipped_version: str | None = None
    # the version a sign-in last handed over to its installer
    handed_over: str | None = None


def _path(home: Path | None) -> Path:
    return (Path(home) if home is not None else user_data_home()) / STATE_NAME


def load(home: Path | None = None) -> UpdateState:
    try:
        data = json.loads(_path(home).read_text(encoding="utf-8"))
        return UpdateState(data.get("last_check"), data.get("skipped_version"),
                           data.get("handed_over"))
    except (OSError, ValueError, AttributeError):
        return UpdateState()


def save(st: UpdateState, home: Path | None = None) -> None:
    try:
        path = _path(home)
        # On Linux, the default home is an XDG directory that may not exist
        # yet on a fresh install -- app_home() (beside the exe) never needed
        # this because the exe's own directory always exists.
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(
            {"last_check": st.last_check, "skipped_version": st.skipped_version,
             "handed_over": st.handed_over},
            indent=2), encoding="utf-8")
    except OSError:
        pass  # a read-only install must not break the app over bookkeeping


def mark_checked(home: Path | None = None, now: datetime | None = None) -> None:
    st = load(home)
    save(replace(st, last_check=(now or datetime.now(timezone.utc)).isoformat()), home)


def skip_version(version: str, home: Path | None = None) -> None:
    save(replace(load(home), skipped_version=version), home)


def mark_handed_over(version: str, home: Path | None = None) -> None:
    save(replace(load(home), handed_over=version), home)
