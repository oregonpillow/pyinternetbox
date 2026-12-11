"""Watch the router's devices: the ones that join or leave the home network, new, renamed and removed ones, as it
happens.

The router tells of them on an event channel, as it does for its web interface's device list.

    from internetbox_client import InternetBoxClient, watch

    with InternetBoxClient(application_name="pyinternetbox-watch") as ibox:
        for event in watch.events(ibox):
            print(event)  # e.g. Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

import requests

from internetbox_client.utils.APIClient import LoginBlockedError, LoginRefusedError

if TYPE_CHECKING:
    from internetbox_client import InternetBoxClient

logger = logging.getLogger(__name__)

Kind = Literal["joined", "left", "new", "renamed", "removed", "lost", "back"]

# The events about the devices, e.g. a "changed" one with {"Active": "1"} when a device joins. Subscribing to the
# "Devices.Device" handler instead also gives each device's traffic every few seconds, as seen on an Internet Box 5 Pro.
_SUBSCRIPTIONS = [
    {"service": "Devices.Device", "event": event}
    for event in ("changed", "device_added", "device_deleted", "device_updated", "wifi_device_updated", "eth_device_updated")
]
_HANDLER = "Devices.Device."


@dataclass(frozen=True)
class Event:
    """Something that happened on the router.

    Attributes:
        kind (str): "joined" or "left": a device joined or left the home network. "new": a device the router hadn't seen
            before joined. "renamed": a device got another name, e.g. in the web interface. "removed": a device was
            removed from the router's device list, e.g. in the web interface, or by the router. "lost": the router
            stopped answering, e.g. while it restarts, and "back": it answers again. What happened in between comes
            after "back".
        time (datetime): when it was seen, in local time.
        device (str | None): the device's key, its MAC address, e.g. "AA:BB:CC:DD:EE:01".
        name (str | None): its name.
        where (str | None): where it's connected, or was last, e.g. "Wi-Fi 5GHz", "guest Wi-Fi 2.4GHz" or the Ethernet
            port "ETH4".
        ip (str | None): its IPv4 address, or the last one it had.
        old_name (str | None): its name before, if it was renamed.
        reason (str | None): why the router was lost, e.g. "no answer in time".

    """

    kind: Kind
    time: datetime = field(default_factory=lambda: datetime.now().astimezone())
    device: str | None = None
    name: str | None = None
    where: str | None = None
    ip: str | None = None
    old_name: str | None = None
    reason: str | None = None

    def describe(self) -> str:
        """One line, e.g. "Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)"."""
        details = f"({', '.join(filter(None, (self.device, self.ip)))})"
        on = f" on {self.where}" if self.where else ""
        name = self.name or "A device"
        if self.kind == "joined":
            return f"{name} joined{on} {details}"
        if self.kind == "new":
            return f"New device: {name} joined{on} {details}"
        if self.kind == "left":
            return f"{name} left {details}"
        if self.kind == "renamed":
            return f"{self.old_name} is now called {name} {details}"
        if self.kind == "removed":
            return f"{name} was removed from the device list {details}"
        if self.kind == "lost":
            return f"Lost the router: {self.reason}. Trying again until it answers."
        return "The router answers again."

    def to_dict(self) -> dict[str, Any]:
        """The event as JSON-compatible objects, without the fields that are None."""
        found: dict[str, Any] = {"time": self.time.isoformat(timespec="seconds"), "kind": self.kind}
        for name in ("device", "name", "where", "ip", "old_name", "reason"):
            if (value := getattr(self, name)) is not None:
                found[name] = value
        return found

    def __str__(self) -> str:
        return self.describe()


def _band(interface: str) -> str | None:
    """The band in an interface's name, e.g. "5GHz" for "vap5g0priv", as seen on an Internet Box 5 Pro."""
    match = re.match(r"vap(2|5|6)g", interface, re.IGNORECASE)
    return {"2": "2.4GHz", "5": "5GHz", "6": "6GHz"}[match.group(1)] if match else None


@dataclass
class _Device:
    name: str | None
    active: bool
    interface: str | None
    band: str | None
    ip: str | None
    # Added while not connected: it's "new" when it joins.
    new: bool = False

    @property
    def where(self) -> str | None:
        """e.g. "Wi-Fi 5GHz" or "ETH4". The Wi-Fi's interfaces are "vap5g0priv" or "vap2g0guest" on an Internet Box 5
        Pro, "wl0" or "wlguest2" on an Internet Box 4."""
        interface = self.interface
        if not interface or not interface.lower().startswith(("vap", "wl")):
            return interface
        wifi = f"Wi-Fi {self.band}" if self.band else f"Wi-Fi ({interface})"
        return f"guest {wifi}" if "guest" in interface.lower() else wifi


def _active(value: object) -> bool:
    """A device's Active: true or false in the device list, "1" or "0" in a "changed" event."""
    return value in (True, 1, "1", "true")


def _is_device(device: Mapping[str, Any]) -> bool:
    """A device on the home network: not one of the router's own interfaces, e.g. "ETH4", nor a phone account."""
    tags = str(device.get("Tags") or "").split()
    return "physical" in tags and "self" not in tags


def _device(device: Mapping[str, Any]) -> _Device:
    interface = device.get("InterfaceName") or None
    band = device.get("OperatingFrequencyBand") or (interface and _band(interface)) or None
    return _Device(device.get("Name"), _active(device.get("Active")), interface, band, device.get("IPAddress") or None)


def _read_devices(client: InternetBoxClient) -> dict[str, _Device]:
    devices = json.loads(client.devices.get()).get("status") or []
    return {device["Key"]: _device(device) for device in devices if device.get("Key") and _is_device(device)}


# What to tell: the kind, the device's key, its old name if renamed, and the device if removed.
_Told = tuple[Kind, str, str | None, _Device | None]


class _Follower:
    """The devices, as the events change them."""

    def __init__(self, devices: dict[str, _Device]) -> None:
        self.devices = devices

    def handle(self, raw_events: Iterable[Mapping[str, Any]]) -> list[Event]:
        """The events to tell for a poll's events. They're told after all of them, so that a device that joined is
        told with where it is: its interface may change after it joined."""
        told: list[_Told] = []
        for raw in raw_events:
            self._apply(raw, told)
        return self._events(told)

    def resync(self, devices: Mapping[str, _Device]) -> list[Event]:
        """The events to tell for what changed in the device list, e.g. while the router was lost."""
        told: list[_Told] = []
        for key, device in devices.items():
            self._set(key, device, told)
        for key in [key for key in self.devices if key not in devices]:
            self._remove(key, told)
        return self._events(told)

    def _events(self, told: list[_Told]) -> list[Event]:
        found = []
        for kind, key, old_name, removed in told:
            device = removed or self.devices[key]
            found.append(Event(kind, device=key, name=device.name, where=device.where, ip=device.ip, old_name=old_name))
        return found

    def _apply(self, raw: Mapping[str, Any], told: list[_Told]) -> None:
        data = raw.get("data") or {}
        handler = str(data.get("handler") or "")
        key = handler.removeprefix(_HANDLER)
        # e.g. Devices.Device.<mac>.Names, and the device list's queries
        if not handler.startswith(_HANDLER) or "." in key:
            return
        reason = str((data.get("object") or {}).get("reason") or "")
        attributes = (data.get("object") or {}).get("attributes") or {}
        # The whole device: device_added, device_updated, and e.g. wifi_device_updated, eth_device_updated
        if reason == "device_added" or reason.endswith("device_updated"):
            whole = attributes.get(key)
            if isinstance(whole, Mapping) and _is_device(whole):
                self._set(key, _device(whole), told)
        elif reason == "changed" and key in self.devices:
            device = replace(self.devices[key])
            if "Name" in attributes:
                device.name = attributes["Name"]
            if "Active" in attributes:
                device.active = _active(attributes["Active"])
            if "IPAddress" in attributes:
                device.ip = attributes["IPAddress"] or None
            if "InterfaceName" in attributes and attributes["InterfaceName"] != device.interface:
                device.interface = attributes["InterfaceName"] or None
                device.band = _band(device.interface or "")
            if "OperatingFrequencyBand" in attributes:
                device.band = attributes["OperatingFrequencyBand"] or None
            self._set(key, device, told)
        elif reason == "device_deleted" and key in self.devices:
            self._remove(key, told)

    def _remove(self, key: str, told: list[_Told]) -> None:
        told.append(("removed", key, None, self.devices.pop(key)))

    def _set(self, key: str, device: _Device, told: list[_Told]) -> None:
        before = self.devices.get(key)
        if before is None:
            # Added, or one the device list didn't have yet.
            before = replace(device, active=False, name=None)
            device.new = True
        else:
            device.new = before.new
        if not device.active:
            # The router forgets where a device that left was, and its address: keep the last ones.
            if not device.interface:
                device.interface, device.band = before.interface, before.band
            device.ip = device.ip or before.ip
        self.devices[key] = device
        if before.name and device.name and device.name != before.name and not device.new:
            told.append(("renamed", key, before.name, None))
        if device.active != before.active:
            if device.active and device.new:
                device.new = False
                told.append(("new", key, None, None))
            else:
                told.append(("joined" if device.active else "left", key, None, None))


def _open_channel(client: InternetBoxClient) -> int:
    answer = json.loads(client.events.open_channel(_SUBSCRIPTIONS))
    return (answer.get("status") or answer.get("data") or {})["channelid"]


def _reason(error: requests.RequestException) -> str:
    if isinstance(error, requests.HTTPError):
        return f"HTTP error {error.response.status_code}" if error.response is not None else "HTTP error"
    return "no answer in time" if isinstance(error, requests.Timeout) else "can't connect"


def events(client: InternetBoxClient, retry: float = 5, max_retry: float = 60) -> Iterator[Event]:
    """The devices that join or leave the home network, new, renamed and removed ones, as it happens. Runs until you
    stop.

    It reads the device list, then listens on an event channel, as the web interface does. If the router stops
    answering, e.g. while it restarts, it yields a "lost" event and tries again after retry seconds, then twice as long
    each time, up to max_retry. Once the router answers, it yields "back", then the devices that joined, left, were
    new, renamed or removed in between.

    Give the client an application name of its own, e.g. ``InternetBoxClient(application_name="pyinternetbox-watch")``:
    logging in with the same name, e.g. in the web interface with the default one, ends the other session.

    Args:
        client (InternetBoxClient): the router.
        retry (float): seconds to wait before trying again, after the router stopped answering.
        max_retry (float): the longest wait between tries.

    Yields:
        Event: each device that joined or left, was new, renamed or removed, and the router lost or back.

    Raises:
        LoginRefusedError, LoginBlockedError: if the router refuses the login.
        requests.ConnectionError, requests.Timeout: if the router can't be reached at first. The device list is read
            when events() is called, so these are raised then.
        requests.HTTPError: if the router refuses to read the devices or to listen for events, before it first did.
            After that, an error is taken for the router being unwell, e.g. while it starts, and yields "lost".

    """
    return _follow(client, _Follower(_read_devices(client)), retry, max_retry)


def _follow(client: InternetBoxClient, follower: _Follower, retry: float, max_retry: float) -> Iterator[Event]:
    wait = retry
    lost = False
    # Whether a poll has worked: until then, the router refusing to listen for events is raised. After, it's taken for
    # the router being unwell, e.g. while it starts after a restart.
    worked = False
    while True:
        try:
            if lost:
                devices = _read_devices(client)
                lost, wait = False, retry
                yield Event("back")
                yield from follower.resync(devices)
            channel = _open_channel(client)
            polled = False
            while True:
                try:
                    status = json.loads(client.events.poll(channel)).get("status") or {}
                except requests.HTTPError as exc:
                    if isinstance(exc, (LoginRefusedError, LoginBlockedError)) or not polled:
                        raise
                    # The router closes a channel that isn't polled for about 8 seconds, and then answers 500. Events
                    # may be lost, so read the devices again before opening another.
                    logger.info("The event channel closed (%s): opening another.", exc)
                    break
                polled = worked = True
                channel = status.get("channelid") or channel
                yield from follower.handle(status.get("events") or [])
            yield from follower.resync(_read_devices(client))
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            if isinstance(exc, (LoginRefusedError, LoginBlockedError)) or (isinstance(exc, requests.HTTPError) and not worked):
                raise
            if not lost:
                lost = True
                yield Event("lost", reason=_reason(exc))
            logger.info("The router doesn't answer, trying again in %s s: %s", wait, exc)
            time.sleep(wait)
            wait = min(wait * 2, max_retry)
