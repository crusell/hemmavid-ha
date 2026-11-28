"""sensor.hemmavid_house_summary: compact JSON state (open openings, alarm, average temperature)."""

from __future__ import annotations

import json

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HemmavidConfigEntry
from .entity import HemmavidHelperEntity
from .helpers import house_summary


async def async_setup_entry(
    hass: HomeAssistant, entry: HemmavidConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([HouseSummary(entry, "house_summary")])


class HouseSummary(HemmavidHelperEntity, SensorEntity):
    """The state carries the summary (attributes never leave the house), the attributes the names."""

    @callback
    def _refresh(self) -> None:
        summary = house_summary(self.hass)
        self._attr_native_value = json.dumps(
            {"open": len(summary["open_openings"]), "alarm": summary["alarm"], "avg_temp": summary["avg_temp"]},
            separators=(",", ":"),
        )[:255]
        self._attr_extra_state_attributes = {"open": summary["open_openings"]}
