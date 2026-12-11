"""Battery level, speed and this week's driving totals for each family member."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfLength, UnitOfSpeed
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_MEMBER_ADDED, SIGNAL_MEMBER_UPDATED
from .hub import FamilyLocator, member_device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    fl: FamilyLocator = entry.runtime_data
    async_add_entities(e for mid in fl.members for e in _entities(fl, mid))

    @callback
    def _added(mid: str) -> None:
        async_add_entities(_entities(fl, mid))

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


def _entities(fl: FamilyLocator, mid: str) -> list[SensorEntity]:
    return [
        MemberBattery(fl, mid),
        MemberSpeed(fl, mid),
        WeekStat(fl, mid, "drives", "Drives this week", None, "mdi:steering"),
        WeekStat(fl, mid, "miles", "Miles driven this week", UnitOfLength.MILES, "mdi:map-marker-distance"),
        WeekStat(fl, mid, "speeding", "Speeding this week", None, "mdi:speedometer-medium"),
    ]


class _MemberSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, fl: FamilyLocator, mid: str, key: str) -> None:
        self._fl = fl
        self._mid = mid
        self._attr_unique_id = f"{DOMAIN}_{mid}_{key}"
        self.entity_id = f"sensor.{DOMAIN}_{mid}_{key}"
        self._attr_device_info = member_device_info(fl.members[mid])

    @property
    def available(self) -> bool:
        return self._mid in self._fl.members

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


class MemberSpeed(_MemberSensor):
    """Current speed (0 when the last report is more than 3 minutes old). Replaces Life360's `speed`."""

    _attr_name = "Speed"
    _attr_device_class = SensorDeviceClass.SPEED
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfSpeed.MILES_PER_HOUR
    _attr_suggested_display_precision = 0

    def __init__(self, fl: FamilyLocator, mid: str) -> None:
        super().__init__(fl, mid, "speed")

    @property
    def native_value(self) -> float | None:
        return self._fl.speed_mph(self._mid) if self._mid in self._fl.members else None


class WeekStat(_MemberSensor):
    """A total from this week's driving report (weeks start Monday). Refreshed within 10 minutes."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, fl: FamilyLocator, mid: str, key: str, name: str, unit: str | None, icon: str) -> None:
        super().__init__(fl, mid, f"{key}_this_week")
        self._key = key
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = icon

    @property
    def native_value(self) -> float | None:
        s = self._fl.week_stats.get(self._mid)
        return None if s is None else s.get(self._key)

    @property
    def last_reset(self):
        from homeassistant.util import dt as dt_util  # noqa: PLC0415

        s = self._fl.week_stats.get(self._mid)
        return dt_util.utc_from_timestamp(s["week_start"]) if s else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        s = self._fl.week_stats.get(self._mid) or {}
        if self._key != "drives":
            return {}
        return {k: s.get(k) for k in ("miles", "minutes", "top_mph", "speeding", "hard_brake", "rapid_accel")}
