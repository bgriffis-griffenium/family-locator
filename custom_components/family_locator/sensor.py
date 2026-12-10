"""Battery level for each family member's phone."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_MEMBER_ADDED, SIGNAL_MEMBER_UPDATED
from .hub import FamilyLocator, member_device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    fl: FamilyLocator = entry.runtime_data
    async_add_entities(MemberBattery(fl, mid) for mid in fl.members)

    @callback
    def _added(mid: str) -> None:
        async_add_entities([MemberBattery(fl, mid)])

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
