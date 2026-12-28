"""Days off for a saved place: school holidays, a closed day, a late start.

"Hasn't arrived" alerts for that place stay quiet then, and start again by themselves. Every other alert carries on.

The alerts are Home Assistant automations (written by the card), so they read the days off from a state,
`clan_radar.days_off`: {"places": {"zone.school": [{"start": "2026-12-21T00:00", "end": "2027-01-04T00:00"}]}}.
Times are the home's own wall clock, and `end` is the first minute that isn't off any more. With no such state (none
saved, or Marauder’s Map isn't running) an alert goes off as usual: a missed alert is worse than one too many.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN

if TYPE_CHECKING:
    from .hub import ClanRadar

STATE = f"{DOMAIN}.days_off"
NAME_MAX = 60
MOST = 100                       # per place
LONGEST = timedelta(days=400)
KEEP = timedelta(days=1)         # over for this long: it goes away by itself
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_MOMENT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


class Refused(ValueError):
    """One that can't be saved, with a code the card has words for."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _moment(text: str, end: bool) -> datetime:
    """The moment a start or an end stands for. A whole day ends when the next one starts."""
    if _DAY.fullmatch(text):
        return datetime.fromisoformat(text) + timedelta(days=1 if end else 0)
    if _MOMENT.fullmatch(text):
        return datetime.fromisoformat(text)
    raise ValueError(text)


def window(entry: dict[str, Any]) -> tuple[datetime, datetime]:
    return _moment(entry["start"], False), _moment(entry["end"], True)


def _now() -> datetime:
    """The home's wall clock, as the alerts' own `now()` has it."""
    return dt_util.now().replace(tzinfo=None)


def clean(name: Any, start: str, end: str) -> dict[str, Any]:
    entry = {"name": " ".join(str(name or "").split())[:NAME_MAX], "start": start, "end": end}
    try:
        first, last = window(entry)
    except (ValueError, OverflowError) as err:
        raise Refused("bad_date", "That isn't a date") from err
    if last <= first:
        raise Refused("backwards", "It has to end after it starts")
    if last - first > LONGEST:
        raise Refused("too_long", "That's longer than a year")
    if last <= _now():
        raise Refused("over", "That's already over")
    return entry


def info(fl: ClanRadar) -> dict[str, list[dict[str, Any]]]:
    """For the card: every place's days off, the first one first."""
    return {zone: sorted(entries, key=window) for zone, entries in fl.data.get("days_off", {}).items() if entries}


async def async_save(fl: ClanRadar, zone: str, entry: dict[str, Any], entry_id: str | None = None) -> None:
    """Add one, or change the one with this id."""
    places = {z: list(es) for z, es in fl.data.get("days_off", {}).items()}
    entries = places.setdefault(zone, [])
    at = next((i for i, e in enumerate(entries) if e["id"] == entry_id), None) if entry_id else None
    if entry_id and at is None:
        raise Refused("gone", "That day off isn't there any more")
    if at is None:
        if len(entries) >= MOST:
            raise Refused("too_many", "That's a lot of days off for one place")
        entries.append({"id": uuid4().hex[:12], **entry})
    else:
        entries[at] = {"id": entry_id, **entry}
    await _store(fl, places)


async def async_remove(fl: ClanRadar, zone: str, entry_id: str | None = None) -> None:
    """Take one away, or with no id all of a place's (the place itself was removed)."""
    places = {z: list(es) for z, es in fl.data.get("days_off", {}).items()}
    places[zone] = [e for e in places.get(zone, []) if entry_id and e["id"] != entry_id]
    await _store(fl, places)


async def async_tidy(fl: ClanRadar) -> None:
    """The ones that are over go away by themselves."""
    limit = _now() - KEEP
    places = fl.data.get("days_off", {})
    if any(window(e)[1] < limit for es in places.values() for e in es):
        await _store(fl, {z: [e for e in es if window(e)[1] >= limit] for z, es in places.items()})


async def _store(fl: ClanRadar, places: dict[str, list[dict[str, Any]]]) -> None:
    places = {z: es for z, es in places.items() if es}
    if places:
        fl.data["days_off"] = places
    else:
        fl.data.pop("days_off", None)
    show(fl)
    await fl.async_save()


@callback
def show(fl: ClanRadar) -> None:
    """Put them where the alerts look. No names: every login in the home can read a state."""
    places = info(fl)
    if not places:
        fl.hass.states.async_remove(STATE)
        return
    out = {
        zone: [{"start": a.isoformat(timespec="minutes"), "end": b.isoformat(timespec="minutes")} for a, b in map(window, entries)]
        for zone, entries in places.items()
    }
    fl.hass.states.async_set(STATE, str(sum(map(len, out.values()))), {
        "friendly_name": "Marauder’s Map days off", "icon": "mdi:calendar-remove", "places": out,
    })
