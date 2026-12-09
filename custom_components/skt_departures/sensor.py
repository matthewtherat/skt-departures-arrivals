"""Sensors for the next timetable event and optional direct journey."""

from datetime import timedelta, timezone
from math import ceil

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DESTINATION_ID, DESTINATION_NAME, DOMAIN, LINE, MODE, STOP_ID, STOP_NAME, TERMINUS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    kinds = ["next", "minutes", "status"]
    if entry.data.get(DESTINATION_ID):
        kinds += ["duration", "arrival"]
    async_add_entities(SktSensor(coordinator, entry, kind) for kind in kinds)


class SktSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry: ConfigEntry, kind: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_translation_key = kind
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="SZKT",
        )
        if kind in ("next", "arrival"):
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif kind in ("minutes", "duration"):
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES
            self._attr_icon = "mdi:timer-outline"

    @property
    def native_value(self):
        data = self.coordinator.data
        if data is None:
            return None
        if self._kind == "next":
            return data["predicted"]
        if self._kind == "minutes":
            seconds = (data["predicted"].astimezone(timezone.utc) - dt_util.utcnow()).total_seconds()
            return max(0, ceil(seconds / 60))
        if self._kind == "status":
            delay = data["delay_minutes"]
            if delay is None:
                return None
            return "Late" if delay > 0 else "On time"
        duration = data["duration"]
        if duration is None:
            return None
        if self._kind == "duration":
            return duration
        return data["predicted"].astimezone(timezone.utc) + timedelta(minutes=duration)

    @property
    def icon(self):
        if self._kind == "status":
            if self.native_value == "Late":
                return "mdi:clock-alert-outline"
            if self.native_value == "On time":
                return "mdi:clock-check-outline"
            return "mdi:clock-outline"
        return self._attr_icon

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        attributes = {
            "stop_id": self._entry.data[STOP_ID],
            "stop_name": self._entry.data[STOP_NAME],
            "mode": self._entry.data[MODE],
            "line": self._entry.data[LINE],
            "terminus": self._entry.data[TERMINUS],
        }
        if self._entry.data.get(DESTINATION_ID):
            attributes["destination_id"] = self._entry.data[DESTINATION_ID]
            attributes["destination_name"] = self._entry.data[DESTINATION_NAME]
        if data:
            attributes.update({
                "scheduled_time": data["scheduled"].isoformat(),
                "delay": data["delay"] or None,
                "delay_minutes": data["delay_minutes"],
                "has_reported_delay": data["delay_minutes"] is not None,
                "journey_id": data["journey_id"],
            })
        return attributes
