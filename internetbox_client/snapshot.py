"""Snapshots of a router's settings, to see what changed since: e.g. after trying something out, after an AI app changed
settings through the MCP server, or after a firmware update.

A snapshot has the settings pyinternetbox can change, read with reads only: Wi-Fi, devices' names and types, parental
controls, DHCP, DNS, DynDNS, the firewall and port forwarding, WireGuard, the LEDs, static routes and the phone book.
Live values, such as connected devices, counters or the current channel when the router chooses it, are left out, so
two snapshots only differ where a setting changed.

    from internetbox_client import InternetBoxClient, snapshot

    with InternetBoxClient() as ibox:
        before = snapshot.take(ibox)
        ...
        for change in snapshot.diff(before, snapshot.take(ibox)):
            print(change)
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

import requests

from internetbox_client.utils.APIClient import LoginBlockedError, LoginRefusedError
from internetbox_client.utils.helpers import HIDDEN, hide_secrets, normalize_mac

if TYPE_CHECKING:
    from internetbox_client import InternetBoxClient

FORMAT = 1

_BANDS = {"2.4GHz": "Enabled24GHz", "5GHz": "Enabled5GHz", "6GHz": "Enabled6GHz"}
# Port forwarding and pinholes that devices open themselves.
_OPENED_BY_DEVICES = {"upnp", "pcp"}


class _Reads:
    """The router's answers, decoded, each read once."""

    def __init__(self, client: InternetBoxClient) -> None:
        self.client = client
        self._answers: dict[tuple, Any] = {}

    def answer(self, group: str, method: str, *args: object) -> Any:
        key = (group, method, *args)
        if key not in self._answers:
            self._answers[key] = json.loads(getattr(getattr(self.client, group), method)(*args))
        return self._answers[key]

    def status(self, group: str, method: str, *args: object) -> Any:
        return self.answer(group, method, *args)["status"]

    def settings(self, group: str, method: str, *args: object) -> Any:
        """The answer's settings: in "status" on some models, in "data" on others."""
        answer = self.answer(group, method, *args)
        return answer["status"] if isinstance(answer.get("status"), dict) else answer["data"]


def _without(item: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {key: value for key, value in item.items() if key not in keys}


def _mac(key: str) -> str:
    """A MAC address in the router's format, so the same device has the same key everywhere. Other keys stay."""
    try:
        return normalize_mac(key)
    except ValueError:
        return key


def _keyed(items: Mapping[str, Any]) -> dict[str, Any]:
    """Rules by ID, without their live Status, and without the ones devices opened themselves."""
    return {
        key: _without(item, "Id", "Status") for key, item in items.items() if str(item.get("Origin", "")).lower() not in _OPENED_BY_DEVICES
    }


def _wifi(r: _Reads) -> dict[str, Any]:
    summary = r.answer("wifi", "summary")
    networks: dict[str, Any] = {}
    for network in summary["networks"]:
        name = f"{network['network']} {network['band']}"
        name = next(n for n in (name, *(f"{name} ({i})" for i in range(2, 9))) if n not in networks)
        networks[name] = {key: network[key] for key in ("ssid", "password", "encryption", "visible")}
    return {
        "enabled": summary["enabled"],
        "bands_share_settings": summary["bands_share_settings"],
        "wps": summary["wps"],
        "networks": networks,
    }


def _radios(r: _Reads) -> dict[str, Any]:
    bands = dict.fromkeys(network["band"] for network in r.answer("wifi", "summary")["networks"] if network["network"] == "Wi-Fi")
    radios = {}
    for band in bands:
        radio = r.status("wifi", "radio", band)
        power = radio["TransmitPower"]
        radios[band] = {
            # An Internet Box 5 Pro has both: PersistentEnable is the band's switch.
            "enabled": radio.get("PersistentEnable", radio.get("Enable")),
            "channel": "auto" if radio["AutoChannelEnable"] else radio["Channel"],
            "bandwidth": radio["OperatingChannelBandwidth"],
            "power": "auto" if power == -1 else power,
        }
    return radios


def _standards(r: _Reads) -> dict[str, Any]:
    standards = r.status("wifi", "steering_operating_standards")
    return {band: standards[field] for band, field in _BANDS.items() if field in standards}


def _wifi_schedule(r: _Reads) -> dict[str, Any] | None:
    if not r.answer("scheduler", "wifi_schedule")["status"]:
        return None
    return _without(r.answer("scheduler", "wifi_schedule")["data"]["scheduleInfo"], "value")


def _power_saving_6ghz(r: _Reads) -> bool | None:
    profile = r.status("power_management", "profiles").get("ECO_6G_SCS")
    return None if profile is None else profile["Activate"]


def _devices(r: _Reads) -> dict[str, Any]:
    devices = {}
    for device in r.status("devices", "get"):
        tags = str(device.get("Tags") or "").split()
        if "physical" not in tags or "self" in tags:
            continue
        settings = {"name": device.get("Name"), "type": device.get("DeviceType")}
        dns_name = next((name.get("Name") for name in device.get("Names") or [] if name.get("Source") == "dns"), None)
        if dns_name:
            settings["dns_name"] = dns_name
        devices[_mac(device["Key"])] = settings
    return devices


def _access_schedules(r: _Reads) -> dict[str, Any]:
    return {
        _mac(entry["ID"]): _without(entry, "ID", "value") for entry in r.settings("scheduler", "complete_schedules", "ToD")["scheduleInfo"]
    }


def _time_limits(r: _Reads) -> dict[str, Any]:
    return {_mac(id): _without(r.settings("mst", "config", id), "subject", "status") for id in r.settings("mst", "get")["ids"]}


def _static_leases(r: _Reads) -> dict[str, Any]:
    return {
        pool: {_mac(lease["MACAddress"]): lease["IPAddress"] for lease in r.status("dhcp", "static_leases", pool)}
        for pool in ("default", "guest")
    }


def _upstream_dns(r: _Reads) -> dict[str, Any]:
    servers = r.status("dns", "settings")
    return {
        "mode": r.status("dns", "mode")["Mode"],
        "servers": [servers[key]["DNS"] for key in sorted(servers) if key.startswith("webuidns")],
    }


def _dyndns_hosts(r: _Reads) -> dict[str, Any]:
    return {host["hostname"]: _without(host, "hostname", "last_update", "status") for host in r.status("dyndns", "hosts")}


def _custom_rules(r: _Reads) -> dict[str, Any]:
    return {rule["id"]: _without(rule, "id") for rule in r.answer("firewall", "custom_rules")}


def _wireguard_server(r: _Reads) -> dict[str, Any]:
    servers = [server for server in r.status("wireguard", "server_status").values() if server]
    return _without(servers[0], "Status") if servers else {}


def _wireguard_clients(r: _Reads) -> dict[str, Any]:
    clients = [client for client in r.status("wireguard", "clients").values() if client]
    return {client["Alias"]: _without(client, "Alias", "Status") for client in clients}


def _phonebook(r: _Reads) -> dict[str, Any]:
    return {contact["uniqueID"]: _without(contact, "uniqueID", "lastRevision") for contact in r.status("phonebook", "all_contacts")}


# The parts of a snapshot: where each goes in "settings", and how it's read. A part the router doesn't answer is left out.
_PARTS: dict[str, Callable[[_Reads], Any]] = {
    "wifi": _wifi,
    "wifi.radios": _radios,
    "wifi.standards": _standards,
    "wifi.guest_enabled": lambda r: r.settings("wifi", "guest")["Enable"],
    "wifi.steering": lambda r: r.status("wifi", "steering")["Enable"],
    "wifi.steering_exceptions": lambda r: r.status("wifi", "steering_exception_list"),
    "wifi.wlan_box_sync": lambda r: r.status("wifi", "steering_master_config")["SyncEnableField"],
    "wifi.schedule": _wifi_schedule,
    "wifi.power_saving_6ghz": _power_saving_6ghz,
    "devices": _devices,
    "parental_controls.access_schedules": _access_schedules,
    "parental_controls.time_limits": _time_limits,
    "dhcp.static_leases": _static_leases,
    "dns.upstream": _upstream_dns,
    "dns.device_servers": lambda r: {"ipv4": r.status("dns", "user"), "ipv6": r.status("dns", "user_ipv6")},
    "dns.cache": lambda r: r.status("dns", "cache")["Enable"],
    "dyndns.enabled": lambda r: r.status("dyndns", "global_enable"),
    "dyndns.hosts": _dyndns_hosts,
    "firewall.level": lambda r: r.status("firewall", "level"),
    "firewall.ipv6_level": lambda r: r.status("firewall", "ipv6_level"),
    "firewall.respond_to_ping": lambda r: r.status("firewall", "respond_to_ping"),
    "firewall.upnp": lambda r: r.status("firewall", "status")["UpnpPortForwardingEnable"],
    "firewall.port_forwarding": lambda r: _keyed(r.status("firewall", "port_forwarding")),
    "firewall.protocol_forwarding": lambda r: _keyed(r.status("firewall", "protocol_forwarding")),
    "firewall.dmz": lambda r: _keyed(r.status("firewall", "dmz")),
    "firewall.ipv6_pinholes": lambda r: _keyed(r.status("firewall", "ipv6_pinholes")),
    "firewall.custom_rules": _custom_rules,
    "firewall.custom_policy": lambda r: r.answer("firewall", "custom_policy"),
    "wireguard.enabled": lambda r: r.status("wireguard", "app_status")["WireGuard."]["Enable"],
    "wireguard.server": _wireguard_server,
    "wireguard.clients": _wireguard_clients,
    "led.status_brightness": lambda r: r.status("led", "status", "Status")["Brightness"],
    "led.wifi_brightness": lambda r: r.status("led", "status", "Wireless")["Brightness"],
    "static_routes": lambda r: r.status("nmc", "static_routes"),
    "phonebook": _phonebook,
}


def _why(exc: Exception) -> str:
    """Why a part isn't in a snapshot."""
    if isinstance(exc, requests.HTTPError):
        code = getattr(exc.response, "status_code", None)
        return "not on this router (404)" if code == 404 else f"the router answered {code}: {str(exc).splitlines()[0]}"
    if isinstance(exc, KeyError):
        return f"the router's answer has no {exc.args[0]!r}"
    return f"unexpected answer: {type(exc).__name__}: {exc}"


def _put(tree: dict[str, Any], path: str, value: Any) -> None:
    *parents, key = path.split(".")
    for parent in parents:
        tree = tree.setdefault(parent, {})
    tree[key] = value


def take(client: InternetBoxClient, show_secrets: bool = False) -> dict[str, Any]:
    """Read the router's settings into a snapshot, with reads only.

    It takes a few seconds: about 50 requests, and one more for each device with a time limit. A part the router
    doesn't answer, e.g. WireGuard on an Internet Box 2, is left out and listed in "unavailable".

    Args:
        client (InternetBoxClient): the router.
        show_secrets (bool): keep passwords and keys, e.g. the Wi-Fi password. By default they're "<hidden>", so a
            change of password doesn't show in diff().

    Returns:
        dict: the snapshot, as JSON-compatible objects: when it was taken ("taken"), the router's model and firmware
            ("router"), its settings ("settings"), and the parts it couldn't read, with the reason ("unavailable").

    Raises:
        requests.RequestException: if the router can't be reached, or refuses the login.

    """
    from internetbox_client import __version__

    reads = _Reads(client)
    settings: dict[str, Any] = {}
    unavailable: dict[str, str] = {}
    for path, read in _PARTS.items():
        try:
            _put(settings, path, read(reads))
        except (LoginBlockedError, LoginRefusedError):
            raise
        except (requests.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            unavailable[path] = _why(exc)
    try:
        info = reads.status("devices", "info")
        router = {"model": info.get("ModelName"), "firmware": info.get("SoftwareVersion")}
    except (requests.HTTPError, KeyError, TypeError, ValueError, AttributeError):
        router = {"model": None, "firmware": None}
    return {
        "format": FORMAT,
        "taken": datetime.now().astimezone().isoformat(timespec="seconds"),
        "pyinternetbox": __version__,
        "router": router,
        "secrets_shown": show_secrets,
        "parts": list(_PARTS),
        "unavailable": unavailable,
        "settings": settings if show_secrets else hide_secrets(settings),
    }


def save(snapshot: Mapping[str, Any], path: str | os.PathLike[str]) -> None:
    """Save a snapshot to a JSON file that only you can read (mode 600 on Linux and macOS), replacing the file if it's
    there. Even without passwords and keys, it shows your devices and how your network is set up."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(snapshot, file, indent=2, ensure_ascii=False)
        file.write("\n")


def load(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Load a snapshot that save() saved.

    Raises:
        OSError: if the file can't be read.
        ValueError: if it isn't a snapshot.

    """
    with open(path, encoding="utf-8") as file:
        try:
            snapshot = json.load(file)
        except ValueError:
            snapshot = None
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("settings"), dict) or not isinstance(snapshot.get("format"), int):
        raise ValueError(f"{os.fspath(path)} isn't a snapshot of a router's settings, as `ibox snapshot` saves them.")
    if snapshot["format"] > FORMAT:
        raise ValueError(f"{os.fspath(path)} was saved by a newer pyinternetbox ({snapshot.get('pyinternetbox')}): update it to read it.")
    return snapshot


def _render(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _segment(key: str) -> str:
    return f".{key}" if re.fullmatch(r"[A-Za-z_]\w*", key, re.ASCII) else f"[{_render(key)}]"


@dataclass(frozen=True)
class Change:
    """A setting that differs between two snapshots.

    Attributes:
        kind (str): "added", "removed" or "changed".
        path (tuple[str, ...]): where it is in the snapshots' settings, e.g. ("wifi", "radios", "5GHz", "power").
        old: its value in the older snapshot, or None if it was added.
        new: its value in the newer snapshot, or None if it was removed.
        label (str | None): the name of the device or item it belongs to, if the path doesn't say, e.g. the device's
            name for a change in its parental controls.

    """

    kind: Literal["added", "removed", "changed"]
    path: tuple[str, ...]
    old: Any = None
    new: Any = None
    label: str | None = None

    @property
    def where(self) -> str:
        """The path, in jq's notation, e.g. wifi.radios["5GHz"].power."""
        return "".join(_segment(key) for key in self.path).removeprefix(".")

    def to_dict(self, show_secrets: bool = False) -> dict[str, Any]:
        """The change as JSON-compatible objects. Passwords and keys show as "<hidden>" unless show_secrets."""
        found: dict[str, Any] = {"kind": self.kind, "path": list(self.path)}
        if self.label:
            found["label"] = self.label
        if self.kind != "added":
            found["old"] = self._shown(self.old, show_secrets)
        if self.kind != "removed":
            found["new"] = self._shown(self.new, show_secrets)
        return found

    def describe(self, show_secrets: bool = False) -> str:
        """One line, e.g. '~ wifi.radios["5GHz"].power: 25 -> "auto"'. Passwords and keys show as "<hidden>" unless
        show_secrets."""
        where = self.where + (f" ({self.label})" if self.label else "")
        old, new = _render(self._shown(self.old, show_secrets)), _render(self._shown(self.new, show_secrets))
        if self.kind == "added":
            return f"+ {where}: {new}"
        if self.kind == "removed":
            return f"- {where}: {old}"
        return f"~ {where}: {old} -> {new}"

    def __str__(self) -> str:
        return self.describe()

    def _shown(self, value: Any, show_secrets: bool) -> Any:
        if show_secrets or not self.path:
            return value
        return hide_secrets({self.path[-1]: value})[self.path[-1]]


def _part(path: tuple[str, ...], parts: set[tuple[str, ...]]) -> tuple[str, ...] | None:
    """The part a setting belongs to: the longest one whose path starts its path."""
    return next((path[:n] for n in range(len(path), 0, -1) if path[:n] in parts), None)


def diff(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[Change]:
    """The settings that differ between two snapshots, from take() or load().

    A part that either snapshot doesn't have, because the router didn't answer it or the snapshot is from a version of
    pyinternetbox without it, isn't compared. Neither are passwords and keys that either snapshot hides.

    Args:
        old (dict): the older snapshot.
        new (dict): the newer snapshot.

    Returns:
        list[Change]: the differences, in the snapshots' order.

    """

    def parts(snapshot: Mapping[str, Any]) -> set[tuple[str, ...]]:
        return {tuple(part.split(".")) for part in snapshot.get("parts") or []}

    def unavailable(snapshot: Mapping[str, Any]) -> set[tuple[str, ...]]:
        return {tuple(part.split(".")) for part in snapshot.get("unavailable") or {}}

    every_part = parts(old) | parts(new)
    compared = (parts(old) & parts(new)) - unavailable(old) - unavailable(new)
    # Where parts are below others, e.g. "dns" for "dns.upstream" and "dns.cache": each part is compared on its own.
    containers = {part[:n] for part in every_part for n in range(1, len(part))} - every_part
    devices = {**(old["settings"].get("devices") or {}), **(new["settings"].get("devices") or {})}
    device_names = {mac: device.get("name") for mac, device in devices.items() if isinstance(device, dict)}

    def label(key: str, value: Any, outer: str | None) -> str | None:
        """What a setting belongs to: an item's name, a device's name for its MAC address, or else what outer belongs to."""
        if isinstance(value, dict) and isinstance(value.get("name"), str) and value["name"]:
            return value["name"]
        return device_names.get(key) or outer

    def walk(path: tuple[str, ...], before: Any, after: Any, outer: str | None) -> Iterator[Change]:
        if not (isinstance(before, dict) and isinstance(after, dict)):
            if before != after and HIDDEN not in (before, after):
                yield Change("changed", path, old=before, new=after, label=None if path[-1:] == ("name",) else outer)
            return
        for key in [*before, *(key for key in after if key not in before)]:
            inner = path + (key,)
            if key in before and key in after:
                yield from walk(inner, before[key], after[key], label(key, after[key], outer))
            elif inner in containers:
                yield from walk(inner, before.get(key, {}), after.get(key, {}), outer)
            else:
                value = before[key] if key in before else after[key]
                # An item with a name shows it already.
                shown = None if isinstance(value, dict) and value.get("name") else label(key, value, outer)
                if key in before:
                    yield Change("removed", inner, old=value, label=shown)
                else:
                    yield Change("added", inner, new=value, label=shown)

    return [change for change in walk((), old["settings"], new["settings"], None) if _part(change.path, every_part) in compared]
