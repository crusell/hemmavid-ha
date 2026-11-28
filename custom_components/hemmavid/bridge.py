"""The outbound WebSocket to Hemmavid: mirrors selected entities, takes commands."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
import logging
import random
from typing import Any
import uuid

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from . import commands
from .const import (
    BACKOFF_MAX_S,
    BACKOFF_MIN_S,
    CLOSE_REVOKED,
    CONF_TOKEN,
    CONF_WS_URL,
    DEFAULT_OPTIONS,
    HEARTBEAT_S,
    OPT_COMMANDS,
    OPT_ENTITIES,
    SNAPSHOT_CHUNK,
    VERSION,
)
from .filters import serialize_state

_LOGGER = logging.getLogger(__name__)

CONSENT_TIMEOUT_S = 10


def backoff_delay(attempt: int, rng: Callable[[], float] = random.random) -> float:
    """Exponential backoff with jitter: 1, 2, 4 … capped at BACKOFF_MAX_S (±20 %)."""
    base = min(BACKOFF_MAX_S, BACKOFF_MIN_S * 2 ** min(attempt, 16))
    return base * (0.8 + 0.4 * rng())


class HemmavidBridge:
    """Holds the connection for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: aiohttp.ClientSession,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self._session = session
        self._sleep = sleep
        self._task: asyncio.Task | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._consent: dict[str, asyncio.Future] = {}
        self.options: dict[str, Any] = {**DEFAULT_OPTIONS, **entry.options}
        self.connected = False
        self.revoked = False

    @property
    def selected(self) -> list[str]:
        """Entities that may leave the house."""
        return list(self.options.get(OPT_ENTITIES, []))

    def start(self) -> None:
        """Connect in the background (reconnecting until stopped or revoked)."""
        self._task = self.entry.async_create_background_task(
            self.hass, self._run(), "hemmavid bridge"
        )

    async def stop(self) -> None:
        """Disconnect."""
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._ws and not self._ws.closed:
            await self._ws.close()
        self.connected = False

    async def _run(self) -> None:
        attempt = 0
        while True:
            try:
                ws = await self._session.ws_connect(
                    self.entry.data[CONF_WS_URL],
                    headers={"Authorization": f"Bearer {self.entry.data[CONF_TOKEN]}"},
                    heartbeat=None,
                )
            except (aiohttp.ClientError, TimeoutError, OSError) as err:
                if isinstance(err, aiohttp.WSServerHandshakeError) and err.status == 401:
                    _LOGGER.warning("Hemmavid rejected the bridge token; pair again")
                    self.revoked = True
                    return
                _LOGGER.debug("Hemmavid connect failed: %s", err)
            else:
                attempt = 0
                await self._session_loop(ws)
                if ws.close_code == CLOSE_REVOKED:
                    _LOGGER.warning("Hemmavid revoked this bridge; pair again to reconnect")
                    self.revoked = True
                    return
            await self._sleep(backoff_delay(attempt))
            attempt += 1

    async def _session_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self._ws = ws
        self.connected = True
        unsub = None
        heartbeat = None
        try:
            await self._send(
                {
                    "type": "hello",
                    "integration_version": VERSION,
                    "ha_version": HA_VERSION,
                    "commands": list(self.options.get(OPT_COMMANDS, [])),
                }
            )
            states = [serialize_state(s) for e in self.selected if (s := self.hass.states.get(e)) is not None]
            for i in range(0, max(len(states), 1), SNAPSHOT_CHUNK):
                await self._send(
                    {"type": "snapshot", "id": uuid.uuid4().hex, "states": states[i : i + SNAPSHOT_CHUNK]}
                )
            if self.selected:
                unsub = async_track_state_change_event(
                    self.hass, self.selected, self._on_state_change
                )
            heartbeat = asyncio.create_task(self._heartbeat())
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    await self._handle(msg.data)
                elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    break
        finally:
            self.connected = False
            self._ws = None
            if unsub:
                unsub()
            if heartbeat:
                heartbeat.cancel()
            for fut in self._consent.values():
                if not fut.done():
                    fut.cancel()
            self._consent.clear()

    async def _heartbeat(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            await self._send({"type": "ping"})

    async def _send(self, msg: dict[str, Any]) -> None:
        ws = self._ws
        if ws is None or ws.closed:
            return
        try:
            await ws.send_str(json.dumps(msg, separators=(",", ":")))
        except (aiohttp.ClientError, ConnectionError) as err:
            _LOGGER.debug("Hemmavid send failed: %s", err)

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is None or state.entity_id not in self.selected:
            return
        self.hass.async_create_task(self._send({"type": "state", **serialize_state(state)}))

    async def _handle(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        kind = msg.get("type")
        if kind == "command":
            self.hass.async_create_task(self._command(msg))
        elif kind == "rotate":
            await self._rotate(msg)
        elif kind == "consent_result":
            fut = self._consent.pop(str(msg.get("id")), None)
            if fut and not fut.done():
                results = msg.get("results")
                # Anything but a mapping is "no answer": nothing becomes selectable on a malformed reply.
                fut.set_result(results if isinstance(results, dict) else None)
        elif kind == "error":
            _LOGGER.debug("Hemmavid error: %s", msg.get("error"))

    async def _command(self, msg: dict[str, Any]) -> None:
        try:
            await commands.execute(self.hass, self.options, msg)
        except commands.CommandRejected as err:
            await self._send({"type": "ack", "id": msg.get("id"), "ok": False, "error": err.code})
            return
        await self._send({"type": "ack", "id": msg.get("id"), "ok": True})

    async def _rotate(self, msg: dict[str, Any]) -> None:
        token = msg.get("token")
        if not isinstance(token, str) or not token.startswith("hvb_"):
            await self._send({"type": "ack", "id": msg.get("id"), "ok": False, "error": "bad_token"})
            return
        self.hass.config_entries.async_update_entry(
            self.entry, data={**self.entry.data, CONF_TOKEN: token}
        )
        await self._send({"type": "ack", "id": msg.get("id"), "ok": True})

    async def async_consent(self, entity_ids: list[str]) -> dict[str, dict[str, Any]] | None:
        """Ask Hemmavid which person.* entities may be selected. None when not connected."""
        if not self.connected or not entity_ids:
            return None if not self.connected else {}
        req_id = uuid.uuid4().hex
        fut: asyncio.Future = self.hass.loop.create_future()
        self._consent[req_id] = fut
        await self._send({"type": "consent", "id": req_id, "entity_ids": entity_ids})
        try:
            async with asyncio.timeout(CONSENT_TIMEOUT_S):
                return await fut
        except (TimeoutError, asyncio.CancelledError):
            return None
        finally:
            self._consent.pop(req_id, None)
