"""Base for the derived helper entities: recomputed on any relevant state change."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN

WATCHED_DOMAINS = ("binary_sensor", "alarm_control_panel", "climate")


class HemmavidHelperEntity(Entity):
    """A local helper on the Hemmavid device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Hemmavid",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self._refresh()

        @callback
        def _changed(event: Event) -> None:
            if event.data["entity_id"].split(".", 1)[0] in WATCHED_DOMAINS:
                self._refresh()
                self.async_write_ha_state()

        self.async_on_remove(self.hass.bus.async_listen(EVENT_STATE_CHANGED, _changed))

    @callback
    def _refresh(self) -> None:
        raise NotImplementedError
