"""Hemmavid: mirrors the entities you choose to the Hemmavid family app and takes a small set of commands."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .bridge import HemmavidBridge
from .const import DEFAULT_OPTIONS

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

type HemmavidConfigEntry = ConfigEntry[HemmavidBridge]


async def async_setup_entry(hass: HomeAssistant, entry: HemmavidConfigEntry) -> bool:
    """Connect to Hemmavid and set up the derived helpers."""
    bridge = HemmavidBridge(hass, entry, async_get_clientsession(hass))
    entry.runtime_data = bridge
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    bridge.start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: HemmavidConfigEntry) -> None:
    """New options (entities, commands) → reconnect with them. A rotated token alone needs nothing."""
    if {**DEFAULT_OPTIONS, **entry.options} != entry.runtime_data.options:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HemmavidConfigEntry) -> bool:
    """Disconnect."""
    await entry.runtime_data.stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
