"""One-time alerts: "tell me when Sam arrives at the airport", then never again.

They're kept and sent by Marauder’s Map itself, not by a Home Assistant automation, because an automation can't take itself
away afterwards. Rules, in short:
  - Arriving at or leaving one place: a saved place, or a spot picked just for this alert. Such a spot is kept only in
    the alert, so it's never a zone, never sent to a phone, and gone with the alert.
  - Each picked person sets it off once. After the last one the alert is gone. If it doesn't go off by `until`, it goes
    away without a message.
  - Someone who's already there (or already away) when it's made has to leave (or come) first.
  - It has to stay that way for SETTLE_S, so driving past a spot or one stray reading doesn't use the alert up.
  - Where everyone was is saved with the alert, so an arrival while Home Assistant restarts still counts. That it went
    off is saved before it's sent, so a restart can't send it twice.

In a saved alert, `there` is who was at the place when last looked, `due` who set it off but isn't sent yet, and `done`
whose message went out.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from homeassistant.const import STATE_HOME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, State, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.util.location import distance

from .const import notice_tag
from .i18n import tr

if TYPE_CHECKING:
    from .hub import ClanRadar

_LOGGER = logging.getLogger(__name__)

ARRIVE, LEAVE = "arrive", "leave"
SETTLE_S = 60            # arrived (or left) for this long before it counts
SLACK_M = 100            # a reading's own error counts for them being there up to this far, as Home Assistant does it
ROUGH_M = 250            # a reading this vague doesn't say where they are
LONGEST_S = 366 * 86400
MOST = 100
TRIES = 5                # for a message no phone took
HOME_ZONE = "zone.home"


class Refused(ValueError):
    """One that can't be saved, with a code the card has words for."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class OneTimeAlerts:
    def __init__(self, fl: ClanRadar) -> None:
        self.fl = fl
        self.hass = fl.hass
        self._lock = asyncio.Lock()                                    # one change to the saved list at a time
        self._settling: dict[tuple[str, str], CALLBACK_TYPE] = {}      # (alert, person) -> stop waiting
        self._tries: dict[tuple[str, str], int] = {}
        self._unsub: CALLBACK_TYPE | None = None
        self._unsub_start: CALLBACK_TYPE | None = None

    @property
    def alerts(self) -> list[dict[str, Any]]:
        return self.fl.data.get("one_time", [])

    def get(self, alert_id: str) -> dict[str, Any] | None:
        return next((a for a in self.alerts if a["id"] == alert_id), None)

    # ---------- lifecycle ----------
    @callback
    def load(self) -> None:
        self._drop_old(time.time())
        self._listen()
        # People who moved while Home Assistant was off. Not before it has started: their places aren't back yet.
        self._unsub_start = async_at_started(self.hass, self._started)

    async def _started(self, _hass: Any) -> None:
        self._look_at_all()

    @callback
    def unload(self) -> None:
        for stop in (self._unsub, self._unsub_start, *self._settling.values()):
            if stop:
                stop()
        self._unsub = self._unsub_start = None
        self._settling.clear()

    async def async_tick(self, now: float) -> None:
        """Every half minute: the ones that waited long enough go away, and a message that couldn't go out is tried again."""
        async with self._lock:
            if self._drop_old(now):
                await self.fl.async_save()
                self._listen()
        for alert in list(self.alerts):
            for person in list(alert.get("due", [])):
                await self._async_send(alert["id"], person)

    def _drop_old(self, now: float) -> bool:
        busy = {aid for aid, _ in self._settling}
        old = {a["id"] for a in self.alerts if a["until"] <= now and a["id"] not in busy
               and not (a.get("due") and a["until"] > now - 3600)}
        if old:
            self._keep([a for a in self.alerts if a["id"] not in old])
        return bool(old)

    def _keep(self, alerts: list[dict[str, Any]]) -> None:
        if alerts:
            self.fl.data["one_time"] = alerts
        else:
            self.fl.data.pop("one_time", None)
        left = {a["id"] for a in alerts}
        for key in [k for k in self._settling if k[0] not in left]:
            self._settling.pop(key)()

    # ---------- changing them (the card, admins only) ----------
    async def async_set(self, alert: dict[str, Any], alert_id: str | None = None) -> None:
        """Make one, or change the one with this id. `alert` has people, type, zone or spot, subs, until, open and lang."""
        now = time.time()
        if not now < alert["until"] <= now + LONGEST_S:
            raise Refused("over", "It has to wait until some time in the coming year")
        if bool(alert.get("zone")) == bool(alert.get("spot")):
            raise Refused("no_place", "Pick a saved place or a spot")
        if alert.get("zone") and self.hass.states.get(alert["zone"]) is None:
            raise Refused("no_place", "That place isn't there any more")
        if not any(alert["subs"].values()):
            raise Refused("no_phone", "Pick at least one phone")
        async with self._lock:
            old = self.get(alert_id) if alert_id else None
            if alert_id and old is None:
                raise Refused("gone", "That alert has already gone off")
            if old is None and len(self.alerts) >= MOST:
                raise Refused("too_many", "That's a lot of one-time alerts")
            new = {**(old or {"id": uuid4().hex[:12], "made": int(now)}), **alert, "due": [], "done": []}
            if old:
                new["owner"] = old["owner"]
            place = ("zone", "spot")
            same = bool(old) and all(old.get(k) == new.get(k) for k in place)
            known = old.get("there", {}) if same else {}
            new["there"] = {
                p: known[p] if p in known else there for p in new["people"]
                if (there := self._is_there(new, p)) is not None or p in known
            }
            if same and old["type"] == new["type"]:
                # Only who gets it, how long it waits or who it's about changed: whoever set it off already is done.
                new["due"] = [p for p in old.get("due", []) if p in new["people"]]
                new["done"] = [p for p in old.get("done", []) if p in new["people"]]
                if len(new["done"]) == len(new["people"]):
                    new["done"] = []  # only people who already set it off: then it's meant for their next time
            for p in {*(old or {}).get("people", []), *new["people"]}:
                if stop := self._settling.pop((new["id"], p), None):
                    stop()
            self._keep([new if a is old else a for a in self.alerts] if old else [*self.alerts, new])
            await self.fl.async_save()
        self._listen()
        self._look_at_all()

    async def async_set_phones(self, alert_id: str, user_id: str, phones: list[str]) -> None:
        """"Get these too" and "Stop getting": which of this login's phones get it."""
        async with self._lock:
            alert = self.get(alert_id)
            if alert is None:
                raise Refused("gone", "That alert has already gone off")
            subs = {u: s for u, s in alert["subs"].items() if u != user_id}
            alert["subs"] = {**subs, user_id: phones} if phones else subs
            await self.fl.async_save()

    async def async_remove(self, alert_id: str) -> None:
        async with self._lock:
            self._keep([a for a in self.alerts if a["id"] != alert_id])
            await self.fl.async_save()
        self._listen()

    # ---------- who is where ----------
    def _is_there(self, alert: dict[str, Any], person: str) -> bool | None:
        """Whether they're at the alert's place, worked out as Home Assistant does it for zones. None: can't tell."""
        st = self.hass.states.get(person)
        if st is None or st.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        lat, lon = st.attributes.get("latitude"), st.attributes.get("longitude")
        spot, zone = alert.get("spot"), None
        if not spot:
            zone = self.hass.states.get(alert["zone"])
            if zone is None:
                return None
            spot = {"lat": zone.attributes.get("latitude"), "lon": zone.attributes.get("longitude"),
                    "radius": zone.attributes.get("radius") or 100}
        if lat is None or lon is None or spot["lat"] is None or spot["lon"] is None:
            # Followed by a router or a Bluetooth beacon: only the name of the place they're at is known.
            return None if zone is None else st.state == (STATE_HOME if zone.entity_id == HOME_ZONE else zone.name)
        acc = st.attributes.get("gps_accuracy") or 0
        if acc > max(ROUGH_M, spot["radius"]):
            return None
        away = distance(lat, lon, spot["lat"], spot["lon"])
        return None if away is None else away - min(acc, SLACK_M) < spot["radius"]

    @callback
    def _listen(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        people = {p for a in self.alerts for p in a["people"]}
        if people:
            self._unsub = async_track_state_change_event(self.hass, sorted(people), self._moved)

    @callback
    def _moved(self, event: Event) -> None:
        self._look_at_all(event.data["entity_id"])

    @callback
    def _look_at_all(self, person: str | None = None) -> None:
        for alert in self.alerts:
            for p in alert["people"]:
                if person in (None, p):
                    self._look(alert, p)

    def _was(self, alert: dict[str, Any], person: str) -> bool | None:
        """Where they were when last looked. Nothing known yet, like a phone that was off when the alert was made: turning
        up at the place counts as arriving there, but someone has to be seen there before they can leave."""
        was = alert["there"].get(person)
        return False if was is None and alert["type"] == ARRIVE else was

    @callback
    def _look(self, alert: dict[str, Any], person: str) -> None:
        if person in alert["done"] or person in alert["due"]:
            return
        there, was, key = self._is_there(alert, person), self._was(alert, person), (alert["id"], person)
        if there is None:
            return
        if was is None:
            alert["there"][person] = there
            self.fl.entry.async_create_background_task(self.hass, self.fl.async_save(), "clan_radar one-time alert seen")
        elif there == was:
            if stop := self._settling.pop(key, None):  # only drove past, or one stray reading
                stop()
        elif key not in self._settling and alert["until"] > time.time():

            @callback
            def _settled(_now: Any) -> None:
                self._settling.pop(key, None)
                self._changed(*key)

            self._settling[key] = async_call_later(self.hass, SETTLE_S, _settled)

    @callback
    def _changed(self, alert_id: str, person: str) -> None:
        """They came or went, and it lasted."""
        alert = self.get(alert_id)
        if alert is None or person not in alert["people"]:
            return
        there = self._is_there(alert, person)
        if there is None or there == self._was(alert, person):
            return
        alert["there"][person] = there
        if there == (alert["type"] == ARRIVE):
            alert["due"].append(person)
        self.fl.entry.async_create_background_task(
            self.hass, self._async_went_off(alert_id, person), f"clan_radar one-time alert {alert_id}")

    async def _async_went_off(self, alert_id: str, person: str) -> None:
        async with self._lock:
            await self.fl.async_save()
        await self._async_send(alert_id, person)

    # ---------- the message ----------
    async def _async_send(self, alert_id: str, person: str) -> None:
        key = (alert_id, person)
        async with self._lock:
            alert = self.get(alert_id)
            if alert is None or person not in alert["due"]:
                return
            phones = sorted({s for svcs in alert["subs"].values() for s in svcs})
            ready = [s for s in phones if self.hass.services.has_service("notify", s)]
            if phones and not ready:
                return  # right after a restart the phones' own notify actions come a little later: the next tick tries again
            payload = self._message(alert, person)
            alert["due"] = [p for p in alert["due"] if p != person]
            alert["done"] = [*alert["done"], person]
            if all(p in alert["done"] for p in alert["people"]):
                self._keep([a for a in self.alerts if a["id"] != alert_id])
            await self.fl.async_save()
        self._listen()
        results = await asyncio.gather(
            *(self.hass.services.async_call("notify", s, payload, blocking=True) for s in ready), return_exceptions=True)
        for svc, res in zip(ready, results, strict=True):
            if isinstance(res, BaseException):
                _LOGGER.warning("Couldn't send a one-time alert to notify.%s: %s", svc, res)
        if ready and all(isinstance(r, BaseException) for r in results):
            await self._async_put_back(alert, person)
        else:
            self._tries.pop(key, None)

    async def _async_put_back(self, alert: dict[str, Any], person: str) -> None:
        """No phone took it, so it hasn't gone off yet."""
        key = (alert["id"], person)
        self._tries[key] = self._tries.get(key, 0) + 1
        if self._tries[key] >= TRIES:
            self._tries.pop(key)
            return
        async with self._lock:
            now = self.get(alert["id"])
            if now is None:
                now = alert
                self._keep([*self.alerts, alert])
            now["done"] = [p for p in now["done"] if p != person]
            now["due"] = [*now["due"], person]
            await self.fl.async_save()
        self._listen()

    def _message(self, alert: dict[str, Any], person: str) -> dict[str, Any]:
        lang = alert.get("lang")
        st = self.hass.states.get(person)
        who = (st.name if st else person).split(" ")[0]
        text = "{who} arrived at {place}" if alert["type"] == ARRIVE else "{who} left {place}"
        page = alert.get("open") or self.fl.card_page
        return {
            "title": "Marauder’s Map",
            "message": tr(text, lang, who=who, place=self._place_name(alert, lang)),
            "data": {"tag": notice_tag(f"cr1_{alert['id']}", person), "channel": "Marauder’s Map alerts", "priority": "high", "ttl": 0,
                     **({"clickAction": page, "url": page} if page else {})},
        }

    def _place_name(self, alert: dict[str, Any], lang: str | None) -> str:
        if alert.get("spot"):
            return alert["spot"]["name"]
        if alert["zone"] == HOME_ZONE:
            return tr("Home", lang)
        zone: State | None = self.hass.states.get(alert["zone"])
        return zone.name if zone else alert["zone"]

    # ---------- for the card ----------
    def info(self) -> list[dict[str, Any]]:
        keys = ("id", "owner", "people", "type", "zone", "spot", "subs", "until", "open", "done")
        return [{k: a.get(k) for k in keys} for a in self.alerts]
