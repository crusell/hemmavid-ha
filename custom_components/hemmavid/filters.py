"""What leaves the house: a selected entity's state with only allowlisted attributes."""

from __future__ import annotations

from typing import Any

from homeassistant.core import State

from .const import ATTRIBUTE_ALLOWLIST, DEFAULT_ATTRS


def allowed_attributes(domain: str, attributes: dict[str, Any]) -> dict[str, Any]:
    """Keep only the attributes allowed for this domain (and JSON-safe values)."""
    keep = ATTRIBUTE_ALLOWLIST.get(domain, DEFAULT_ATTRS)
    out: dict[str, Any] = {}
    for key in keep:
        value = attributes.get(key)
        if isinstance(value, (str, int, float, bool)):
            out[key] = value
    return out


def serialize_state(state: State) -> dict[str, Any]:
    """The `state` payload sent to Hemmavid."""
    return {
        "entity_id": state.entity_id,
        "state": str(state.state)[:255],
        "attributes": allowed_attributes(state.domain, dict(state.attributes)),
        "last_changed": state.last_changed.isoformat(),
        "last_updated": state.last_updated.isoformat(),
    }
