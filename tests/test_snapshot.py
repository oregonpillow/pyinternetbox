"""Tests for snapshots of the router's settings: what's in them, saving and loading them, and the differences."""

from __future__ import annotations

import copy
import inspect
import json
import os
import sys
from typing import Any

import pytest
import requests

from internetbox_client import InternetBoxClient, LoginRefusedError, snapshot
from internetbox_client.snapshot import Change
from internetbox_client.utils.APIClient import APIClient
from internetbox_client.utils.labels import action

# A router's answers to each read a snapshot makes, as (group, method, *args), shortened from an Internet Box 5 Pro's.
ANSWERS: dict[tuple, Any] = {
    ("devices", "info"): {"status": {"ModelName": "IB5-P-00", "SoftwareVersion": "15.21.34", "SerialNumber": "1234"}},
    ("wifi", "summary"): {
        "enabled": True,
        "bands_share_settings": False,
        "wps": False,
        "networks": [
            {"network": "Wi-Fi", "band": "2.4GHz", "ssid": "Home", "password": "wifi-password", "encryption": "WPA2-WPA3-Personal"}
            | {"up": True, "visible": True, "channel": 6, "connected_devices": 3},
            {"network": "Wi-Fi", "band": "5GHz", "ssid": "Home", "password": "wifi-password", "encryption": "WPA2-WPA3-Personal"}
            | {"up": True, "visible": True, "channel": 44, "connected_devices": 1},
            {"network": "guest Wi-Fi", "band": "2.4GHz", "ssid": "Guests", "password": "guest-password", "encryption": "WPA2-Personal"}
            | {"up": False, "visible": True, "channel": 6, "connected_devices": 0},
        ],
    },
    ("wifi", "radio", "2.4GHz"): {
        "status": {"Enable": True, "PersistentEnable": True, "TransmitPower": 25, "AutoChannelEnable": False, "Channel": 6}
        | {"OperatingChannelBandwidth": "20MHz", "Noise": -90}
    },
    ("wifi", "radio", "5GHz"): {
        "status": {"Enable": True, "TransmitPower": -1, "AutoChannelEnable": True, "Channel": 44, "OperatingChannelBandwidth": "Auto"}
    },
    ("wifi", "steering_operating_standards"): {
        "status": {"Enabled24GHz": "b,g,n,ax", "Enabled5GHz": "a,n,ac,ax", "PossibleStandards": "a,b,g,n,ac,ax"}
    },
    ("wifi", "guest"): {"status": None, "data": {"Enable": False, "Status": "Disabled", "ActivationTimeout": 0}},
    ("wifi", "steering"): {"status": {"Enable": True, "Status": "Up"}},
    ("wifi", "steering_exception_list"): {"status": {}},
    ("wifi", "steering_master_config"): {"status": {"SyncEnableField": True, "HeartbeatTime": 60}},
    ("scheduler", "wifi_schedule"): {"status": False},
    ("power_management", "profiles"): {"status": {"ECO_6G_SCS": {"Enable": True, "Status": True, "Activate": False}}},
    ("devices", "get"): {
        "status": [
            {"Key": "AA:BB:CC:DD:EE:01", "Name": "laptop", "DeviceType": "laptop", "Tags": "lan edev mac physical eth", "Active": True},
            {"Key": "aa:bb:cc:dd:ee:02", "Name": "server", "DeviceType": "computer", "Tags": "lan physical", "Active": False}
            | {"Names": [{"Name": "server", "Source": "webui"}, {"Name": "nas", "Source": "dns"}]},
            {"Key": "lan", "Name": "lan", "Tags": "self lan mac nemo interface"},
            {"Key": "Account1", "Name": "Account1", "Tags": "voice handset sip logical"},
        ]
    },
    ("scheduler", "complete_schedules", "ToD"): {
        "status": True,
        "data": {
            "scheduleInfo": [
                {"ID": "AA:BB:CC:DD:EE:01", "enable": True, "override": "", "value": "Disable"}
                | {"schedule": [{"state": "Disable", "begin": 0, "end": 3600}]}
            ]
        },
    },
    ("mst", "get"): {"status": None, "data": {"ids": ["aabbccddee01"]}},
    ("mst", "config", "aabbccddee01"): {
        "status": None,
        "data": {"subject": "MAC:AA:BB:CC:DD:EE:01", "enable": True, "status": "Enabled", "allowedTime": {"Mon": 120}},
    },
    ("dhcp", "static_leases", "default"): {"status": [{"IPAddress": "192.168.1.20", "MACAddress": "aa:bb:cc:dd:ee:02", "LeasePath": "x"}]},
    ("dhcp", "static_leases", "guest"): {"status": []},
    ("dns", "mode"): {"status": {"Mode": "Custom"}},
    ("dns", "settings"): {
        "status": {
            "dataV4_1": {"Status": "Enabled", "DNS": "195.186.4.110"},
            "webuidns2": {"Status": "Enabled", "DNS": "9.9.9.9"},
            "webuidns1": {"Status": "Enabled", "DNS": "1.1.1.1"},
        }
    },
    ("dns", "user"): {"status": {"Source": "default", "DNSServers": ""}},
    ("dns", "user_ipv6"): {"status": {"Source": "default", "DNSServers": ""}},
    ("dns", "cache"): {"status": {"Enable": False, "Status": False, "MaxEntries": 500}},
    ("dyndns", "global_enable"): {"status": True},
    ("dyndns", "hosts"): {
        "status": [
            {"service": "No-IP", "hostname": "home.ddns.net", "username": "me", "password": "dyndns-password"}
            | {"last_update": "2026-12-11T10:00:00Z", "status": "UPDATED", "enable": True}
        ]
    },
    ("firewall", "level"): {"status": "Medium"},
    ("firewall", "ipv6_level"): {"status": "High"},
    ("firewall", "respond_to_ping"): {"status": {"enableIPv4": True, "enableIPv6": False}},
    ("firewall", "status"): {"status": {"UpnpPortForwardingEnable": False, "ChainNumberOfEntries": 23}},
    ("firewall", "port_forwarding"): {
        "status": {
            "webui_ssh": {"Id": "webui_ssh", "Origin": "webui", "Description": "ssh", "Status": "Enabled", "ExternalPort": "2222"}
            | {"InternalPort": "22", "DestinationIPAddress": "192.168.1.20", "Enable": True},
            "upnp_game": {"Id": "upnp_game", "Origin": "upnp", "Description": "game", "Status": "Enabled", "Enable": True},
        }
    },
    ("firewall", "protocol_forwarding"): {"status": {}},
    ("firewall", "dmz"): {"status": {}},
    ("firewall", "ipv6_pinholes"): {"status": {}},
    ("firewall", "custom_rules"): [
        {"name": "Telnet", "port": "23", "action": "block", "ip_version": 4, "direction": "outbound", "protocol": "tcp"}
        | {"device": None, "enabled": True, "id": "1732101234567_1", "chain": "Custom"}
    ],
    ("firewall", "custom_policy"): {"ipv4": "allow", "ipv6_outbound": "allow", "ipv6_inbound": "block"},
    ("wireguard", "app_status"): {"status": {"WireGuard.": {"Enable": True, "Status": "Enabled"}}},
    ("wireguard", "server_status"): {
        "status": {
            "WireGuard.Server.1.": {
                "PublicKey": "server-key",
                "ListenPort": 51820,
                "Status": "Disabled",
                "Enable": False,
                "Alias": "default",
            },
            "WireGuard.Server.": {},
        }
    },
    ("wireguard", "clients"): {
        "status": {
            "WireGuard.Server.1.Client.1.": {"Alias": "phone", "PublicKey": "phone-key", "PreSharedKey": "wireguard-psk"}
            | {"Status": "Disabled", "Enable": True},
            "WireGuard.Server.1.Client.": {},
        }
    },
    ("led", "status", "Status"): {"status": {"Brightness": 50, "CurrentColor": "White"}},
    ("led", "status", "Wireless"): {"status": {"Brightness": 100, "CurrentColor": "White"}},
    ("nmc", "static_routes"): {"status": {}},
    ("phonebook", "all_contacts"): {
        "status": [{"uniqueID": "c1", "key": "1", "lastRevision": "2026-12-01T00:00:00Z", "formattedName": "Anna Muster"}]
    },
}

SETTINGS = {
    "wifi": {
        "enabled": True,
        "bands_share_settings": False,
        "wps": False,
        "networks": {
            "Wi-Fi 2.4GHz": {"ssid": "Home", "password": "<hidden>", "encryption": "WPA2-WPA3-Personal", "visible": True},
            "Wi-Fi 5GHz": {"ssid": "Home", "password": "<hidden>", "encryption": "WPA2-WPA3-Personal", "visible": True},
            "guest Wi-Fi 2.4GHz": {"ssid": "Guests", "password": "<hidden>", "encryption": "WPA2-Personal", "visible": True},
        },
        "radios": {
            "2.4GHz": {"enabled": True, "channel": 6, "bandwidth": "20MHz", "power": 25},
            "5GHz": {"enabled": True, "channel": "auto", "bandwidth": "Auto", "power": "auto"},
        },
        "standards": {"2.4GHz": "b,g,n,ax", "5GHz": "a,n,ac,ax"},
        "guest_enabled": False,
        "steering": True,
        "steering_exceptions": {},
        "wlan_box_sync": True,
        "schedule": None,
        "power_saving_6ghz": False,
    },
    "devices": {
        "AA:BB:CC:DD:EE:01": {"name": "laptop", "type": "laptop"},
        "AA:BB:CC:DD:EE:02": {"name": "server", "type": "computer", "dns_name": "nas"},
    },
    "parental_controls": {
        "access_schedules": {
            "AA:BB:CC:DD:EE:01": {"enable": True, "override": "", "schedule": [{"state": "Disable", "begin": 0, "end": 3600}]}
        },
        "time_limits": {"AA:BB:CC:DD:EE:01": {"enable": True, "allowedTime": {"Mon": 120}}},
    },
    "dhcp": {"static_leases": {"default": {"AA:BB:CC:DD:EE:02": "192.168.1.20"}, "guest": {}}},
    "dns": {
        "upstream": {"mode": "Custom", "servers": ["1.1.1.1", "9.9.9.9"]},
        "device_servers": {"ipv4": {"Source": "default", "DNSServers": ""}, "ipv6": {"Source": "default", "DNSServers": ""}},
        "cache": False,
    },
    "dyndns": {"enabled": True, "hosts": {"home.ddns.net": {"service": "No-IP", "username": "me", "password": "<hidden>", "enable": True}}},
    "firewall": {
        "level": "Medium",
        "ipv6_level": "High",
        "respond_to_ping": {"enableIPv4": True, "enableIPv6": False},
        "upnp": False,
        "port_forwarding": {
            "webui_ssh": {"Origin": "webui", "Description": "ssh", "ExternalPort": "2222", "InternalPort": "22"}
            | {"DestinationIPAddress": "192.168.1.20", "Enable": True}
        },
        "protocol_forwarding": {},
        "dmz": {},
        "ipv6_pinholes": {},
        "custom_rules": {
            "1732101234567_1": {"name": "Telnet", "port": "23", "action": "block", "ip_version": 4, "direction": "outbound"}
            | {"protocol": "tcp", "device": None, "enabled": True, "chain": "Custom"}
        },
        "custom_policy": {"ipv4": "allow", "ipv6_outbound": "allow", "ipv6_inbound": "block"},
    },
    "wireguard": {
        "enabled": True,
        "server": {"PublicKey": "server-key", "ListenPort": 51820, "Enable": False, "Alias": "default"},
        "clients": {"phone": {"PublicKey": "phone-key", "PreSharedKey": "<hidden>", "Enable": True}},
    },
    "led": {"status_brightness": 50, "wifi_brightness": 100},
    "static_routes": {},
    "phonebook": {"c1": {"key": "1", "formattedName": "Anna Muster"}},
}


class FakeRouter:
    """Stands in for InternetBoxClient: answers each read from answers, and records the calls. Text is answered as it is."""

    def __init__(self, answers: dict[tuple, Any] | None = None) -> None:
        self.answers = dict(ANSWERS if answers is None else answers)
        self.calls: list[tuple] = []

    def __getattr__(self, group: str) -> Any:
        router = self

        class Group:
            def __getattr__(self, method: str) -> Any:
                def call(*args: object) -> str:
                    router.calls.append((group, method, *args))
                    answer = router.answers[(group, method, *args)]
                    if isinstance(answer, Exception):
                        raise answer
                    return answer if isinstance(answer, str) else json.dumps(answer)

                return call

        return Group()


def _http_error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} Client Error: for url: https://internetbox.example/sysbus/X", response=response)


def _snapshot(settings: dict | None = None, **fields: Any) -> dict[str, Any]:
    """A snapshot with every part, as take() makes it."""
    return {
        "format": 1,
        "taken": "2026-12-11T16:00:00+01:00",
        "pyinternetbox": "0.12.0",
        "router": {"model": "IB5-P-00", "firmware": "15.21.34"},
        "secrets_shown": False,
        "parts": list(snapshot._PARTS),
        "unavailable": {},
        "settings": copy.deepcopy(SETTINGS if settings is None else settings),
    } | fields


# ── take ──────────────────────────────────────────────────────────────


def test_take_reads_the_settings_without_live_values() -> None:
    taken = snapshot.take(FakeRouter())
    assert taken["settings"] == SETTINGS
    assert taken["router"] == {"model": "IB5-P-00", "firmware": "15.21.34"}
    assert taken["format"] == 1
    assert taken["secrets_shown"] is False
    assert taken["parts"] == list(snapshot._PARTS)
    assert taken["unavailable"] == {}


def test_take_shows_secrets_when_asked() -> None:
    settings = snapshot.take(FakeRouter(), show_secrets=True)["settings"]
    assert settings["wifi"]["networks"]["Wi-Fi 2.4GHz"]["password"] == "wifi-password"
    assert settings["dyndns"]["hosts"]["home.ddns.net"]["password"] == "dyndns-password"
    assert settings["wireguard"]["clients"]["phone"]["PreSharedKey"] == "wireguard-psk"


def test_take_only_reads() -> None:
    """Every call is a method that only reads, with arguments it takes."""
    router = FakeRouter()
    snapshot.take(router)
    client = InternetBoxClient(hostname="internetbox.example")
    for group, method, *args in router.calls:
        function = getattr(type(getattr(client, group)), method)
        assert action(function) == "read", f"{group}.{method}"
        inspect.signature(function).bind(None, *args)


def test_take_reads_each_answer_once() -> None:
    router = FakeRouter()
    snapshot.take(router)
    assert len(router.calls) == len(set(router.calls)) == len(ANSWERS)


def test_a_part_the_router_lacks_is_left_out() -> None:
    """E.g. an Internet Box 2 has no WireGuard, and answers 404."""
    router = FakeRouter()
    for key in [key for key in router.answers if key[0] == "wireguard"]:
        router.answers[key] = _http_error(404)
    taken = snapshot.take(router)
    assert "wireguard" not in taken["settings"]
    assert taken["unavailable"] == dict.fromkeys(["wireguard.enabled", "wireguard.server", "wireguard.clients"], "not on this router (404)")


@pytest.mark.parametrize(
    "answer,why",
    [
        (_http_error(500), "the router answered 500: 500 Client Error: for url: https://internetbox.example/sysbus/X"),
        (
            {"status": None, "errors": [{"description": "Object not found"}]},
            "unexpected answer: TypeError: 'NoneType' object is not subscriptable",
        ),
        ({"status": {"CurrentColor": "White"}}, "the router's answer has no 'Brightness'"),
        ("not JSON", "unexpected answer: JSONDecodeError: Expecting value: line 1 column 1 (char 0)"),
    ],
)
def test_why_a_part_is_left_out(answer: Any, why: str) -> None:
    router = FakeRouter()
    router.answers[("led", "status", "Status")] = answer
    taken = snapshot.take(router)
    assert taken["unavailable"] == {"led.status_brightness": why}
    assert "status_brightness" not in taken["settings"]["led"]


def test_a_router_without_the_6ghz_power_saving_profile() -> None:
    """Routers without 6 GHz Wi-Fi, e.g. an Internet Box 4, have other profiles."""
    router = FakeRouter()
    router.answers[("power_management", "profiles")] = {"status": {"GPON_WAN": {"Enable": False}}}
    taken = snapshot.take(router)
    assert taken["settings"]["wifi"]["power_saving_6ghz"] is None
    assert taken["unavailable"] == {}


def test_a_wifi_schedule() -> None:
    router = FakeRouter()
    info = {"ID": "wl0", "enable": True, "base": "Weekly", "value": "Enable", "schedule": [{"state": "Disable", "begin": 0, "end": 60}]}
    router.answers[("scheduler", "wifi_schedule")] = {"status": True, "data": {"scheduleInfo": info}}
    schedule = snapshot.take(router)["settings"]["wifi"]["schedule"]
    assert schedule == {"ID": "wl0", "enable": True, "base": "Weekly", "schedule": [{"state": "Disable", "begin": 0, "end": 60}]}


def test_networks_with_the_same_name_and_band_are_all_kept() -> None:
    router = FakeRouter()
    summary = copy.deepcopy(ANSWERS[("wifi", "summary")])
    summary["networks"].append({**summary["networks"][0], "ssid": "Other"})
    router.answers[("wifi", "summary")] = summary
    networks = snapshot.take(router)["settings"]["wifi"]["networks"]
    assert [(name, network["ssid"]) for name, network in networks.items()] == [
        ("Wi-Fi 2.4GHz", "Home"),
        ("Wi-Fi 5GHz", "Home"),
        ("guest Wi-Fi 2.4GHz", "Guests"),
        ("Wi-Fi 2.4GHz (2)", "Other"),
    ]


@pytest.mark.parametrize("error", [LoginRefusedError("401 Client Error"), requests.ConnectionError("unreachable")])
def test_take_fails_if_the_router_cant_be_read(error: Exception) -> None:
    router = FakeRouter()
    router.answers[("wifi", "summary")] = error
    with pytest.raises(type(error)):
        snapshot.take(router)


def test_take_without_the_routers_model() -> None:
    router = FakeRouter()
    router.answers[("devices", "info")] = _http_error(404)
    assert snapshot.take(router)["router"] == {"model": None, "firmware": None}


def test_keys_that_arent_mac_addresses_stay() -> None:
    router = FakeRouter()
    router.answers[("devices", "get")] = {"status": [{"Key": "usb-disk", "Name": "disk", "DeviceType": "storage", "Tags": "usb physical"}]}
    assert snapshot.take(router)["settings"]["devices"] == {"usb-disk": {"name": "disk", "type": "storage"}}


# What each change the library can make shows as in a snapshot: the part, or None for actions that change no setting,
# e.g. a restart, or that change settings in any part, like restoring a backup.
_SHOWS_IN = {
    ("devices", "block"): "parental_controls.access_schedules",
    ("devices", "clear_traffic_history"): None,
    ("devices", "remove"): "devices",
    ("devices", "remove_dns_name"): "devices",
    ("devices", "rename"): "devices",
    ("devices", "reset_name"): "devices",
    ("devices", "reset_traffic_counters"): None,
    ("devices", "set_dns_name"): "devices",
    ("devices", "set_type"): "devices",
    ("devices", "unblock"): "parental_controls.access_schedules",
    ("devices", "wake_on_lan"): None,
    ("nmc", "backup_to_swisscom"): None,
    ("nmc", "delete_static_route"): "static_routes",
    ("nmc", "reboot"): None,
    ("nmc", "restore"): None,
    ("nmc", "set_static_route"): "static_routes",
    ("voice", "clear_call_list"): None,
    ("voice", "delete_call"): None,
    ("dns", "flush_cache"): None,
    ("dns", "set_cache_enabled"): "dns.cache",
    ("dns", "set_device_servers"): "dns.device_servers",
    ("dns", "set_device_servers_ipv6"): "dns.device_servers",
    ("dns", "set_upstream_servers"): "dns.upstream",
    ("wifi", "power"): "wifi.radios",
    ("wifi", "scan"): None,
    ("wifi", "search_channel"): None,
    ("wifi", "set_band_enabled"): "wifi.radios",
    ("wifi", "set_channel"): "wifi.radios",
    ("wifi", "set_device_steering"): "wifi.steering_exceptions",
    ("wifi", "set_enabled"): "wifi",
    ("wifi", "set_guest_enabled"): "wifi.guest_enabled",
    ("wifi", "set_guest_network"): "wifi",
    ("wifi", "set_network"): "wifi",
    ("wifi", "set_standard"): "wifi.standards",
    ("wifi", "set_steering_enabled"): "wifi.steering",
    ("wifi", "set_wlan_box_sync"): "wifi.wlan_box_sync",
    ("wifi", "set_wps_enabled"): "wifi",
    ("wifi", "start_wps_pairing"): None,
    ("wifi", "stop_wps_pairing"): None,
    ("wireguard", "add_client"): "wireguard.clients",
    ("wireguard", "delete_client"): "wireguard.clients",
    ("wireguard", "set_client"): "wireguard.clients",
    ("wireguard", "set_enabled"): "wireguard.enabled",
    ("wireguard", "set_server_enabled"): "wireguard.server",
    ("firewall", "delete_all_port_forwarding"): "firewall.port_forwarding",
    ("firewall", "delete_custom_rule"): "firewall.custom_rules",
    ("firewall", "delete_dmz"): "firewall.dmz",
    ("firewall", "delete_ipv6_pinhole"): "firewall.ipv6_pinholes",
    ("firewall", "delete_port_forwarding"): "firewall.port_forwarding",
    ("firewall", "delete_protocol_forwarding"): "firewall.protocol_forwarding",
    ("firewall", "enable_custom_rule"): "firewall.custom_rules",
    ("firewall", "enable_port_forwarding"): "firewall.port_forwarding",
    ("firewall", "set_custom_policy"): "firewall.custom_policy",
    ("firewall", "set_custom_rule"): "firewall.custom_rules",
    ("firewall", "set_dmz"): "firewall.dmz",
    ("firewall", "set_ipv6_level"): "firewall.ipv6_level",
    ("firewall", "set_ipv6_pinhole"): "firewall.ipv6_pinholes",
    ("firewall", "set_level"): "firewall.level",
    ("firewall", "set_port_forwarding"): "firewall.port_forwarding",
    ("firewall", "set_protocol_forwarding"): "firewall.protocol_forwarding",
    ("firewall", "set_respond_to_ping"): "firewall.respond_to_ping",
    ("firewall", "set_upnp_enabled"): "firewall.upnp",
    ("debug", "save_log_file"): None,
    ("debug", "save_wifi_logs"): None,
    ("led", "morse_code"): None,
    ("led", "party_time"): None,
    ("led", "set"): "led.status_brightness",
    ("dhcp", "add_static_lease"): "dhcp.static_leases",
    ("dhcp", "change_static_lease"): "dhcp.static_leases",
    ("dhcp", "delete_static_lease"): "dhcp.static_leases",
    ("dyndns", "delete_host"): "dyndns.hosts",
    ("dyndns", "set_enabled"): "dyndns.enabled",
    ("dyndns", "set_host"): "dyndns.hosts",
    ("phonebook", "add_contact"): "phonebook",
    ("phonebook", "delete_contact"): "phonebook",
    ("phonebook", "modify_contact"): "phonebook",
    ("power_management", "set_wifi_6ghz_power_saving"): "wifi.power_saving_6ghz",
    ("scheduler", "enable_device_schedule"): "parental_controls.access_schedules",
    ("scheduler", "enable_wifi_schedule"): "wifi.schedule",
    ("scheduler", "override_device_schedule"): "parental_controls.access_schedules",
    ("scheduler", "remove_device_schedule"): "parental_controls.access_schedules",
    ("scheduler", "remove_wifi_schedule"): "wifi.schedule",
    ("scheduler", "set_device_schedule"): "parental_controls.access_schedules",
    ("scheduler", "set_wifi_schedule"): "wifi.schedule",
    ("mst", "delete"): "parental_controls.time_limits",
    ("mst", "set"): "parental_controls.time_limits",
    ("speedtest", "start"): None,
}


def test_every_change_the_library_can_make_shows_in_a_snapshot() -> None:
    """A new method that changes a setting needs a part that reads the setting, or a None in _SHOWS_IN."""
    client = InternetBoxClient(hostname="internetbox.example")
    changes = {
        (group, name)
        for group, resource in vars(client).items()
        if isinstance(resource, APIClient)
        for name, function in inspect.getmembers(type(resource), inspect.isfunction)
        if not name.startswith("_") and action(function) != "read"
    }
    assert changes == set(_SHOWS_IN)
    assert {part for part in _SHOWS_IN.values() if part} <= set(snapshot._PARTS)


# ── save and load ─────────────────────────────────────────────────────


def test_save_and_load(tmp_path) -> None:
    path = tmp_path / "before.json"
    snapshot.save(_snapshot(), path)
    assert snapshot.load(path) == _snapshot()
    assert path.read_text(encoding="utf-8").endswith("}\n")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no file modes")
def test_save_lets_only_the_user_read_it(tmp_path) -> None:
    new, old = tmp_path / "new.json", tmp_path / "old.json"
    old.write_text("{}")
    old.chmod(0o644)
    for path in (new, old):
        snapshot.save(_snapshot(), path)
        assert os.stat(path).st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "content,message",
    [
        ("not JSON", "isn't a snapshot of a router's settings"),
        ('{"settings": {}}', "isn't a snapshot of a router's settings"),
        ('[{"format": 1}]', "isn't a snapshot of a router's settings"),
        ('{"format": 2, "pyinternetbox": "1.0.0", "settings": {}}', r"was saved by a newer pyinternetbox \(1.0.0\): update it"),
    ],
)
def test_load_refuses_other_files(tmp_path, content: str, message: str) -> None:
    path = tmp_path / "file.json"
    path.write_text(content)
    with pytest.raises(ValueError, match=message):
        snapshot.load(path)


def test_load_a_missing_file(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        snapshot.load(tmp_path / "missing.json")


# ── diff ──────────────────────────────────────────────────────────────


def test_no_changes() -> None:
    assert snapshot.diff(_snapshot(), _snapshot()) == []


def test_changes() -> None:
    after = _snapshot()
    settings = after["settings"]
    settings["wifi"]["radios"]["5GHz"]["power"] = 50
    settings["wifi"]["standards"]["2.4GHz"] = "b,g,n"
    settings["firewall"]["port_forwarding"]["webui_web"] = {"Description": "web", "Enable": True}
    del settings["firewall"]["custom_rules"]["1732101234567_1"]
    settings["dns"]["upstream"]["servers"] = ["1.1.1.1"]
    assert snapshot.diff(_snapshot(), after) == [
        Change("changed", ("wifi", "radios", "5GHz", "power"), old="auto", new=50),
        Change("changed", ("wifi", "standards", "2.4GHz"), old="b,g,n,ax", new="b,g,n"),
        Change("changed", ("dns", "upstream", "servers"), old=["1.1.1.1", "9.9.9.9"], new=["1.1.1.1"]),
        Change("added", ("firewall", "port_forwarding", "webui_web"), new={"Description": "web", "Enable": True}),
        Change("removed", ("firewall", "custom_rules", "1732101234567_1"), old=SETTINGS["firewall"]["custom_rules"]["1732101234567_1"]),
    ]


def test_changes_name_the_device_or_item_they_belong_to() -> None:
    after = _snapshot()
    settings = after["settings"]
    settings["devices"]["AA:BB:CC:DD:EE:01"]["type"] = "computer"
    settings["devices"]["AA:BB:CC:DD:EE:02"]["name"] = "backup server"
    settings["devices"]["AA:BB:CC:DD:EE:03"] = {"name": "phone", "type": "smartphone"}
    settings["parental_controls"]["time_limits"]["AA:BB:CC:DD:EE:01"]["allowedTime"]["Mon"] = 60
    settings["parental_controls"]["time_limits"]["AA:BB:CC:DD:EE:03"] = {"enable": True, "allowedTime": {}}
    settings["dhcp"]["static_leases"]["default"]["AA:BB:CC:DD:EE:02"] = "192.168.1.21"
    settings["firewall"]["custom_rules"]["1732101234567_1"]["enabled"] = False
    assert [(change.where, change.label) for change in snapshot.diff(_snapshot(), after)] == [
        ('devices["AA:BB:CC:DD:EE:01"].type', "laptop"),
        ('devices["AA:BB:CC:DD:EE:02"].name', None),
        ('devices["AA:BB:CC:DD:EE:03"]', None),
        ('parental_controls.time_limits["AA:BB:CC:DD:EE:01"].allowedTime.Mon', "laptop"),
        ('parental_controls.time_limits["AA:BB:CC:DD:EE:03"]', "phone"),
        ('dhcp.static_leases.default["AA:BB:CC:DD:EE:02"]', "backup server"),
        ('firewall.custom_rules["1732101234567_1"].enabled', "Telnet"),
    ]


def test_a_removed_device_is_named_too() -> None:
    after = _snapshot()
    del after["settings"]["devices"]["AA:BB:CC:DD:EE:01"]
    del after["settings"]["parental_controls"]["time_limits"]["AA:BB:CC:DD:EE:01"]
    assert [(change.kind, change.where, change.label) for change in snapshot.diff(_snapshot(), after)] == [
        ("removed", 'devices["AA:BB:CC:DD:EE:01"]', None),
        ("removed", 'parental_controls.time_limits["AA:BB:CC:DD:EE:01"]', "laptop"),
    ]


def test_hidden_secrets_arent_compared() -> None:
    shown = _snapshot(secrets_shown=True)
    shown["settings"]["wifi"]["networks"]["Wi-Fi 2.4GHz"]["password"] = "wifi-password"
    assert snapshot.diff(_snapshot(), shown) == []
    assert snapshot.diff(shown, _snapshot()) == []


def test_shown_secrets_are_compared() -> None:
    before, after = _snapshot(secrets_shown=True), _snapshot(secrets_shown=True)
    before["settings"]["wifi"]["networks"]["Wi-Fi 2.4GHz"]["password"] = "old-password"
    after["settings"]["wifi"]["networks"]["Wi-Fi 2.4GHz"]["password"] = "new-password"
    assert snapshot.diff(before, after) == [
        Change("changed", ("wifi", "networks", "Wi-Fi 2.4GHz", "password"), old="old-password", new="new-password")
    ]


def test_parts_either_snapshot_lacks_arent_compared() -> None:
    """E.g. WireGuard, which the router didn't answer once, or a part that an older pyinternetbox didn't read."""
    before = _snapshot(unavailable={"wireguard.clients": "the router answered 500: ..."})
    del before["settings"]["wireguard"]["clients"]
    older = _snapshot(parts=[part for part in snapshot._PARTS if part != "wifi.standards"])
    del older["settings"]["wifi"]["standards"]
    for old, new in ((before, _snapshot()), (_snapshot(), before), (older, _snapshot()), (_snapshot(), older)):
        assert snapshot.diff(old, new) == []


def test_parts_below_a_missing_one_are_compared() -> None:
    """Every part below "dns" is a part of its own: one the router didn't answer doesn't hide the others."""
    before = _snapshot(unavailable=dict.fromkeys(["dns.upstream", "dns.device_servers", "dns.cache"], "not on this router (404)"))
    del before["settings"]["dns"]
    assert snapshot.diff(before, _snapshot()) == []
    after = _snapshot(parts=[*snapshot._PARTS, "dns.forwarding"])
    after["settings"]["dns"]["forwarding"] = True
    before["parts"].append("dns.forwarding")
    before["unavailable"].pop("dns.cache")
    before["settings"]["dns"] = {"cache": True, "forwarding": False}
    assert snapshot.diff(before, after) == [
        Change("changed", ("dns", "cache"), old=True, new=False),
        Change("changed", ("dns", "forwarding"), old=False, new=True),
    ]


def test_a_part_added_or_removed_as_a_whole() -> None:
    before = _snapshot(parts=[*snapshot._PARTS, "extra.part"])
    after = copy.deepcopy(before)
    after["settings"]["extra"] = {"part": {"on": True}}
    assert snapshot.diff(before, after) == [Change("added", ("extra", "part"), new={"on": True})]


# ── Change ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "change,line",
    [
        (Change("changed", ("wifi", "radios", "5GHz", "power"), old=25, new="auto"), '~ wifi.radios["5GHz"].power: 25 -> "auto"'),
        (Change("added", ("firewall", "dmz", "webui"), new={"Enable": True}), '+ firewall.dmz.webui: {"Enable": true}'),
        (Change("removed", ("static_routes", "1"), old={"Gateway": "192.168.1.2"}), '- static_routes["1"]: {"Gateway": "192.168.1.2"}'),
        (
            Change("changed", ("devices", "AA:BB:CC:DD:EE:01", "type"), old="laptop", new="computer", label="Anna's laptop"),
            '~ devices["AA:BB:CC:DD:EE:01"].type (Anna\'s laptop): "laptop" -> "computer"',
        ),
        (Change("changed", ("wifi", "ssid_ä"), old="Zürich", new="Bern"), '~ wifi["ssid_ä"]: "Zürich" -> "Bern"'),
    ],
)
def test_describe(change: Change, line: str) -> None:
    assert change.describe() == str(change) == line


def test_secrets_are_hidden_unless_asked() -> None:
    changed = Change("changed", ("wifi", "networks", "Wi-Fi 5GHz", "password"), old="old-password", new="new-password")
    added = Change("added", ("dyndns", "hosts", "home.ddns.net"), new={"service": "No-IP", "password": "dyndns-password"})
    assert changed.describe() == '~ wifi.networks["Wi-Fi 5GHz"].password: "<hidden>" -> "<hidden>"'
    assert changed.describe(show_secrets=True) == '~ wifi.networks["Wi-Fi 5GHz"].password: "old-password" -> "new-password"'
    assert added.describe() == '+ dyndns.hosts["home.ddns.net"]: {"service": "No-IP", "password": "<hidden>"}'
    assert added.to_dict() == {
        "kind": "added",
        "path": ["dyndns", "hosts", "home.ddns.net"],
        "new": {"service": "No-IP", "password": "<hidden>"},
    }
    assert changed.to_dict(show_secrets=True)["new"] == "new-password"


def test_to_dict() -> None:
    change = Change("changed", ("devices", "AA:BB:CC:DD:EE:01", "type"), old="laptop", new="computer", label="laptop")
    assert change.to_dict() == {
        "kind": "changed",
        "path": ["devices", "AA:BB:CC:DD:EE:01", "type"],
        "label": "laptop",
        "old": "laptop",
        "new": "computer",
    }
    assert Change("removed", ("led", "status_brightness"), old=50).to_dict() == {
        "kind": "removed",
        "path": ["led", "status_brightness"],
        "old": 50,
    }
