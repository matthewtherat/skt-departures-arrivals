"""Set up a timetable sensor through the Home Assistant UI."""

import json

from aiohttp import ClientError
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SktClient
from .const import (ALL_LINES, DESTINATION_ID, DESTINATION_NAME, DOMAIN, LINE, MODE, ROUTE_ESTIMATES, STOP_ID, STOP_NAME,
                    TERMINUS, STOP_IDS, GOOGLE_API_KEY, TOMTOM_API_KEY, TRAFFIC_BUFFER_MINUTES, TRAFFIC_PROVIDER,
                    TRAFFIC_PROVIDER_GOOGLE, TRAFFIC_PROVIDER_NONE, TRAFFIC_PROVIDER_TOMTOM)
from .parser import ParseError


def _select(options: list[dict[str, str]]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN, sort=True)
    )


class SktOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self.entry = entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    ROUTE_ESTIMATES,
                    default=self.entry.options.get(ROUTE_ESTIMATES, False),
                ): bool,
                vol.Required(
                    TRAFFIC_BUFFER_MINUTES,
                    default=self.entry.options.get(TRAFFIC_BUFFER_MINUTES, 0),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=60)),
                vol.Required(
                    TRAFFIC_PROVIDER,
                    default=self.entry.options.get(TRAFFIC_PROVIDER, TRAFFIC_PROVIDER_NONE),
                ): vol.In({
                    TRAFFIC_PROVIDER_NONE: "No live traffic",
                    TRAFFIC_PROVIDER_GOOGLE: "Google Maps live traffic",
                    TRAFFIC_PROVIDER_TOMTOM: "TomTom live traffic",
                }),
                vol.Optional(
                    TOMTOM_API_KEY,
                    default=self.entry.options.get(TOMTOM_API_KEY, ""),
                ): str,
                vol.Optional(
                    GOOGLE_API_KEY,
                    default=self.entry.options.get(GOOGLE_API_KEY, ""),
                ): str,
            }),
        )


class SktConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self._journey_id = ""

    @staticmethod
    def async_get_options_flow(config_entry):
        return SktOptionsFlow(config_entry)

    @property
    def _client(self) -> SktClient:
        return SktClient(async_get_clientsession(self.hass))

    async def async_step_user(self, user_input=None):
        errors = {}
        try:
            stops = await self._client.stops()
        except (ClientError, TimeoutError, ParseError):
            return self.async_abort(reason="cannot_connect")
        stop_by_id = {stop.id: stop for stop in stops}
        if user_input is not None:
            stop = stop_by_id.get(user_input[STOP_ID])
            if stop is None:
                errors["base"] = "invalid_selection"
            else:
                aliases = [
                    candidate.id
                    for candidate in stops
                    if stop.latitude is not None
                    and stop.longitude is not None
                    and candidate.latitude is not None
                    and candidate.longitude is not None
                    and candidate.name.strip().casefold() == stop.name.strip().casefold()
                    and round(candidate.latitude, 5) == round(stop.latitude, 5)
                    and round(candidate.longitude, 5) == round(stop.longitude, 5)
                ]
                self._data = {
                    STOP_ID: stop.id,
                    STOP_IDS: aliases or [stop.id],
                    STOP_NAME: stop.name,
                    MODE: user_input[MODE],
                }
                return await self.async_step_line()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(STOP_ID): _select([
                    {"value": stop.id, "label": f"{stop.name} ({stop.id})"} for stop in stops
                ]),
                vol.Required(MODE, default="departure"): _select([
                    {"value": "departure", "label": "Departures"},
                    {"value": "arrival", "label": "Arrivals"},
                ]),
            }),
            errors=errors,
        )

    async def async_step_line(self, user_input=None):
        try:
            rows = []
            for stop_id in self._data.get(STOP_IDS, [self._data[STOP_ID]]):
                rows.extend(await self._client.board(stop_id, self._data[MODE]))
            unique_rows = {}
            for row in rows:
                unique_rows[(row.time, row.line, row.delay, row.terminus, row.journey_id)] = row
            rows = list(unique_rows.values())
        except (ClientError, TimeoutError, ParseError):
            return self.async_abort(reason="cannot_connect")
        choices = {(row.line, row.terminus): row.journey_id for row in reversed(rows)}
        if not choices:
            return self.async_abort(reason="no_services")
        errors = {}
        if user_input is not None:
            try:
                selection = json.loads(user_input[LINE])
                if selection == [ALL_LINES, ALL_LINES]:
                    line, terminus = ALL_LINES, ALL_LINES
                    self._journey_id = ""
                else:
                    line, terminus = selection
                    self._journey_id = choices[(line, terminus)]
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_selection"
            else:
                self._data.update({LINE: line, TERMINUS: terminus})
                if self._data[MODE] == "departure" and line != ALL_LINES:
                    return await self.async_step_destination()
                return await self._finish()
        return self.async_show_form(
            step_id="line",
            data_schema=vol.Schema({
                vol.Required(LINE): _select([
                    {"value": json.dumps([ALL_LINES, ALL_LINES]), "label": "All lines"}
                ] + [
                    {"value": json.dumps(pair, ensure_ascii=False), "label": f"{pair[0]} — {pair[1]}"}
                    for pair in choices
                ])
            }),
            errors=errors,
        )

    async def async_step_destination(self, user_input=None):
        try:
            stops = await self._client.journey(self._journey_id)
        except (ClientError, TimeoutError, ParseError):
            return self.async_abort(reason="cannot_connect")
        origin_index = next((index for index, stop in enumerate(stops) if stop.id == self._data[STOP_ID]), None)
        if origin_index is None:
            return self.async_abort(reason="stop_not_in_journey")
        destinations = {stop.id: stop.name for stop in stops[origin_index + 1:] if stop.id != self._data[STOP_ID]}
        errors = {}
        if user_input is not None:
            destination_id = user_input[DESTINATION_ID]
            if destination_id != "none" and destination_id not in destinations:
                errors["base"] = "invalid_selection"
            else:
                self._data[DESTINATION_ID] = "" if destination_id == "none" else destination_id
                self._data[DESTINATION_NAME] = destinations.get(destination_id, "")
                return await self._finish()
        return self.async_show_form(
            step_id="destination",
            data_schema=vol.Schema({
                vol.Required(DESTINATION_ID, default="none"): _select(
                    [{"value": "none", "label": "No destination"}]
                    + [{"value": stop_id, "label": f"{name} ({stop_id})"} for stop_id, name in destinations.items()]
                )
            }),
            errors=errors,
        )

    async def _finish(self):
        identity = json.dumps([
            sorted(self._data.get(STOP_IDS, [self._data[STOP_ID]])), self._data[MODE], self._data[LINE],
            self._data[TERMINUS], self._data.get(DESTINATION_ID, ""),
        ], ensure_ascii=False)
        await self.async_set_unique_id(identity)
        self._abort_if_unique_id_configured()
        title = (
            f"SZKT Megállóóra: {self._data[STOP_NAME]} — All lines"
            if self._data[LINE] == ALL_LINES
            else f"SZKT Megállóóra: {self._data[STOP_NAME]} {self._data[LINE]} → {self._data[TERMINUS]}"
        )
        return self.async_create_entry(title=title, data=self._data)
