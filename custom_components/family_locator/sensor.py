"""Per family member: phone battery, and a plain-words status for phone widgets."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    SIGNAL_MEMBER_ADDED,
    SIGNAL_MEMBER_UPDATED,
    STATUS_LIVE,
    STATUS_LOCATION_OFF,
    STATUS_NO_SIGNAL,
    STATUS_PHONE_DEAD,
    STATUS_WAITING,
)
from .hub import FamilyLocator, member_device_info
from .i18n import tr


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    fl: FamilyLocator = entry.runtime_data
    async_add_entities([e for mid in fl.members for e in (MemberBattery(fl, mid), MemberStatus(fl, mid))])

    @callback
    def _added(mid: str) -> None:
        async_add_entities([MemberBattery(fl, mid), MemberStatus(fl, mid)])

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_MEMBER_ADDED, _added))


class MemberBattery(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Phone battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, fl: FamilyLocator, mid: str) -> None:
        self._fl = fl
        self._mid = mid
        self._attr_unique_id = f"{DOMAIN}_{mid}_battery"
        self.entity_id = f"sensor.{DOMAIN}_{mid}_battery_level"
        self._attr_device_info = member_device_info(fl.members[mid])

    @property
    def available(self) -> bool:
        return self._mid in self._fl.members

    @property
    def native_value(self) -> int | None:
        # Newest reading from OwnTracks or the phone's Home Assistant app (which reports as it changes).
        return self._fl.battery(self._mid)[0] if self._mid in self._fl.members else None

    @property
    def icon(self) -> str | None:
        return None  # battery device class picks the right icon

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._mid not in self._fl.members:
            return {}
        return {"charging": self._fl.battery(self._mid)[1]}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_MEMBER_UPDATED.format(self._mid), self._update)
        )

    @callback
    def _update(self) -> None:
        if self._mid not in self._fl.members:
            self.hass.async_create_task(self.async_remove(force_remove=True))
            return
        self.async_write_ha_state()


OFF_LABELS = {
    STATUS_NO_SIGNAL: "No signal",
    STATUS_PHONE_DEAD: "Phone off",
    STATUS_LOCATION_OFF: "Location off",
    STATUS_WAITING: "Not connected yet",
}
MOVING = ("Driving", "Walking")
ICONS = {"Home": "mdi:home", "Driving": "mdi:car", "Walking": "mdi:walk", "Away": "mdi:map-marker-outline"}


class MemberStatus(SensorEntity, RestoreEntity):
    """"At School since 3:15 PM", "Driving", "Home since 17:40", "No signal": made for phone home-screen widgets."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Status"

    def __init__(self, fl: FamilyLocator, mid: str) -> None:
        self._fl = fl
        self._mid = mid
        self._attr_unique_id = f"{DOMAIN}_{mid}_status"
        self.entity_id = f"sensor.{DOMAIN}_{mid}_status"
        self._attr_device_info = member_device_info(fl.members[mid])
        self._label: str | None = None
        self._since: float | None = None

    @property
    def available(self) -> bool:
        return self._mid in self._fl.members

    def _place(self, p: dict[str, Any]) -> str | None:
        try:
            from homeassistant.components.zone import async_active_zone  # noqa: PLC0415

            z = async_active_zone(self.hass, p["lat"], p["lon"], p.get("acc") or 0)
        except Exception:  # noqa: BLE001 - zones not loaded yet
            return None
        if z is None:
            return None
        return "Home" if z.entity_id == "zone.home" else f"At {z.attributes.get('friendly_name') or z.name}"

    def _compute(self) -> str:
        info = self._fl.status(self._mid)
        st = info["status"]
        if st in OFF_LABELS:
            return OFF_LABELS[st]
        p = self._fl.last.get(self._mid)
        if not p:
            return OFF_LABELS[STATUS_WAITING]
        place = self._place(p)
        if place:
            return place
        mph, fresh = info.get("mph") or 0, (info.get("age") or 0) < 300
        if fresh and mph >= 10:
            return "Driving"
        if fresh and mph >= 2:
            return "Walking"
        if st == STATUS_LIVE and self._label in MOVING:
            return self._label  # stopped at a light: still on the way
        return "Away"

    def _refresh(self) -> None:
        label = self._compute()
        if label != self._label:
            self._label, self._since = label, time.time()

    @property
    def native_value(self) -> str | None:
        if self._label is None:
            return None
        label = self._label
        if label.startswith("At "):
            label = tr("At {place}", place=label[3:])
        else:
            label = tr(label)
        if self._label in MOVING or self._label in OFF_LABELS.values() or not self._since:
            return label
        since = dt_util.as_local(dt_util.utc_from_timestamp(self._since))
        day = "" if since.date() == dt_util.now().date() else tr(since.strftime("%a")) + " "
        return tr("{status} since {time}", status=label, time=day + self._fl.clock(self._since))

    @property
    def icon(self) -> str:
        if self._label in OFF_LABELS.values():
            return "mdi:signal-off"
        return ICONS.get(self._label or "", "mdi:map-marker")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "label": self._label,
            "since": datetime.fromtimestamp(self._since, dt_util.UTC).isoformat() if self._since else None,
        }

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        if last and last.attributes.get("label") and last.attributes.get("since"):
            since = dt_util.parse_datetime(last.attributes["since"])
            if since:
                self._label, self._since = last.attributes["label"], since.timestamp()
        if self._mid in self._fl.members:
            self._refresh()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_MEMBER_UPDATED.format(self._mid), self._update)
        )

    @callback
    def _update(self) -> None:
        if self._mid not in self._fl.members:
            self.hass.async_create_task(self.async_remove(force_remove=True))
            return
        self._refresh()
        self.async_write_ha_state()
