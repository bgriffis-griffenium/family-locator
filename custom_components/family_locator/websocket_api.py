"""Websocket commands used by the Family Locator map card."""

from __future__ import annotations

import time
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN, INVITE_HOURS, WATCH_DEFAULT_MINUTES


def _fl(hass: HomeAssistant):
    return hass.data.get(DOMAIN)


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    for cmd in (ws_members, ws_track, ws_driving, ws_add, ws_update, ws_remove, ws_invite, ws_revoke, ws_watch):
        websocket_api.async_register_command(hass, cmd)


def _not_ready(connection, msg) -> None:
    connection.send_error(msg["id"], "not_ready", "Family Locator is not set up")


@websocket_api.websocket_command({vol.Required("type"): "family_locator/members"})
@callback
def ws_members(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None:
        return _not_ready(connection, msg)
    connection.send_result(msg["id"], {
        "members": [fl.member_info(mid) for mid in fl.members],
        "now": int(time.time()),
    })


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/track",
    vol.Required("member"): str,
    vol.Required("start"): vol.Coerce(int),
    vol.Optional("end"): vol.Coerce(int),
})
@websocket_api.async_response
async def ws_track(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    end = msg.get("end") or int(time.time()) + 60
    rows = await hass.async_add_executor_job(fl.db.track, msg["member"], msg["start"], end)
    connection.send_result(msg["id"], {
        "fields": ["tst", "lat", "lon", "acc", "vel", "alt", "cog", "batt", "bs", "conn", "trig", "received", "backfilled"],
        "points": rows,
    })


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/driving_report",
    vol.Required("member"): str,
    vol.Optional("weeks", default=4): vol.All(vol.Coerce(int), vol.Range(1, 12)),
})
@websocket_api.async_response
async def ws_driving(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Weekly driving report: totals, drives and events per week (see driving.py)."""
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    connection.send_result(msg["id"], await fl.async_driving_report(msg["member"], msg["weeks"]))


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/add",
    vol.Required("name"): vol.All(str, vol.Length(min=1, max=60)),
    vol.Optional("kid", default=False): bool,
    vol.Optional("person"): vol.Any(str, None),
    vol.Optional("hours", default=INVITE_HOURS): vol.All(vol.Coerce(int), vol.Range(1, 168)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_add(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None:
        return _not_ready(connection, msg)
    m = await fl.async_add_member(msg["name"], msg["kid"], msg.get("person"))
    inv = await fl.async_create_invite(m["id"], msg["hours"])
    connection.send_result(msg["id"], {"member": fl.member_info(m["id"]), "invite": inv})


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/update",
    vol.Required("member"): str,
    vol.Optional("name"): str,
    vol.Optional("kid"): bool,
    vol.Optional("person"): vol.Any(str, None),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_update(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    await fl.async_update_member(msg["member"], name=msg.get("name"), kid=msg.get("kid"), person=msg.get("person"))
    connection.send_result(msg["id"], fl.member_info(msg["member"]))


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/remove",
    vol.Required("member"): str,
    vol.Optional("delete_history", default=True): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_remove(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    await fl.async_remove_member(msg["member"], msg["delete_history"])
    connection.send_result(msg["id"], {"removed": msg["member"]})


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/invite",
    vol.Required("member"): str,
    vol.Optional("hours", default=INVITE_HOURS): vol.All(vol.Coerce(int), vol.Range(1, 168)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_invite(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    connection.send_result(msg["id"], await fl.async_create_invite(msg["member"], msg["hours"]))


@websocket_api.websocket_command({vol.Required("type"): "family_locator/revoke", vol.Required("member"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_revoke(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    await fl.async_revoke_invites(msg["member"])
    connection.send_result(msg["id"], {"revoked": msg["member"]})


@websocket_api.websocket_command({
    vol.Required("type"): "family_locator/watch",
    vol.Required("member"): str,
    vol.Optional("minutes", default=WATCH_DEFAULT_MINUTES): vol.All(vol.Coerce(int), vol.Range(1, 240)),
})
@callback
def ws_watch(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    fl = _fl(hass)
    if fl is None or msg["member"] not in fl.members:
        return connection.send_error(msg["id"], "not_found", "Unknown member")
    fl.watch(msg["member"], msg["minutes"])
    connection.send_result(msg["id"], fl.member_info(msg["member"]))
