"""Tests for watching the router's devices: the events it tells of, and losing the router."""

from __future__ import annotations

import inspect
import json
from datetime import datetime
from itertools import islice
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests

from internetbox_client import InternetBoxClient, LoginRefusedError, watch
from internetbox_client.utils.labels import action
from internetbox_client.watch import Event

PHONE, LAPTOP, PRINTER, NEW = "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:03", "AA:BB:CC:DD:EE:04"


def _listed(key: str, name: str, active: bool, **fields: Any) -> dict[str, Any]:
    """A device as in devices.get(), shortened from an Internet Box 5 Pro's."""
    return {"Key": key, "Name": name, "Active": active, "Tags": "lan edev mac physical ipv4 dhcp", "PhysAddress": key} | fields


DEVICES = [
    _listed(PHONE, "Anna's phone", True, InterfaceName="vap5g0priv", OperatingFrequencyBand="5GHz", IPAddress="192.168.1.23"),
    _listed(LAPTOP, "laptop", False, InterfaceName="ETH2", IPAddress="192.168.1.30"),
    _listed(PRINTER, "printer", True, InterfaceName="ETH4", IPAddress="192.168.1.40"),
    {"Key": "ETH4", "Name": "ETH4", "Active": True, "Tags": "self lan eth nemo interface events"},
    {"Key": "Account1", "Name": "Account1", "Tags": "voice handset sip logical"},
]


def _event(key: str, reason: str, attributes: dict[str, Any], handler: str | None = None) -> dict[str, Any]:
    """An event as the router sends it on the channel."""
    return {"data": {"handler": handler or f"Devices.Device.{key}", "object": {"reason": reason, "attributes": attributes}}}


def _changed(key: str, **attributes: Any) -> dict[str, Any]:
    return _event(key, "changed", attributes)


def _whole(key: str, reason: str, device: dict[str, Any]) -> dict[str, Any]:
    return _event(key, reason, {key: device})


def _answer(*events: dict[str, Any], channel: int = 7) -> str:
    return json.dumps({"status": {"channelid": channel, "events": list(events)}})


def _http_error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} Server Error: for url: https://internetbox.example/ws", response=response)


def _router(*polls: Any, devices: list[Any] | None = None) -> MagicMock:
    """A router whose device list is DEVICES, or each of devices in turn, and whose channel answers polls in turn."""
    client = MagicMock()
    lists = devices if devices is not None else [DEVICES]
    answers = [item if isinstance(item, Exception) else json.dumps({"status": item}) for item in lists]
    client.devices.get.side_effect = answers + answers[-1:] * 10
    client.events.open_channel.return_value = json.dumps({"status": {"channelid": 7, "events": []}})
    client.events.poll.side_effect = list(polls)
    return client


def _told(client: MagicMock, count: int) -> list[str]:
    with patch("internetbox_client.watch.time.sleep"):
        return [event.describe() for event in islice(watch.events(client), count)]


# ── Devices ───────────────────────────────────────────────────────────


def test_devices_that_join_and_leave() -> None:
    client = _router(_answer(_changed(PHONE, Active="0")), _answer(_changed(LAPTOP, Active="1"), _changed(PHONE, Active="1")))
    assert _told(client, 3) == [
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        "laptop joined on ETH2 (AA:BB:CC:DD:EE:02, 192.168.1.30)",
        "Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
    ]
    (subscriptions,), _ = client.events.open_channel.call_args
    assert {"service": "Devices.Device", "event": "changed"} in subscriptions
    assert {subscription["service"] for subscription in subscriptions} == {"Devices.Device"}
    assert [call.args for call in client.events.poll.call_args_list] == [(7,), (7,)]


def test_a_join_is_told_with_where_the_device_ends_up() -> None:
    """The router may tell the device's new interface and address after it joined, in the same poll."""
    joined = _answer(
        _changed(PHONE, Active="0"),
        _changed(PHONE, Active="1"),
        _changed(PHONE, InterfaceName="vap2g0priv"),
        _changed(PHONE, IPAddress="192.168.1.24"),
    )
    assert _told(_router(joined), 2) == [
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.24)",
        "Anna's phone joined on Wi-Fi 2.4GHz (AA:BB:CC:DD:EE:01, 192.168.1.24)",
    ]


def test_a_device_that_left_keeps_where_it_was() -> None:
    """The router forgets where a device that left was, and its address, as an Internet Box 5 Pro did."""
    gone = DEVICES[0] | {"Active": False, "InterfaceName": "", "OperatingFrequencyBand": "", "IPAddress": ""}
    left = _answer(_changed(PHONE, Active="0"), _whole(PHONE, "wifi_device_updated", gone), _changed(PHONE, IPAddress=""))
    back = _answer(_changed(PHONE, Active="1"), _changed(PHONE, InterfaceName="vap2g0priv"), _changed(PHONE, IPAddress="192.168.1.24"))
    with patch("internetbox_client.watch.time.sleep"):
        told = list(islice(watch.events(_router(left, back)), 2))
    assert [(event.kind, event.where, event.ip) for event in told] == [
        ("left", "Wi-Fi 5GHz", "192.168.1.23"),
        ("joined", "Wi-Fi 2.4GHz", "192.168.1.24"),
    ]


def test_a_new_device() -> None:
    """The events for a device the router hadn't seen, as an Internet Box 5 Pro sent them, shortened."""
    device = _listed(NEW, "Device-112", False, InterfaceName="ETH4", Tags="lan edev mac physical eth")
    events = [
        _whole(NEW, "device_added", device),
        _event(NEW, "add", {}, handler=f"Devices.Device.{NEW}.Names"),
        _event(NEW, "device_name_changed", {NEW: {"OldName": "", "NewName": "Device-112"}}),
        _changed(NEW, Tags="lan edev mac physical eth"),
        _changed(NEW, Name="Device-112"),
        _changed(NEW, Active="0"),
        _changed(NEW, InterfaceName="ETH4"),
        _changed(NEW, Active="1"),
        _whole(NEW, "device_updated", device | {"Active": True}),
        _event(NEW, "query_match_start", {"Query": {"Index": 11}, "Device": device}, handler="Devices.Query.11"),
    ]
    later = _answer(_whole(NEW, "eth_device_updated", device | {"Active": True, "IPAddress": "192.168.1.50"}), _changed(NEW, Active="0"))
    assert _told(_router(_answer(*events), later), 2) == [
        "New device: Device-112 joined on ETH4 (AA:BB:CC:DD:EE:04)",
        "Device-112 left (AA:BB:CC:DD:EE:04, 192.168.1.50)",
    ]


def test_a_new_device_that_joins_later() -> None:
    device = _listed(NEW, "Device-112", False, InterfaceName="ETH4")
    assert _told(_router(_answer(_whole(NEW, "device_added", device)), _answer(_changed(NEW, Active="1"))), 1) == [
        "New device: Device-112 joined on ETH4 (AA:BB:CC:DD:EE:04)"
    ]


def test_a_renamed_device() -> None:
    """Told once, though the router sends the new name in several events."""
    renamed = _answer(
        _changed(PRINTER, Name="office printer"),
        _event(PRINTER, "device_name_changed", {PRINTER: {"OldName": "printer", "NewName": "office printer"}}),
        _whole(PRINTER, "device_updated", DEVICES[2] | {"Name": "office printer"}),
    )
    assert _told(_router(renamed, _answer(_changed(PRINTER, Active="0"))), 2) == [
        "printer is now called office printer (AA:BB:CC:DD:EE:03, 192.168.1.40)",
        "office printer left (AA:BB:CC:DD:EE:03, 192.168.1.40)",
    ]


def test_a_removed_device() -> None:
    """The events as an Internet Box 5 Pro sent them, shortened. Its events about the device after that are left out."""
    removed = _answer(
        _whole(PRINTER, "device_deleted", DEVICES[2]),
        _event(PRINTER, "delete", {}, handler=f"Devices.Device.{PRINTER}.Names"),
        _event(PRINTER, "delete", {}, handler=f"Devices.Device.{PRINTER}"),
        _event("", "eth_device_removed", {PRINTER: None}, handler="Devices.Device"),
        _changed(PRINTER, Active="0"),
    )
    assert _told(_router(removed, _answer(_changed(PHONE, Active="0"))), 2) == [
        "printer was removed from the device list (AA:BB:CC:DD:EE:03, 192.168.1.40)",
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)",
    ]


def test_whole_device_events_tell_joins_too() -> None:
    """e.g. wifi_device_updated and ha_device_updated on an Internet Box 5 Pro, with the device's band."""
    laptop = DEVICES[1] | {"Active": True, "InterfaceName": "vap6g0priv", "OperatingFrequencyBand": "6GHz"}
    polls = _answer(_whole(PHONE, "wifi_device_updated", DEVICES[0]), _whole(LAPTOP, "ha_device_updated", laptop))
    assert _told(_router(polls), 1) == ["laptop joined on Wi-Fi 6GHz (AA:BB:CC:DD:EE:02, 192.168.1.30)"]


def test_other_events_are_left_out() -> None:
    """The router's own interfaces, traffic counters, the device list's queries, and devices it doesn't list."""
    ignored = _answer(
        _whole("ETH4", "self_device_updated", DEVICES[3] | {"Active": False}),
        _event("HGW", "network", {"HGW": {"RxBytes": 1}}),
        _event(PHONE, "network", {PHONE: {"SignalStrength": -58}}),
        _event(PHONE, "query_device_changed", {"Device": DEVICES[0] | {"Active": False}}, handler="Devices.Query.5"),
        _changed("Account1", Active="0"),
        _changed("AA:BB:CC:DD:EE:99", Active="1"),
        _event(PHONE, "add", {}, handler=f"Devices.Device.{PHONE}.UDevice.ETH4"),
        _event(PHONE, "changed", {"Active": "0"}, handler=f"Devices.Device.{PHONE}.Names"),
        _event("", "changed", {"Active": "0"}, handler="NeMo.Intf.data"),
        {"data": None},
    )
    assert _told(_router(ignored, _answer(_changed(PRINTER, Active="0"))), 1) == ["printer left (AA:BB:CC:DD:EE:03, 192.168.1.40)"]


def test_a_device_that_moves_to_another_band() -> None:
    moved = _answer(_changed(PHONE, InterfaceName="vap2g0priv"), _changed(PHONE, Active="0"))
    moved_again = _answer(_changed(PHONE, InterfaceName="wl1", OperatingFrequencyBand="6GHz"), _changed(PHONE, Active="1"))
    assert _told(_router(moved, moved_again), 2) == [
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        "Anna's phone joined on Wi-Fi 6GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
    ]


@pytest.mark.parametrize(
    "fields,where",
    [
        ({"InterfaceName": "vap2g0guest", "OperatingFrequencyBand": "2.4GHz"}, "guest Wi-Fi 2.4GHz"),
        ({"InterfaceName": "vap5g0priv"}, "Wi-Fi 5GHz"),
        ({"InterfaceName": "wl0", "OperatingFrequencyBand": "5GHz"}, "Wi-Fi 5GHz"),
        ({"InterfaceName": "wlguest2"}, "guest Wi-Fi (wlguest2)"),
        ({"InterfaceName": "wl1"}, "Wi-Fi (wl1)"),
        ({"InterfaceName": "ETH1"}, "ETH1"),
        ({"InterfaceName": ""}, None),
        ({}, None),
    ],
)
def test_where_a_device_is(fields: dict[str, Any], where: str | None) -> None:
    """The Wi-Fi's interfaces, as seen on an Internet Box 5 Pro, e.g. vap5g0priv, and an Internet Box 4, e.g. wl0."""
    device = _listed(LAPTOP, "laptop", True, **fields)
    event = next(watch.events(_router(_answer(_whole(LAPTOP, "device_updated", device)))))
    assert event.where == where


# ── The channel and the router ────────────────────────────────────────


def test_a_closed_channel_is_opened_again() -> None:
    """After a closed channel, the device list is read again, as events may be lost."""
    devices_later = [DEVICES[0] | {"Active": False}, *DEVICES[1:]]
    client = _router(
        _answer(), _http_error(500), _answer(channel=8), _answer(_changed(PHONE, Active="1"), channel=8), devices=[DEVICES, devices_later]
    )
    client.events.open_channel.side_effect = [_answer(channel=7), _answer(channel=8)]
    assert _told(client, 2) == [
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        "Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
    ]
    assert [call.args for call in client.events.poll.call_args_list] == [(7,), (7,), (8,), (8,)]


def test_the_channel_the_router_answers_with_is_polled() -> None:
    client = _router(_answer(channel=9), _answer(_changed(PRINTER, Active="0"), channel=9))
    _told(client, 1)
    assert [call.args for call in client.events.poll.call_args_list] == [(7,), (9,)]


@pytest.mark.parametrize("error", [_http_error(500), LoginRefusedError("401 Client Error")])
def test_a_channel_that_fails_at_once_is_raised(error: Exception) -> None:
    """e.g. a router that refuses to poll: opening one channel after the other wouldn't help."""
    client = _router(error)
    with pytest.raises(type(error)):
        _told(client, 1)


def test_login_refused_later_is_raised() -> None:
    client = _router(_answer(), LoginRefusedError("401 Client Error"))
    with pytest.raises(LoginRefusedError):
        _told(client, 1)


def test_losing_the_router() -> None:
    """e.g. while it restarts: told once, tried again less and less often, then the devices that changed meanwhile."""
    unreachable = requests.ConnectionError("Max retries exceeded")
    devices_later = [DEVICES[0] | {"Active": False}, DEVICES[1] | {"Active": True}]
    client = _router(
        _answer(),
        requests.ReadTimeout("Read timed out"),
        _answer(_changed(PHONE, Active="1")),
        devices=[DEVICES, unreachable, unreachable, requests.ConnectTimeout("timed out"), devices_later],
    )
    with patch("internetbox_client.watch.time.sleep") as sleep:
        told = list(islice(watch.events(client, retry=5, max_retry=15), 6))
    assert [event.describe() for event in told] == [
        "Lost the router: no answer in time. Trying again until it answers.",
        "The router answers again.",
        "Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        "laptop joined on ETH2 (AA:BB:CC:DD:EE:02, 192.168.1.30)",
        "printer was removed from the device list (AA:BB:CC:DD:EE:03, 192.168.1.40)",
        "Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
    ]
    assert [call.args for call in sleep.call_args_list] == [(5,), (10,), (15,), (15,)]


def test_a_device_renamed_while_the_router_was_lost() -> None:
    client = _router(requests.ConnectionError("unreachable"), devices=[DEVICES, [*DEVICES[:2], DEVICES[2] | {"Name": "office printer"}]])
    assert _told(client, 3)[2] == "printer is now called office printer (AA:BB:CC:DD:EE:03, 192.168.1.40)"


def test_errors_once_it_worked_are_taken_for_a_lost_router() -> None:
    """e.g. while the router starts after a restart, it may answer 503 for a while."""
    client = _router(_answer(), _http_error(500), _answer(_changed(PRINTER, Active="0")), devices=[DEVICES, _http_error(503), DEVICES])
    assert _told(client, 3) == [
        "Lost the router: HTTP error 503. Trying again until it answers.",
        "The router answers again.",
        "printer left (AA:BB:CC:DD:EE:03, 192.168.1.40)",
    ]


def test_a_channel_that_cant_be_opened_at_first_is_raised() -> None:
    client = _router()
    client.events.open_channel.side_effect = _http_error(403)
    with pytest.raises(requests.HTTPError):
        _told(client, 1)


def test_the_wait_starts_again_after_the_router_is_back() -> None:
    unreachable = requests.ConnectionError("Max retries exceeded")
    client = _router(unreachable, unreachable, devices=[DEVICES, unreachable, DEVICES, DEVICES])
    with patch("internetbox_client.watch.time.sleep") as sleep:
        told = [event.kind for event in islice(watch.events(client, retry=5), 4)]
    assert told == ["lost", "back", "lost", "back"]
    assert [call.args for call in sleep.call_args_list] == [(5,), (10,), (5,)]


def test_a_router_that_cant_be_reached_at_first() -> None:
    """The device list is read when events() is called, so the error comes at once."""
    client = _router(devices=[requests.ConnectionError("unreachable")])
    with pytest.raises(requests.ConnectionError):
        watch.events(client)


def test_it_only_reads() -> None:
    """Every call is a method that only reads, with arguments it takes."""
    client = _router(_answer(), _http_error(500), _answer(_changed(PRINTER, Active="0")))
    client.events.open_channel.side_effect = [_answer(), _answer()]
    _told(client, 1)
    router = InternetBoxClient(hostname="internetbox.example")
    calls = [(*name.split("."), args) for name, args, _ in client.method_calls]
    assert {(group, method) for group, method, _ in calls} == {("devices", "get"), ("events", "open_channel"), ("events", "poll")}
    for group, method, args in calls:
        function = getattr(type(getattr(router, group)), method)
        assert action(function) == "read", f"{group}.{method}"
        inspect.signature(function).bind(None, *args)


# ── Event ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "event,line",
    [
        (
            Event("joined", device=PHONE, name="Anna's phone", where="Wi-Fi 5GHz", ip="192.168.1.23"),
            "Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        ),
        (Event("joined", device=PHONE, name="Anna's phone"), "Anna's phone joined (AA:BB:CC:DD:EE:01)"),
        (Event("joined", device=PHONE), "A device joined (AA:BB:CC:DD:EE:01)"),
        (Event("left", device=PHONE, name="Anna's phone", where="Wi-Fi 5GHz"), "Anna's phone left (AA:BB:CC:DD:EE:01)"),
        (Event("new", device=NEW, name="Device-112", where="ETH4"), "New device: Device-112 joined on ETH4 (AA:BB:CC:DD:EE:04)"),
        (
            Event("renamed", device=PRINTER, name="office printer", old_name="printer"),
            "printer is now called office printer (AA:BB:CC:DD:EE:03)",
        ),
        (
            Event("removed", device=PRINTER, name="printer", ip="192.168.1.40"),
            "printer was removed from the device list (AA:BB:CC:DD:EE:03, 192.168.1.40)",
        ),
        (Event("lost", reason="HTTP error"), "Lost the router: HTTP error. Trying again until it answers."),
        (Event("lost", reason="can't connect"), "Lost the router: can't connect. Trying again until it answers."),
        (Event("back"), "The router answers again."),
    ],
)
def test_describe(event: Event, line: str) -> None:
    assert event.describe() == str(event) == line


def test_to_dict() -> None:
    time = datetime.fromisoformat("2026-12-11T17:10:51.123456+01:00")
    event = Event("joined", time=time, device=PHONE, name="Anna's phone", where="Wi-Fi 5GHz", ip="192.168.1.23")
    assert event.to_dict() == {
        "time": "2026-12-11T17:10:51+01:00",
        "kind": "joined",
        "device": PHONE,
        "name": "Anna's phone",
        "where": "Wi-Fi 5GHz",
        "ip": "192.168.1.23",
    }
    assert Event("back", time=time).to_dict() == {"time": "2026-12-11T17:10:51+01:00", "kind": "back"}


def test_events_are_seen_in_local_time() -> None:
    assert Event("back").time.utcoffset() is not None
