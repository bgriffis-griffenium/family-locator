"""SOS: someone asks the family for help with one button.

A loud notification goes to the other adults' phones, with where they are. It overrides a location pause.
Like the crash check it needs the Home Assistant app on the phones that receive it, and it is not an
emergency service: nobody calls 911.
"""

from __future__ import annotations

import time
from typing import Any

from . import checkin, pause
from .const import notice_tag
from .i18n import tr

EVENT = "clan_radar_sos"
# A second tap within this long doesn't ring everyone again.
AGAIN_S = 30
# How long the "I'm OK" button stays.
OPEN_S = 3600


def active(fl, mid: str, now: float | None = None) -> int | None:
    """When their SOS was sent, while it's still open."""
    at = fl.sos.get(mid)
    now = time.time() if now is None else now
    return int(at) if at and now - at < OPEN_S else None


async def _phones(fl, mid: str, sender_uid: str) -> list[str]:
    """Everyone who should hear it: adults on the map, and Home Assistant admins who aren't kids.
    Admins count because a family often puts only some of its people on the map at first."""
    mine = {p["svc"] for p in checkin.owned_phones(fl, sender_uid)}
    out: list[str] = []
    for oid, om in fl.members.items():
        if oid != mid and not fl.is_kid(oid):
            out.append(fl._companion(om)[0])
    kids = {checkin.owner_user_id(fl, oid) for oid in fl.members if fl.is_kid(oid)}
    for user in await fl.hass.auth.async_get_users():
        if user.is_admin and user.is_active and not user.system_generated and user.id != sender_uid and user.id not in kids:
            out.extend(p["svc"] for p in checkin.owned_phones(fl, user.id))
    return list(dict.fromkeys(s for s in out if s and s not in mine))


async def _send(fl, svc: str, title: str, message: str, data: dict[str, Any]) -> None:
    await fl.hass.services.async_call("notify", svc, {"title": title, "message": message, "data": data}, blocking=False)


def _first(fl, mid: str) -> str:
    return fl.members[mid]["name"].split(" ")[0]


async def async_send(fl, user, member: str | None = None) -> dict[str, Any]:
    """Your own SOS only (kids too). Returns how many phones it went to."""
    from .safety import CrashWatch  # noqa: PLC0415

    mid = checkin.resolve_member(fl, user, member)
    now = time.time()
    if (last := fl.sos.get(mid)) and now - last < AGAIN_S:
        return {"sent": fl.sos_sent.get(mid, 0), "again": True}
    if pause.active(fl.members[mid]):
        await fl.async_resume(mid)  # asking for help means being found
    pos = None if fl.hidden(mid) else fl.pin(mid)
    first = _first(fl, mid)
    data = CrashWatch._loud(notice_tag("cr_sos", mid))
    data.update(fl.open_card() or {})
    if pos:
        maps = f"https://maps.google.com/?q={pos['lat']:.6f},{pos['lon']:.6f}"
        message = tr("{name} pressed SOS at {time}. Tap to see where.", name=first, time=fl.clock(now))
        data.setdefault("url", maps)
        data.setdefault("clickAction", maps)
        data["actions"] = [{"action": "URI", "title": tr("Open in Maps"), "uri": maps}]
    else:
        message = tr("{name} pressed SOS at {time}. Waiting for their location: check the map.", name=first, time=fl.clock(now))
    phones = await _phones(fl, mid, user.id)
    for svc in phones:
        await _send(fl, svc, tr("SOS: {name}", name=first), message, data)
    fl.sos[mid] = now
    fl.sos_sent[mid] = len(phones)
    fl.watch(mid)
    fl.hass.bus.async_fire(EVENT, {
        "member": mid, "name": fl.members[mid]["name"], "person": fl.members[mid].get("person"),
        "latitude": pos and pos["lat"], "longitude": pos and pos["lon"], "phones": len(phones),
    })
    return {"sent": len(phones), "again": False}


async def async_ok(fl, user, member: str) -> None:
    """The all-clear, from the same person."""

    mid = checkin.resolve_member(fl, user, member)
    if not fl.sos.pop(mid, None):
        return
    first = _first(fl, mid)
    for svc in await _phones(fl, mid, user.id):
        await _send(fl, svc, tr("{name} is OK", name=first), tr("{name} cancelled the SOS.", name=first),
                    {"tag": notice_tag("cr_sos", mid)})
