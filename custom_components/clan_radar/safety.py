"""Crash detection.

A crash stops a car almost instantly. Brakes can't: even a panic stop sheds at most
about 1 g (~22 mph every second), and traffic slows people down over 10-60 seconds.
So a possible crash is a GPS reading at highway speed followed, a second or two
later, by one near zero, at a rate no brakes can produce, and then staying stopped.
One wrong GPS speed looks the same, even indoors, so the phone must also have really
been driving: it ends up somewhere it wasn't a moment before (drove()).
Only then is the person asked "Are you OK?", and only if they don't answer (or say
they need help) are the other parents alerted.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import Event, HomeAssistant, callback

from .const import notice_tag
from .i18n import tr

if TYPE_CHECKING:
    from .hub import ClanRadar

_LOGGER = logging.getLogger(__name__)

MPH_TO_MS = 0.44704
G = 9.81

MIN_MPH = 25          # must have been going at least this fast
STOP_MPH = 5          # ...and then be at or below this
MAX_GAP_S = 6         # between two readings no more than this far apart
MIN_G = 0.9           # faster than brakes can stop a car
CONFIRM_S = 60        # and still stopped (within 100 m) a minute later
ANSWER_S = 60         # time to answer "Are you OK?" before parents are alerted
NUDGE_S = 30          # no answer yet: ring and speak again at this point
MAX_ACC_M = 40        # ignore poor GPS fixes

# Was the phone really driving? Told by where it was before, never by the speed alone.
RUN_UP_S = 30         # look back this far for the drive
AWAY_M = 25           # ...in which it got at least this far
PACE_MS = 3.0         # ...faster than walking or indoor GPS drift
QUIET_S = 15          # a silence this long can hide a whole drive (no signal, or a phone that reports seldom)
QUIET_AWAY_M = 50     # ...if it was at least this far away before the silence
POOR_ACC_M = 100      # a reading this vague doesn't say where the phone was

ACTION_OK = "CLAN_RADAR_OK_"
ACTION_HELP = "CLAN_RADAR_HELP_"
ACTION_ACK = "CLAN_RADAR_ACK_"
EVENT = "clan_radar_crash"


def _meters(a: dict[str, Any], b: dict[str, Any]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(h))


def _travelled(earlier: list[dict[str, Any]], stop: dict[str, Any]) -> bool:
    """Whether the phone came to `stop` from somewhere else, going by the readings before it (oldest first)."""
    came, after = False, stop["tst"]
    for q in reversed(earlier):
        if (q.get("acc") or 0) > POOR_ACC_M:
            continue
        age, away = stop["tst"] - q["tst"], _meters(q, stop)
        accs = q.get("acc") or 0, stop.get("acc") or 0
        if after - q["tst"] > QUIET_S:
            # It was silent from here on, so whether they drove off shows in how far away this was.
            return away >= max(QUIET_AWAY_M, math.hypot(*accs))
        if age > RUN_UP_S:
            return came
        if age > 0 and away >= max(AWAY_M, *accs) and away / age >= PACE_MS:
            came = True
        after = q["tst"]
    return came or after == stop["tst"]   # no reading before it at all: nothing says it was parked


def drove(before: list[dict[str, Any]], stop: dict[str, Any]) -> bool:
    """Whether the phone was really driving when it stopped at `stop`. `before` holds its readings up to and
    including the fast one, oldest first.

    After a crash the phone lies somewhere it wasn't half a minute earlier. After a false speed at home it's
    where it was all along. A speed that came out of nowhere, quicker than any car can pull away, is false too:
    then only what came before it counts, as its position may have jumped along with it.
    """
    for i in range(len(before) - 1, 0, -1):
        a, b = before[i - 1], before[i]
        dt = b["tst"] - a["tst"]
        if stop["tst"] - a["tst"] > RUN_UP_S or dt > MAX_GAP_S:
            break
        # An iPhone lying still often says -1, "speed unknown"; that counts as standing still here.
        gain = max(b.get("vel") or 0, 0) - max(a.get("vel") or 0, 0)
        if dt > 0 and gain / 3.6 / dt / G >= MIN_G:
            return i > 1 and _travelled(before[:i - 1], a)
    return _travelled(before[:-1], stop)


class CrashWatch:
    PER_MEMBER = ("cases",)  # cleared when someone is removed (ClanRadar._forget)

    def __init__(self, fl: ClanRadar) -> None:
        self.fl = fl
        self.hass: HomeAssistant = fl.hass
        self.cases: dict[str, dict[str, Any]] = {}
        self._unsub = self.hass.bus.async_listen("mobile_app_notification_action", self._on_action)

    def unload(self) -> None:
        self._unsub()

    # ----- detection -----
    @callback
    def on_point(self, mid: str, prev: dict[str, Any] | None, p: dict[str, Any], seen: Iterable[dict[str, Any]] = ()) -> None:
        """`seen` holds every reading known of where they've been lately, in any order."""
        case = self.cases.get(mid)
        if case and case["stage"] == "watch":
            # Moving again, or clearly somewhere else: it was a stop, not a crash.
            if self.fl._mph(p) > STOP_MPH + 3 or _meters(case, p) > 100:
                _LOGGER.info("Crash check for %s cleared: moving again", mid)
                self.cases.pop(mid, None)
            return
        if case or prev is None:
            return
        dt = p["tst"] - prev["tst"]
        v0, v1 = self.fl._mph(prev), self.fl._mph(p)
        if not (0 < dt <= MAX_GAP_S and v0 >= MIN_MPH and v1 <= STOP_MPH):
            return
        if (prev.get("acc") or 0) > MAX_ACC_M or (p.get("acc") or 0) > MAX_ACC_M:
            return
        g = (v0 - v1) * MPH_TO_MS / dt / G
        if g < MIN_G:
            return
        before = sorted((q for q in seen if q["tst"] < prev["tst"]), key=lambda q: q["tst"])
        if not drove([*before, prev], p):
            _LOGGER.info("No crash for %s: %.0f -> %.0f mph in %ss, but the phone hadn't been driving", mid, v0, v1, dt)
            return
        _LOGGER.warning("Possible crash for %s: %.0f -> %.0f mph in %ss (%.1f g)", mid, v0, v1, dt, g)
        self.cases[mid] = {
            "stage": "watch", "t": p["tst"], "lat": p["lat"], "lon": p["lon"],
            "from_mph": round(v0), "g": round(g, 1), "test": False,
        }

    @callback
    def tick(self, now: float) -> None:
        for mid, case in list(self.cases.items()):
            if mid not in self.fl.members:
                self.cases.pop(mid, None)
            elif case["stage"] == "watch" and now - case["t"] >= CONFIRM_S:
                self._ask(mid, case, now)
            elif case["stage"] == "asked" and now - case["asked"] >= ANSWER_S:
                self._alert(mid, case, "didn't answer")
            elif case["stage"] == "asked" and not case.get("nudged") and now - case["asked"] >= NUDGE_S:
                case["nudged"] = True
                self._send_ask(mid, case, again=True)
            elif case["stage"] == "done" and now - case.get("closed", now) > 3600:
                self.cases.pop(mid, None)

    def test(self, mid: str) -> None:
        """Run the whole flow for a member, clearly marked as a test."""
        p = self.fl.last.get(mid) or {"lat": 0.0, "lon": 0.0}
        case = {"stage": "watch", "t": time.time(), "lat": p["lat"], "lon": p["lon"], "from_mph": 45, "g": 0, "test": True}
        self.cases[mid] = case
        self._ask(mid, case, time.time())

    # ----- asking and alerting -----
    def _notify(self, svc: str, title: str, message: str, data: dict[str, Any]) -> None:
        self.hass.async_create_task(
            self.hass.services.async_call("notify", svc, {"title": title, "message": message, "data": data}, blocking=False)
        )

    @staticmethod
    def _loud(tag: str) -> dict[str, Any]:
        """Hardest-to-miss notification the Home Assistant app can show, on iPhone and Android.

        Android: rings through the alarm stream (alarms get through silent mode), at once, can't be
        swiped away while locked. iPhone: a Critical Alert, which sounds even on mute and in Focus.
        Each app ignores the other platform's keys.
        """
        return {
            "tag": tag,
            # Android
            "ttl": 0, "priority": "high", "channel": "alarm_stream", "importance": "max",
            "persistent": True, "sticky": "true", "vibrationPattern": "0,900,300,900,300,900",
            # iPhone
            "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}, "interruption-level": "critical"},
        }

    def _speak(self, mid: str, text: str) -> None:
        """Say it out loud on Android (through the car too, if the phone is on its Bluetooth)."""
        m = self.fl.members.get(mid) or {}
        svc = self.fl._companion(m)[0]
        if svc and m.get("platform") == "android":
            self._notify(svc, "", "TTS", {"ttl": 0, "priority": "high", "media_stream": "alarm_stream_max", "tts_text": text})

    def _ask(self, mid: str, case: dict[str, Any], now: float) -> None:
        m = self.fl.members[mid]
        svc = self.fl._companion(m)[0]
        case["asked"] = now
        if not svc:
            self._alert(mid, case, "has no Home Assistant app to ask")
            return
        case["stage"] = "asked"
        self._send_ask(mid, case)

    def _send_ask(self, mid: str, case: dict[str, Any], again: bool = False) -> None:
        svc = self.fl._companion(self.fl.members[mid])[0]
        if not svc:
            return
        pre = tr("TEST: ") if case["test"] else ""
        left = tr("30 seconds") if again else tr("a minute")
        test = tr("This is a test.") + " " if case["test"] else ""
        data = self._loud(notice_tag("cr_crash", mid))
        data["actions"] = [
            {"action": ACTION_OK + mid, "title": tr("I'm OK")},
            {"action": ACTION_HELP + mid, "title": tr("Need help")},
        ]
        self._notify(
            svc, pre + tr("Are you OK?"),
            tr("It looks like you stopped suddenly from {speed}. If you don't answer in {left}, your family will be alerted.",
               speed=self.fl.speed_text(case["from_mph"]), left=left),
            data,
        )
        self._speak(mid, test + tr("Possible crash detected. Are you OK? Tap I'm OK on your phone, or your family will be alerted in {left}.", left=left))

    def _clear(self, mid: str) -> None:
        svc = self.fl._companion(self.fl.members.get(mid) or {})[0]
        if svc:
            self._notify(svc, "", "clear_notification", {"tag": notice_tag("cr_crash", mid)})

    def _clear_alert(self, mid: str) -> None:
        """Clear the sticky crash alert from every phone and dismiss the HA persistent notification."""
        for om in self.fl.members.values():
            svc = self.fl._companion(om)[0]
            if svc:
                self._notify(svc, "", "clear_notification", {"tag": notice_tag("cr_crash_alert", mid)})
        self.hass.async_create_task(
            self.hass.services.async_call(
                "persistent_notification", "dismiss", {"notification_id": f"cr_crash_{mid}"}, blocking=False
            )
        )

    def _member_for_user(self, user_id: str | None) -> tuple[str | None, str]:
        if user_id:
            for oid, om in self.fl.members.items():
                person = om.get("person")
                st = self.hass.states.get(person) if person else None
                if st and st.attributes.get("user_id") == user_id:
                    return oid, om["name"].split(" ")[0]
        return None, tr("Someone")

    def _alert(self, mid: str, case: dict[str, Any], why: str) -> None:
        m = self.fl.members[mid]
        first = m["name"].split(" ")[0]
        case["stage"] = "done"
        case["closed"] = time.time()
        pre = tr("TEST: ") if case["test"] else ""
        test = tr("This is a test.") + " " if case["test"] else ""
        why_text = tr(why)  # the event and the log keep the English reason, for automations
        when = self.fl.clock(case["t"])
        maps = f"https://maps.google.com/?q={case['lat']:.6f},{case['lon']:.6f}"
        msg = tr("{name} stopped suddenly from {speed} at {time} and {why}. Tap to see where.",
                 name=first, speed=self.fl.speed_text(case["from_mph"]), time=when, why=why_text)
        data = self._loud(notice_tag("cr_crash_alert", mid))
        # Tapping it opens the card; with no card page known yet, the Maps link (it says "Tap to see where").
        data.update(self.fl.open_card() or {"clickAction": maps, "url": maps})
        data.update({
            "actions": [
                {"action": "URI", "title": tr("Open in Maps"), "uri": maps},
                {"action": ACTION_ACK + mid, "title": tr("Got it")},
            ],
        })
        sent = 0
        for oid, om in self.fl.members.items():
            # A test never reaches anyone else: its "family alert" goes back to the same phone.
            if (oid != mid) if case["test"] else (oid == mid or om.get("kid")):
                continue
            svc = self.fl._companion(om)[0]
            if svc:
                self._notify(svc, pre + tr("Possible crash: {name}", name=first), msg, data)
                self._speak(oid, test + tr("Marauder’s Map alert. {name} may have been in a crash and {why}. Check your phone for the location.",
                                           name=first, why=why_text))
                sent += 1
        self.hass.async_create_task(
            self.hass.services.async_call(
                "persistent_notification", "create",
                {"title": pre + tr("Possible crash: {name}", name=first), "message": f"{msg}\n\n[{tr('Open in Maps')}]({maps})",
                 "notification_id": f"cr_crash_{mid}"},
                blocking=False,
            )
        )
        self.hass.bus.async_fire(EVENT, {
            "member": mid, "name": m["name"], "person": m.get("person"), "latitude": case["lat"],
            "longitude": case["lon"], "from_mph": case["from_mph"], "reason": why, "test": case["test"],
        })
        _LOGGER.warning("Crash alert for %s sent to %s phone(s): %s", mid, sent, why)

    def _on_ack(self, mid: str, event: Event) -> None:
        """Clear the alert everywhere and tell the rest of the family who has it (first tap wins)."""
        self._clear_alert(mid)
        case = self.cases.get(mid)
        if not case or case.get("acked_by"):
            return
        acker_id, acker_name = self._member_for_user(event.context.user_id)
        case["acked_by"] = acker_id or acker_name
        case["closed"] = time.time()
        m = self.fl.members.get(mid)
        first = m["name"].split(" ")[0] if m else mid
        tag = {"tag": notice_tag("cr_crash_ack", mid)}
        if case["test"]:
            svc = self.fl._companion(m or {})[0]
            if svc:
                self._notify(svc, tr("TEST: Crash alert acknowledged"), tr("{name} got the test alert.", name=acker_name), tag)
        else:
            msg = tr("{name} got the crash alert for {person} and is on it.", name=acker_name, person=first)
            for oid, om in self.fl.members.items():
                if oid == acker_id or (oid != mid and om.get("kid")):
                    continue
                svc = self.fl._companion(om)[0]
                if svc:
                    self._notify(svc, tr("Crash alert: {name}", name=first), msg, tag)
        _LOGGER.info("Crash alert for %s acknowledged by %s", mid, acker_name)

    @callback
    def _on_action(self, event: Event) -> None:
        action = event.data.get("action") or ""
        if action.startswith(ACTION_ACK):
            self._on_ack(action[len(ACTION_ACK):], event)
            return
        for prefix in (ACTION_OK, ACTION_HELP):
            if action.startswith(prefix):
                mid = action[len(prefix):]
                case = self.cases.get(mid)
                if not case or case["stage"] == "done":
                    return
                if prefix == ACTION_OK:
                    _LOGGER.info("%s answered I'm OK", mid)
                    case["stage"] = "done"
                    case["closed"] = time.time()
                    self._clear(mid)
                else:
                    self._alert(mid, case, "asked for help")
                return
