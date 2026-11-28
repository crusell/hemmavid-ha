"""Config flow (pairing code) and options flow (what leaves the house, which commands)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .api import PairingError, async_pair
from .const import (
    COMMAND_LABELS,
    COMMAND_MENU,
    CONF_API_URL,
    CONF_CODE,
    CONF_FAMILY_ID,
    CONF_TOKEN,
    CONF_WS_URL,
    DEFAULT_API_URL,
    DEFAULT_OPTIONS,
    DOMAIN,
    MIRROR_DOMAINS,
    OPT_ALLOW_DISARM,
    OPT_COMMANDS,
    OPT_ENTITIES,
    OPT_SCRIPTS,
)


def _field(domain: str) -> str:
    return f"entities_{domain}"


class HemmavidConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pair with a Hemmavid family using the code from the app (Settings › Home Assistant)."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_url = user_input.get(CONF_API_URL) or DEFAULT_API_URL
            try:
                paired = await async_pair(
                    async_get_clientsession(self.hass), api_url, user_input[CONF_CODE].strip(), HA_VERSION
                )
            except PairingError as err:
                errors["base"] = err.code
            else:
                data = {
                    CONF_API_URL: api_url,
                    CONF_FAMILY_ID: paired["family_id"],
                    CONF_TOKEN: paired["bridge_token"],
                    CONF_WS_URL: paired["ws_url"],
                }
                await self.async_set_unique_id(paired["family_id"])
                # Pairing again (e.g. after revoking) replaces the token of the existing entry.
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title="Hemmavid", data=data, options=dict(DEFAULT_OPTIONS))
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CODE): TextSelector(),
                    vol.Optional(CONF_API_URL, default=DEFAULT_API_URL): TextSelector(),
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> HemmavidOptionsFlow:
        return HemmavidOptionsFlow()


class HemmavidOptionsFlow(OptionsFlow):
    """Step 1: entities per domain (person.* only with the member's consent). Step 2: the command menu."""

    def __init__(self) -> None:
        self._entities: list[str] = []

    async def _person_options(self) -> tuple[list[SelectOptionDict], set[str], dict[str, str]]:
        """Person entities with their consent: (options, selectable ids, names of who hasn't allowed it)."""
        ids = sorted(self.hass.states.async_entity_ids("person"))
        consent = await self.config_entry.runtime_data.async_consent(ids) if ids else {}
        sv = (self.hass.config.language or "").startswith("sv")
        options: list[SelectOptionDict] = []
        selectable: set[str] = set()
        blocked: dict[str, str] = {}
        for entity_id in ids:
            state = self.hass.states.get(entity_id)
            label = state.name if state else entity_id
            result = (consent or {}).get(entity_id) or {}
            if consent is None:
                label += " (Hemmavid är inte ansluten)" if sv else " (Hemmavid is not connected)"
                blocked[entity_id] = label
            elif result.get("status") not in ("allowed", "unmapped"):
                name = str(result.get("name") or label)
                label += (
                    f" – {name} har inte tillåtit platsdelning i Hemmavid"
                    if sv
                    else f" – {name} hasn't allowed location sharing in Hemmavid"
                )
                blocked[entity_id] = name
            else:
                selectable.add(entity_id)
            options.append(SelectOptionDict(value=entity_id, label=label))
        return options, selectable, blocked

    def _tracker_owners(self) -> dict[str, str]:
        """device_tracker entity → the person.* it belongs to (HA's person.device_trackers attribute)."""
        owners: dict[str, str] = {}
        for entity_id in self.hass.states.async_entity_ids("person"):
            state = self.hass.states.get(entity_id)
            for tracker in (state.attributes.get("device_trackers") or []) if state else []:
                if isinstance(tracker, str):
                    owners[tracker] = entity_id
        return owners

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = {**DEFAULT_OPTIONS, **self.config_entry.options}
        person_options, selectable, blocked = await self._person_options()
        errors: dict[str, str] = {}
        placeholders = {"names": ""}
        if user_input is not None:
            chosen: list[str] = []
            for domain in MIRROR_DOMAINS:
                chosen.extend(user_input.get(_field(domain), []))
            not_ok = [e for e in user_input.get(_field("person"), []) if e not in selectable]
            # A person's own trackers carry the same location: same consent as the person.
            owners = self._tracker_owners()
            trackers_not_ok = [
                e
                for e in user_input.get(_field("device_tracker"), [])
                if e in owners and owners[e] not in selectable
            ]
            if not_ok:
                errors[_field("person")] = "not_consented"
                placeholders["names"] = ", ".join(blocked.get(e, e) for e in not_ok)
            if trackers_not_ok:
                errors[_field("device_tracker")] = "not_consented"
                names = [blocked.get(owners[e], owners[e]) for e in trackers_not_ok]
                placeholders["names"] = ", ".join(dict.fromkeys([*filter(None, placeholders["names"].split(", ")), *names]))
            if not (not_ok or trackers_not_ok):
                self._entities = sorted(set(chosen))
                return await self.async_step_commands()
        selected = current[OPT_ENTITIES]
        schema: dict[Any, Any] = {}
        for domain in MIRROR_DOMAINS:
            default = [e for e in selected if e.startswith(f"{domain}.")]
            if domain == "person":
                selector: Any = SelectSelector(
                    SelectSelectorConfig(
                        options=person_options, multiple=True, mode=SelectSelectorMode.LIST
                    )
                )
            else:
                selector = EntitySelector(EntitySelectorConfig(domain=domain, multiple=True))
            schema[vol.Optional(_field(domain), default=default)] = selector
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_commands(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = {**DEFAULT_OPTIONS, **self.config_entry.options}
        sv = int((self.hass.config.language or "").startswith("sv"))
        if user_input is not None:
            return self.async_create_entry(
                data={
                    OPT_ENTITIES: self._entities,
                    OPT_COMMANDS: [c for c in user_input.get(OPT_COMMANDS, []) if c in COMMAND_MENU],
                    OPT_SCRIPTS: user_input.get(OPT_SCRIPTS, []),
                    OPT_ALLOW_DISARM: bool(user_input.get(OPT_ALLOW_DISARM, False)),
                }
            )
        return self.async_show_form(
            step_id="commands",
            data_schema=vol.Schema(
                {
                    vol.Optional(OPT_COMMANDS, default=current[OPT_COMMANDS]): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=service, label=COMMAND_LABELS[service][sv])
                                for service in COMMAND_MENU
                            ],
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                    vol.Optional(OPT_SCRIPTS, default=current[OPT_SCRIPTS]): EntitySelector(
                        EntitySelectorConfig(domain="script", multiple=True)
                    ),
                    vol.Optional(OPT_ALLOW_DISARM, default=current[OPT_ALLOW_DISARM]): BooleanSelector(),
                }
            ),
        )
