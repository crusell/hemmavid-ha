"""binary_sensor.hemmavid_any_window_open."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HemmavidConfigEntry
from .entity import HemmavidHelperEntity
from .helpers import house_summary


async def async_setup_entry(
    hass: HomeAssistant, entry: HemmavidConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([AnyWindowOpen(entry, "any_window_open")])


class AnyWindowOpen(HemmavidHelperEntity, BinarySensorEntity):
    """On while any window sensor is open."""

    _attr_device_class = BinarySensorDeviceClass.WINDOW

    @callback
    def _refresh(self) -> None:
        summary = house_summary(self.hass)
        self._attr_is_on = bool(summary["open_windows"])
        self._attr_extra_state_attributes = {"open": summary["open_windows"]}
