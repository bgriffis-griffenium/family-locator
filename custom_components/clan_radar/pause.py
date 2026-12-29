"""Pause my location: someone turns their own location off for a while.

The phone keeps sending; the server throws it away. Nothing recorded during a pause is kept, also when the
phone only delivers it afterwards (it queues while it has no signal). While paused, their tracker has no
position, so Home Assistant says neither home nor away.

Adults only, for their own login. An admin can allow a particular kid.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

# How long a finished pause is remembered, to refuse what a phone delivers late. Longer than the 7 days
# hub.BACKFILL_SECONDS would ever call late, and than a phone plausibly queues.
KEEP_S = 30 * 86400
CHOICES = ("hour", "tomorrow", "indefinite")


def active(m: dict[str, Any], now: float | None = None) -> dict[str, Any] | None:
    """The pause running now, or None."""
    p = m.get("pause")
    if not p:
        return None
    now = time.time() if now is None else now
    return p if p.get("until") is None or now < p["until"] else None


def covered(m: dict[str, Any], tst: float) -> bool:
    """Whether a location taken at `tst` falls inside a pause, running or past."""
    p = m.get("pause")
    if p and tst >= p["at"] and (p.get("until") is None or tst < p["until"]):
        return True
    return any(at <= tst < end for at, end in m.get("pauses", ()))


def until_for(choice: str, now: float, local: datetime) -> int | None:
    """When a pause ends. `local` is the current local time; "tomorrow" means the next midnight."""
    if choice == "hour":
        return int(now) + 3600
    if choice == "tomorrow":
        midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return int(midnight.timestamp())
    if choice == "indefinite":
        return None
    raise ValueError(f"Unknown length: {choice}")


def start(m: dict[str, Any], choice: str, now: float, local: datetime) -> None:
    until = until_for(choice, now, local)
    old = active(m, now)
    # Pausing again while paused changes the end, not the start.
    m["pause"] = {"at": old["at"] if old else int(now), "until": until}


def finish(m: dict[str, Any], now: float) -> bool:
    """End the pause (resumed or run out) and remember its window. True when there was one."""
    p = m.pop("pause", None)
    if not p:
        return False
    end = int(now) if p.get("until") is None else min(int(now), p["until"])
    past = [w for w in m.get("pauses", []) if w[1] > now - KEEP_S]
    m["pauses"] = [*past, [p["at"], end]]
    return True


def may_pause(own: bool, kid: bool, allowed: bool) -> bool:
    return own and (not kid or allowed)
