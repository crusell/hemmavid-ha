"""Fixtures: custom integrations enabled, a fake Hemmavid WebSocket."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hemmavid.const import (
    CONF_API_URL,
    CONF_FAMILY_ID,
    CONF_TOKEN,
    CONF_WS_URL,
    DEFAULT_OPTIONS,
    DOMAIN,
)

FAMILY_ID = "01TESTFAMILY"
WS_URL = f"wss://api.example.test/bridge/{FAMILY_ID}"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""
    yield


class FakeMsg:
    def __init__(self, data: str | None, kind: aiohttp.WSMsgType = aiohttp.WSMsgType.TEXT) -> None:
        self.type = kind
        self.data = data


class FakeWS:
    """The server side of one connection, as the bridge sees it."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.closed = False
        self.close_code: int | None = None
        self._inbox: asyncio.Queue[FakeMsg] = asyncio.Queue()
        self._sent_event = asyncio.Event()

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))
        self._sent_event.set()

    def push(self, msg: dict[str, Any]) -> None:
        """Hemmavid sends a message."""
        self._inbox.put_nowait(FakeMsg(json.dumps(msg)))

    def server_close(self, code: int) -> None:
        self.close_code = code
        self.closed = True
        self._inbox.put_nowait(FakeMsg(None, aiohttp.WSMsgType.CLOSED))

    async def close(self) -> None:
        if not self.closed:
            self.server_close(1000)

    def __aiter__(self):
        return self

    async def __anext__(self) -> FakeMsg:
        msg = await self._inbox.get()
        if msg.type == aiohttp.WSMsgType.CLOSED:
            raise StopAsyncIteration
        return msg

    async def wait_for(self, kind: str, timeout: float = 2) -> dict[str, Any]:
        """The first sent message of this type (waits for it)."""
        async with asyncio.timeout(timeout):
            while True:
                for m in self.sent:
                    if m.get("type") == kind:
                        return m
                self._sent_event.clear()
                await self._sent_event.wait()

    def of_type(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.sent if m.get("type") == kind]


class FakeSession:
    """ws_connect returns queued FakeWS objects, or raises queued errors."""

    def __init__(self) -> None:
        self.results: list[FakeWS | Exception] = []
        self.calls: list[dict[str, Any]] = []
        self.connected = asyncio.Event()

    async def ws_connect(self, url: str, **kwargs: Any) -> FakeWS:
        self.calls.append({"url": url, **kwargs})
        if not self.results:
            await asyncio.Event().wait()  # hang until cancelled
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        self.connected.set()
        return r


@pytest.fixture
def fake_session():
    session = FakeSession()
    with patch("custom_components.hemmavid.async_get_clientsession", return_value=session):
        yield session


def make_entry(options: dict[str, Any] | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=FAMILY_ID,
        data={
            CONF_API_URL: "https://api.example.test",
            CONF_FAMILY_ID: FAMILY_ID,
            CONF_TOKEN: "hvb_old",
            CONF_WS_URL: WS_URL,
        },
        options={**DEFAULT_OPTIONS, **(options or {})},
    )
