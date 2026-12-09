"""Sensors for the next timetable event and optional direct journey."""

from datetime import timedelta, timezone
from math import ceil

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DESTINATION_ID, DESTINATION_NAME, DOMAIN, LINE, MODE, STOP_ID, STOP_NAME, TERMINUS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    registry = er.async_get(hass)
    for kind in ("next", "minutes", "status", "departures", "duration", "arrival"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{kind}")
        if entity_id:
            registry.async_remove(entity_id)

    kinds = []
    if entry.data.get(DESTINATION_ID):
        kinds += ["duration", "arrival", "arrival_delayed"]
    entities = [SktSensor(coordinator, entry, kind) for kind in kinds]
    entities += [SktDepartureSensor(coordinator, entry, index) for index in range(3)]
    async_add_entities(entities)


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
        if kind in ("next", "arrival", "arrival_delayed"):
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif kind in ("minutes", "duration", "departures"):
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES
            self._attr_icon = "mdi:timer-outline"

    @property
    def native_value(self):
        data = self.coordinator.data
        if data is None:
            return None
        if self._kind == "next":
            return data["predicted"]
        if self._kind == "departures":
            seconds = (data["predicted"].astimezone(timezone.utc) - dt_util.utcnow()).total_seconds()
            return max(0, ceil(seconds / 60))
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
            return data["scheduled_duration"]
        if self._kind == "arrival_delayed":
            return data["predicted"].astimezone(timezone.utc) + timedelta(minutes=duration)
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
            attributes["arrival_stop_id"] = self._entry.data[DESTINATION_ID]
            attributes["arrival_stop_name"] = self._entry.data[DESTINATION_NAME]
            attributes["scheduled_duration"] = data.get("scheduled_duration")
            attributes["road_duration"] = data.get("road_duration")
            attributes["live_traffic_duration"] = data.get("live_traffic_duration")
            attributes["traffic_adjustment_minutes"] = data.get("traffic_adjustment_minutes")
            attributes["journey_prediction_source"] = data.get("journey_prediction_source", "timetable")
        if data:
            attributes.update({
                "scheduled_time": data["scheduled"].isoformat(),
                "delay": data["delay"] or None,
                "delay_minutes": data["delay_minutes"],
                "has_reported_delay": data["delay_minutes"] is not None,
                "journey_id": data["journey_id"],
            })
            if self._kind == "departures":
                attributes.update({
                    "departure_stop": self._entry.data[STOP_NAME],
                    "direction": self._entry.data[TERMINUS],
                    "status": "Late" if data["delay_minutes"] is not None and data["delay_minutes"] > 0
                    else "On time" if data["delay_minutes"] is not None else None,
                })
                attributes["next_three"] = [
                    {
                        "minutes_until": max(0, ceil((departure["predicted"].astimezone(timezone.utc) - dt_util.utcnow()).total_seconds() / 60)),
                        "scheduled_time": departure["scheduled"].isoformat(),
                        "predicted_time": departure["predicted"].isoformat(),
                        "status": "Late" if departure["delay_minutes"] is not None and departure["delay_minutes"] > 0
                        else "On time" if departure["delay_minutes"] is not None else "Unknown",
                        "delay_minutes": departure["delay_minutes"],
                        "journey_id": departure["journey_id"],
                    }
                    for departure in data["next_three"]
                ]
        return attributes


class SktDepartureSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry: ConfigEntry, index: int) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._index = index
        self._attr_unique_id = f"{entry.entry_id}_departure_{index + 1}"
        self._attr_translation_key = f"departure_{index + 1}"
        self._attr_device_class = SensorDeviceClass.TIMESTAMP
        self._attr_icon = "mdi:bus-clock"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="SZKT",
        )

    def _departure(self):
        data = self.coordinator.data
        if not data:
            return None
        live_departures = data.get("live_departures", [])
        if self._index >= len(live_departures):
            return None
        return live_departures[self._index]

    @property
    def native_value(self):
        departure = self._departure()
        if departure is None:
            return None
        return departure["predicted"].astimezone(timezone.utc)

    @property
    def extra_state_attributes(self):
        departure = self._departure()
        attributes = {}
        if departure is None:
            return attributes

        row = departure["row"]
        delay = departure["delay_minutes"]
        status = "Late" if delay is not None and delay > 0 else "On time" if delay is not None else "Unknown"
        vehicle = departure["vehicles"][0] if departure["vehicles"] else None
        seconds = (departure["predicted"].astimezone(timezone.utc) - dt_util.utcnow()).total_seconds()
        attributes.update({
            "slot": ("1st", "2nd", "3rd")[self._index],
            "departure_stop": self._entry.data[STOP_NAME],
            "departure_stop_id": self._entry.data[STOP_ID],
            "line": row.line,
            "bus_number": row.line,
            "direction": row.terminus,
            "minutes_until": max(0, ceil(seconds / 60)),
            "scheduled_departure": departure["scheduled"].isoformat(),
            "scheduled_time": departure["scheduled"].isoformat(),
            "predicted_departure": departure["predicted"].isoformat(),
            "departure_time": departure["predicted"].isoformat(),
            "status": status,
            "delay_minutes": delay,
            "journey_id": row.journey_id,
            "prediction_source": departure["prediction_source"],
            "traffic_adjustment_minutes": data.get("traffic_adjustment_minutes") if (data := self.coordinator.data) else None,
            "arrival_stop": self._entry.data.get(DESTINATION_NAME) or None,
            "arrival_stop_id": self._entry.data.get(DESTINATION_ID) or None,
            "estimated_arrival": (
                departure["predicted"].astimezone(timezone.utc)
                + timedelta(minutes=(data["duration"] or 0))
            ).isoformat()
            if (data := self.coordinator.data) and data.get("duration") is not None
            else None,
            "vehicle_registration": vehicle.registration_number if vehicle else None,
            "vehicle_bus_id": vehicle.bus_id if vehicle else None,
            "vehicle_stop_area": vehicle.stop_area_name if vehicle else None,
            "vehicle_latitude": vehicle.latitude if vehicle else None,
            "vehicle_longitude": vehicle.longitude if vehicle else None,
        })
        return attributes
