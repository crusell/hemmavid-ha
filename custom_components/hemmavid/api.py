"""Pairing with Hemmavid over HTTPS."""

from __future__ import annotations

from typing import Any

import aiohttp

from .const import VERSION


class PairingError(Exception):
    """Pairing failed; `code` is a config flow error key."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def async_pair(
    session: aiohttp.ClientSession, api_url: str, code: str, ha_version: str
) -> dict[str, Any]:
    """Exchange a pairing code for the bridge token (family_id, bridge_token, ws_url)."""
    try:
        async with session.post(
            f"{api_url.rstrip('/')}/ha/pair",
            json={"code": code, "integration_version": VERSION, "ha_version": ha_version},
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            if resp.status == 404:
                raise PairingError("invalid_code")
            if resp.status == 410:
                raise PairingError("code_expired")
            if resp.status == 429:
                raise PairingError("rate_limited")
            if resp.status != 200:
                raise PairingError("cannot_connect")
            body = await resp.json()
    except (aiohttp.ClientError, TimeoutError) as err:
        raise PairingError("cannot_connect") from err
    if not all(isinstance(body.get(k), str) for k in ("family_id", "bridge_token", "ws_url")):
        raise PairingError("cannot_connect")
    return body
