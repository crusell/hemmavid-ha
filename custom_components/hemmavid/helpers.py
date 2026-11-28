"""Derived helpers: a house summary computed locally, so Hemmavid needs one entity instead of 40 window sensors."""

from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

OPENING_CLASSES = ("window", "door", "opening", "garage_door")


def house_summary(hass: HomeAssistant) -> dict[str, Any]:
    """Open windows/doors, the alarm state and the average indoor temperature (climate entities)."""
    registry = er.async_get(hass)
    open_windows: list[str] = []
    open_openings: list[str] = []
    for state in hass.states.async_all("binary_sensor"):
        entry = registry.async_get(state.entity_id)
        if entry is not None and entry.platform == DOMAIN:
            continue  # our own "any window open"
        device_class = state.attributes.get("device_class")
        if device_class in OPENING_CLASSES and state.state == STATE_ON:
            open_openings.append(state.name)
            if device_class == "window":
                open_windows.append(state.name)
    alarms = hass.states.async_all("alarm_control_panel")
    temps = [
        t
        for s in hass.states.async_all("climate")
        if isinstance(t := s.attributes.get("current_temperature"), (int, float))
    ]
    return {
        "open_windows": sorted(open_windows),
        "open_openings": sorted(open_openings),
        "alarm": alarms[0].state if alarms else None,
        "avg_temp": round(sum(temps) / len(temps), 1) if temps else None,
    }
