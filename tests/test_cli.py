"""Tests for the auto-generated CLI: argument types, parsing and error messages."""

from __future__ import annotations

import inspect
import json
import operator
import os
import re
import socket
import sys
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from typing import Any, Literal
from unittest.mock import MagicMock, patch

import pytest
import requests
from typer.testing import CliRunner

from internetbox_client import InternetBoxClient, LoginBlockedError, LoginRefusedError, cli
from internetbox_client.utils.labels import action

runner = CliRunner()

_COMMANDS = [
    ("wifi", "set_enabled"),
    ("wifi", "set_guest_enabled"),
    ("wifi", "set_band_enabled"),
    ("wifi", "set_wps_enabled"),
    ("wifi", "set_network"),
    ("wifi", "set_guest_network"),
    ("mst", "set"),
    ("firewall", "set_port_forwarding"),
    ("scheduler", "set_device_schedule"),
    ("nmc", "reboot"),
    ("nmc", "restore"),
    ("voice", "clear_call_list"),
    ("dns", "set_device_servers"),
    ("wifi", "set_channel"),
    ("wifi", "search_channel"),
    ("scheduler", "set_wifi_schedule"),
    ("scheduler", "enable_wifi_schedule"),
    ("firewall", "set_custom_rule"),
    ("firewall", "set_custom_policy"),
    ("wireguard", "set_server_enabled"),
    ("wifi", "set_steering_enabled"),
    ("wifi", "set_standard"),
    ("wifi", "set_device_steering"),
    ("dns", "set_upstream_servers"),
    ("firewall", "delete_all_port_forwarding"),
    ("devices", "reset_traffic_counters"),
    ("wireguard", "set_enabled"),
    ("scheduler", "override_device_schedule"),
    ("dhcp", "add_static_lease"),
    ("wifi", "radio"),
    ("wifi", "power"),
    ("debug", "save_log_file"),
]


@pytest.fixture()
def client() -> MagicMock:
    """Patch the CLI's client factory with a mock whose methods all return a JSON string."""
    mock = MagicMock()
    mock.configure_mock(**{f"{group}.{method}.return_value": '{"status": true}' for group, method in _COMMANDS})
    factory = MagicMock()
    factory.return_value.__enter__.return_value = mock
    with patch.object(cli, "_make_client", factory):
        yield mock


@pytest.mark.parametrize(
    "annotation,expected",
    [
        (str, str),
        (str | None, str),
        (int | None, int),
        (bool, bool),
        (dict, dict),
        (dict | None, dict),
        (dict[str, int], dict),
        (list, list),
        (list[dict], list),
        (Sequence[Mapping[str, Any]], list),
        (Literal["a", "b"] | None, Literal["a", "b"]),
    ],
)
def test_base_type(annotation: object, expected: object) -> None:
    assert cli._base_type(annotation) == expected


@pytest.mark.parametrize(
    "value,annotation,expected",
    [
        ('{"Sat": 240}', dict | None, {"Sat": 240}),
        ('[{"begin": 0}]', list, [{"begin": 0}]),
        ("a, b", list, ["a", "b"]),
        ("5", list, ["5"]),
        ("7", int, 7),
        ("tcp", Literal["tcp", "udp"], "tcp"),
        ("6", Literal[4, 6], 6),
        ("text", str, "text"),
        ("52", int | Literal["auto"], 52),
        ("auto", int | Literal["auto"], "auto"),
        ("auto", int | Literal["auto"] | None, "auto"),
    ],
)
def test_coerce_value(value: str, annotation: object, expected: object) -> None:
    assert cli._coerce_value(value, annotation) == expected


@pytest.mark.parametrize("value", ["Auto", "x", "5.5", ""])
def test_coerce_union_rejects_other_values(value: str) -> None:
    with pytest.raises(ValueError, match=f"Expected a whole number or 'auto', got {value!r}"):
        cli._coerce_value(value, int | Literal["auto"])


def test_union_argument(client: MagicMock) -> None:
    assert runner.invoke(cli.app, ["wifi", "set-channel", "2.4GHz", "auto", "--bandwidth", "20MHz", "--yes"]).exit_code == 0
    client.wifi.set_channel.assert_called_once_with(band="2.4GHz", channel="auto", bandwidth="20MHz")


def test_union_argument_rejects_other_values(client: MagicMock) -> None:
    result = runner.invoke(cli.app, ["wifi", "set-channel", "5GHz", "fast", "--yes"])
    assert result.exit_code == 2
    assert "Expected a whole number or 'auto', got 'fast'" in result.output
    client.wifi.set_channel.assert_not_called()


def test_union_argument_help_shows_values() -> None:
    assert "Channel (a whole number or 'auto')" in runner.invoke(cli.app, ["wifi", "set-channel", "--help"]).output


@pytest.mark.parametrize(
    ("args", "method", "kwargs"),
    [
        (["wifi", "radio", "2.4GHz"], "radio", {"id": "2.4GHz"}),
        (["wifi", "radio", "0"], "radio", {"id": 0}),
        (["wifi", "radio", "rad6g0"], "radio", {"id": "rad6g0"}),
        (["wifi", "power", "6GHz", "auto"], "power", {"id": "6GHz", "power": "auto"}),
    ],
)
def test_radio_by_band_number_or_name(client: MagicMock, args: list[str], method: str, kwargs: dict) -> None:
    assert runner.invoke(cli.app, args).exit_code == 0
    getattr(client.wifi, method).assert_called_once_with(**kwargs)


def test_int_choice_option(client: MagicMock) -> None:
    args = [
        "firewall",
        "set-custom-rule",
        "SSH",
        "22",
        "allow",
        "--ip-version",
        "6",
        "--direction",
        "inbound",
        "--device",
        "02:00:00:00:00:01",
    ]
    assert runner.invoke(cli.app, args).exit_code == 0
    client.firewall.set_custom_rule.assert_called_once_with(
        name="SSH", port="22", action="allow", ip_version=6, direction="inbound", protocol="both", device="02:00:00:00:00:01", enabled=True
    )


@pytest.mark.parametrize("value,expected", [("false", False), ("true", True)])
def test_bool_argument(client: MagicMock, value: str, expected: bool) -> None:
    result = runner.invoke(cli.app, ["wifi", "set-enabled", value, "--yes"])
    assert result.exit_code == 0
    client.wifi.set_enabled.assert_called_once_with(enable=expected)


def test_bool_argument_rejects_other_values(client: MagicMock) -> None:
    assert runner.invoke(cli.app, ["wifi", "set-enabled", "maybe"]).exit_code == 2
    client.wifi.set_enabled.assert_not_called()


def test_bool_argument_help_shows_values() -> None:
    assert "Enable (true or false)" in runner.invoke(cli.app, ["wifi", "set-enabled", "--help"]).output


def test_bool_option_with_true_default_can_be_turned_off(client: MagicMock) -> None:
    result = runner.invoke(cli.app, ["firewall", "set-port-forwarding", "mc", "192.168.1.5", "25565", "--no-enabled"])
    assert result.exit_code == 0
    assert client.firewall.set_port_forwarding.call_args.kwargs["enabled"] is False


def test_bool_option_default(client: MagicMock) -> None:
    runner.invoke(cli.app, ["firewall", "set-port-forwarding", "mc", "192.168.1.5", "25565"])
    assert client.firewall.set_port_forwarding.call_args.kwargs["enabled"] is True


@pytest.mark.parametrize(
    "args,kwargs",
    [
        (["--no-steer"], {"steer": False, "access_point": None}),
        (["--access-point", "router"], {"steer": True, "access_point": "router"}),
        ([], {"steer": True, "access_point": None}),
    ],
)
def test_device_steering_options(client: MagicMock, args: list[str], kwargs: dict) -> None:
    assert runner.invoke(cli.app, ["wifi", "set-device-steering", "aa:bb:cc:dd:ee:ff", *args]).exit_code == 0
    client.wifi.set_device_steering.assert_called_once_with(mac="aa:bb:cc:dd:ee:ff", **kwargs)


@pytest.mark.parametrize(
    "args,kwargs",
    [
        (["allow"], {"access": "allow", "until_next_change": False}),
        (["block", "--until-next-change"], {"access": "block", "until_next_change": True}),
    ],
)
def test_override_device_schedule_options(client: MagicMock, args: list[str], kwargs: dict) -> None:
    assert runner.invoke(cli.app, ["scheduler", "override-device-schedule", "aa:bb:cc:dd:ee:ff", *args]).exit_code == 0
    client.scheduler.override_device_schedule.assert_called_once_with(mac="aa:bb:cc:dd:ee:ff", **kwargs)


def test_guest_pool_option(client: MagicMock) -> None:
    assert runner.invoke(cli.app, ["dhcp", "add-static-lease", "aa:bb:cc:dd:ee:ff", "10.128.0.20", "--pool", "guest"]).exit_code == 0
    client.dhcp.add_static_lease.assert_called_once_with(mac="aa:bb:cc:dd:ee:ff", ip="10.128.0.20", pool="guest")


def test_standard_not_offered_shows_message() -> None:
    """The CLI converts the number; the method refuses it before contacting the router."""
    with patch.object(cli, "_make_client", lambda: InternetBoxClient(hostname="192.0.2.1", ssl_verify=False)):
        result = runner.invoke(cli.app, ["wifi", "set-standard", "5GHz", "8", "--yes"])
    assert result.exit_code == 1
    assert "The 5GHz standard must be one of 7, 6, 5, got 8" in result.output


@pytest.mark.parametrize(("args", "env", "expected"), [(["--timeout", "90"], {}, (5, 90)), ([], {"IB_TIMEOUT": "45"}, (5, 45))])
def test_timeout_option(args: list[str], env: dict[str, str], expected: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IB_TIMEOUT", raising=False)
    made = []
    with patch.object(cli, "_output"), patch("internetbox_client.client.SessionManager") as sm:
        sm.return_value.post.return_value = '{"status": true}'
        result = runner.invoke(cli.app, [*args, "devices", "info"], env=env)
        made.extend(call.kwargs.get("timeout") for call in sm.call_args_list)
    assert result.exit_code == 0, result.output
    assert made == [expected]


def test_timeout_option_refuses_less_than_a_second() -> None:
    result = runner.invoke(cli.app, ["--timeout", "0", "devices", "info"])
    assert result.exit_code == 2
    # Rich colors the error on GitHub Actions, which splits "--timeout" into "-" and "-timeout".
    assert "--timeout" in re.sub(r"\x1b\[[0-9;]*m", "", result.output)


def test_optional_int_and_dict_options(client: MagicMock) -> None:
    args = ["mst", "set", "aa:bb:cc:dd:ee:ff", "--minutes-per-day", "90", "--allowed-time", '{"Sat": 240}']
    assert runner.invoke(cli.app, args).exit_code == 0
    client.mst.set.assert_called_once_with(mac="aa:bb:cc:dd:ee:ff", enable=True, minutes_per_day=90, allowed_time={"Sat": 240})


def test_list_argument_from_json(client: MagicMock) -> None:
    args = ["scheduler", "set-device-schedule", "aa:bb:cc:dd:ee:ff", '[{"begin": "Mon 22:00", "end": "Tue 07:00"}]']
    assert runner.invoke(cli.app, args).exit_code == 0
    assert client.scheduler.set_device_schedule.call_args.kwargs["blocked_periods"] == [{"begin": "Mon 22:00", "end": "Tue 07:00"}]


@pytest.mark.parametrize("value,expected", [("1.1.1.1,9.9.9.9", ["1.1.1.1", "9.9.9.9"]), ("", [])])
def test_list_argument_comma_separated_or_empty(client: MagicMock, value: str, expected: list) -> None:
    assert runner.invoke(cli.app, ["dns", "set-device-servers", value]).exit_code == 0
    client.dns.set_device_servers.assert_called_once_with(servers=expected)


def test_invalid_json_is_a_usage_error(client: MagicMock) -> None:
    result = runner.invoke(cli.app, ["mst", "set", "aa:bb:cc:dd:ee:ff", "--allowed-time", "{bad"])
    assert result.exit_code == 2
    assert "allowed_time" in result.output
    client.mst.set.assert_not_called()


def test_invalid_input_shows_message_instead_of_traceback() -> None:
    """Validation errors raised by resource methods are reported without contacting the router."""
    with patch.object(cli, "_make_client", lambda: InternetBoxClient(hostname="192.0.2.1", ssl_verify=False)):
        result = runner.invoke(cli.app, ["mst", "set", "not-a-mac"])
    assert result.exit_code == 1
    assert "Not a MAC address: 'not-a-mac'" in result.output


def test_missing_file_shows_message_instead_of_traceback(tmp_path) -> None:
    missing = tmp_path / "missing.cfg"
    with patch.object(cli, "_make_client", lambda: InternetBoxClient(hostname="192.0.2.1", ssl_verify=False)):
        result = runner.invoke(cli.app, ["nmc", "restore", str(missing), "--yes"])
    assert result.exit_code == 1
    assert f"No such file or directory: '{missing}'" in result.output


def test_text_is_printed_as_it_is(client: MagicMock) -> None:
    """A backup redirected to a file is the router's file, without an extra newline."""
    client.nmc.backup.return_value = "QUJD\nRUZH\n"
    result = runner.invoke(cli.app, ["nmc", "backup"])
    assert result.exit_code == 0
    assert result.stdout == "QUJD\nRUZH\n"


def test_save_log_file_says_how_to_see_when_its_saved(client: MagicMock) -> None:
    """The output stays JSON: the note goes to stderr."""
    result = runner.invoke(cli.app, ["debug", "save-log-file"])
    assert result.exit_code == 0
    assert result.stdout == '{\n  "status": true\n}\n'
    assert "`ibox debug status` shows" in result.stderr
    assert "--wait 600" in result.stderr
    client.debug.save_log_file.assert_called_once_with(wait=0)
    assert "`ibox debug status`" not in runner.invoke(cli.app, ["wifi", "radio", "0"]).stderr


def test_save_log_file_waits(client: MagicMock) -> None:
    result = runner.invoke(cli.app, ["debug", "save-log-file", "--wait", "600"])
    assert result.exit_code == 0
    assert result.stderr == "The log file is saved.\n"
    client.debug.save_log_file.assert_called_once_with(wait=600)


def test_save_log_file_not_saved_in_time(client: MagicMock) -> None:
    client.debug.save_log_file.side_effect = TimeoutError("The router hadn't saved the log file after 60 seconds")
    result = runner.invoke(cli.app, ["debug", "save-log-file", "--wait", "60"])
    assert result.exit_code == 1
    assert result.stderr == "The router hadn't saved the log file after 60 seconds\n"


def test_router_errors_are_shown(client: MagicMock) -> None:
    """The library adds the router's reasons to the message (see test_api_client)."""
    response = requests.Response()
    response.status_code = 500
    client.firewall.set_port_forwarding.side_effect = requests.HTTPError(
        "500 Server Error: Internal Server Error\nRouter says: Invalid port-range (InternalPort, ExternalPort)", response=response
    )
    result = runner.invoke(cli.app, ["firewall", "set-port-forwarding", "mc", "192.168.1.5", "25565"])
    assert result.exit_code == 1
    assert "The router rejected the request: 500 Server Error" in result.output
    assert "Router says: Invalid port-range (InternalPort, ExternalPort)" in result.output


@pytest.mark.parametrize(
    "error,message",
    [
        (LoginRefusedError(), "refused the login. Check the password (IB_PASSWORD or --password)"),
        (LoginBlockedError(15), "Too many wrong passwords: the router at 192.168.1.1 blocks logins for 15 s. Try again after that."),
    ],
)
def test_login_errors_are_explained(client: MagicMock, error: Exception, message: str) -> None:
    client.wifi.status.side_effect = error
    result = runner.invoke(cli.app, ["-H", "192.168.1.1", "wifi", "status"])
    assert result.exit_code == 1
    assert message in result.output


def test_no_answer_by_name_mentions_ipv6(client: MagicMock) -> None:
    """Through another DNS server, an Internet Box 5 Pro answered at Swisscom's public IPv6 address, but only the login."""
    client.wifi.status.side_effect = requests.exceptions.ReadTimeout()
    result = runner.invoke(cli.app, ["-H", "https://internetbox.swisscom.ch", "wifi", "status"])
    assert result.exit_code == 1
    assert "did not answer in time" in result.output
    assert "over IPv6 only the login worked" in result.output


@pytest.mark.parametrize(("scheme", "hint"), [("", True), ("https://", True), ("http://", False)])
def test_refused_https_suggests_http(scheme: str, hint: bool) -> None:
    """An Internet Box 2 refuses HTTPS: only an address with http:// uses plain HTTP."""
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    result = runner.invoke(cli.app, ["-H", f"{scheme}127.0.0.1:{port}", "-k", "devices", "info"])
    assert result.exit_code == 1
    assert "Could not connect" in result.output
    assert ("give its address with http://" in result.output) is hint


# Commands that ask for confirmation: CLI arguments, the question, and the call they make.
_CONFIRMED = [
    (["nmc", "reboot", "--reason", "maintenance"], "Restart the router?", "nmc.reboot", {"reason": "maintenance"}),
    (["nmc", "restore", "internetbox.cfg"], "Replace all settings with this backup?", "nmc.restore", {"path": "internetbox.cfg"}),
    (["wifi", "set-enabled", "false"], "Turn off all Wi-Fi networks?", "wifi.set_enabled", {"enable": False}),
    (["wifi", "set-guest-enabled", "false"], "Turn off the guest Wi-Fi?", "wifi.set_guest_enabled", {"enable": False, "hours": 0}),
    (
        ["wifi", "set-band-enabled", "6GHz", "false"],
        "Turn off this Wi-Fi band?",
        "wifi.set_band_enabled",
        {"band": "6GHz", "enable": False},
    ),
    (["wifi", "set-wps-enabled", "true"], "Turn WPS on or off?", "wifi.set_wps_enabled", {"enable": True}),
    (
        ["wifi", "set-network", "--ssid", "Home", "--no-visible", "--band", "5GHz"],
        "Change the Wi-Fi settings?",
        "wifi.set_network",
        {"ssid": "Home", "password": None, "visible": False, "band": "5GHz"},
    ),
    # The command's own --password, not the router password option of the same name.
    (
        ["wifi", "set-guest-network", "--password", "Guest-Password-1"],
        "Change the guest Wi-Fi settings?",
        "wifi.set_guest_network",
        {"ssid": None, "password": "Guest-Password-1"},
    ),
    (["voice", "clear-call-list"], "Delete all calls from the call list?", "voice.clear_call_list", {}),
    (
        ["wifi", "set-channel", "5GHz", "52"],
        "Change the Wi-Fi channel?",
        "wifi.set_channel",
        {"band": "5GHz", "channel": 52, "bandwidth": None},
    ),
    (["wifi", "search-channel", "2.4GHz"], "Let the router choose a new Wi-Fi channel now?", "wifi.search_channel", {"band": "2.4GHz"}),
    (
        ["scheduler", "set-wifi-schedule", '[{"begin": "Mon 01:00", "end": "Mon 06:00"}]'],
        "Turn Wi-Fi off on a schedule?",
        "scheduler.set_wifi_schedule",
        {"off_periods": [{"begin": "Mon 01:00", "end": "Mon 06:00"}], "enable": True},
    ),
    (["scheduler", "enable-wifi-schedule"], "Turn on the Wi-Fi schedule?", "scheduler.enable_wifi_schedule", {"enable": True}),
    (
        ["firewall", "set-custom-policy", "block"],
        "Block all outgoing traffic that no custom rule allows?",
        "firewall.set_custom_policy",
        {"action": "block", "ip_version": 4, "direction": "outbound"},
    ),
    (["wireguard", "set-server-enabled", "false"], "Turn off the WireGuard VPN server?", "wireguard.set_server_enabled", {"enable": False}),
    (["wireguard", "set-enabled", "false"], "Turn off WireGuard?", "wireguard.set_enabled", {"enable": False}),
    (["wifi", "set-steering-enabled", "true"], "Turn band steering on?", "wifi.set_steering_enabled", {"enable": True}),
    (["wifi", "set-standard", "5GHz", "6"], "Change the Wi-Fi standard?", "wifi.set_standard", {"band": "5GHz", "standard": 6}),
    (
        ["dns", "set-upstream-servers", "1.1.1.1,9.9.9.9"],
        "Change the DNS servers the router asks?",
        "dns.set_upstream_servers",
        {"servers": ["1.1.1.1", "9.9.9.9"]},
    ),
    (["firewall", "delete-all-port-forwarding"], "Delete all port forwarding rules?", "firewall.delete_all_port_forwarding", {}),
    (
        ["devices", "reset-traffic-counters"],
        "Set every device's traffic counters for the last day, week and month to 0?",
        "devices.reset_traffic_counters",
        {},
    ),
]


@pytest.mark.parametrize("answer", ["n\n", "\n"])
@pytest.mark.parametrize("args,question,method,kwargs", _CONFIRMED)
def test_asks_first(args: list[str], question: str, method: str, kwargs: dict, answer: str) -> None:
    factory = MagicMock()
    with patch.object(cli, "_make_client", factory):
        result = runner.invoke(cli.app, args, input=answer)
    assert result.exit_code == 1
    assert question in result.output
    factory.assert_not_called()  # declined before logging in


@pytest.mark.parametrize("args,question,method,kwargs", _CONFIRMED)
def test_runs_after_confirmation(client: MagicMock, args: list[str], question: str, method: str, kwargs: dict) -> None:
    result = runner.invoke(cli.app, args, input="y\n")
    assert result.exit_code == 0
    operator.attrgetter(method)(client).assert_called_once_with(**kwargs)


@pytest.mark.parametrize("flag", ["--yes", "-y"])
@pytest.mark.parametrize("args,question,method,kwargs", _CONFIRMED)
def test_yes_skips_question(client: MagicMock, args: list[str], question: str, method: str, kwargs: dict, flag: str) -> None:
    result = runner.invoke(cli.app, [*args, flag])
    assert result.exit_code == 0
    assert question not in result.output
    operator.attrgetter(method)(client).assert_called_once_with(**kwargs)


@pytest.mark.parametrize(
    ("args", "method"),
    [
        (["wifi", "set-enabled", "true"], "set_enabled"),
        (["wifi", "set-guest-enabled", "true"], "set_guest_enabled"),
        (["wifi", "set-band-enabled", "5GHz", "true"], "set_band_enabled"),
    ],
)
def test_turning_wifi_on_doesnt_ask(client: MagicMock, args: list[str], method: str) -> None:
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0
    assert "Turn off" not in result.output
    getattr(client.wifi, method).assert_called_once()


@pytest.mark.parametrize(
    "args,method",
    [
        (["scheduler", "set-wifi-schedule", '[{"begin": "Mon 01:00", "end": "Mon 06:00"}]', "--no-enable"], "scheduler.set_wifi_schedule"),
        (["scheduler", "set-wifi-schedule", "[]"], "scheduler.set_wifi_schedule"),
        (["scheduler", "enable-wifi-schedule", "--no-enable"], "scheduler.enable_wifi_schedule"),
        (["firewall", "set-custom-policy", "allow"], "firewall.set_custom_policy"),
        (["firewall", "set-custom-policy", "block", "--ip-version", "6", "--direction", "inbound"], "firewall.set_custom_policy"),
        (["wireguard", "set-server-enabled", "true"], "wireguard.set_server_enabled"),
        (["wireguard", "set-enabled", "true"], "wireguard.set_enabled"),
        (["wifi", "set-steering-enabled", "false"], "wifi.set_steering_enabled"),
    ],
)
def test_harmless_variants_dont_ask(client: MagicMock, args: list[str], method: str) -> None:
    """Wi-Fi stays on, blocking inbound traffic doesn't cut anyone off the internet, the VPN server goes on, and devices
    stay where they are without band steering."""
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0
    assert "?" not in result.output
    operator.attrgetter(method)(client).assert_called_once()


def test_disruptive_commands_ask_first() -> None:
    """Every method labelled disruptive has a confirmation question, at least for its disruptive arguments."""
    client = InternetBoxClient(hostname="192.0.2.1", ssl_verify=False)
    disruptive = {
        (group, name)
        for group, resource in vars(client).items()
        if not group.startswith("_")
        for name, method in inspect.getmembers(resource, inspect.ismethod)
        if action(method) == "disruptive"
    }
    assert disruptive
    assert disruptive <= set(cli._CONFIRM)


# ── Prometheus exporter ───────────────────────────────────────────────


def _export(login_error: Exception | None = None) -> tuple[Any, MagicMock, list[str]]:
    """Run `ibox export` with a fake client, collector and HTTP server. It stops straight away, as after a SIGTERM."""
    client, steps = MagicMock(), []
    client._sm._ensure_authenticated.side_effect = login_error or (lambda: steps.append("login"))
    with (
        patch.object(cli, "_make_client", return_value=client),
        patch("internetbox_client.exporter.InternetBoxCollector") as collector,
        patch("internetbox_client.metrics.register_metrics"),
        patch("prometheus_client.REGISTRY"),
        patch("prometheus_client.start_http_server", side_effect=lambda port: steps.append(f"listen on {port}")),
        patch("signal.signal", side_effect=lambda sig, handler: handler(sig, None)),
    ):
        collector.return_value.start.side_effect = lambda: steps.append("collect")
        result = runner.invoke(cli.app, ["-p", "secret", "export"])
    return result, client, steps


def test_export_needs_the_password() -> None:
    result = runner.invoke(cli.app, ["export"], env={"IB_PASSWORD": ""})
    assert result.exit_code == 1
    assert "The exporter needs the router password" in result.output


def test_export_logs_in_before_collecting() -> None:
    result, client, steps = _export()
    assert result.exit_code == 0, result.output
    assert steps == ["login", "collect", "listen on 9101"]
    assert client._sm.application_name == "prometheus-exporter"
    client.close.assert_called_once()


def test_export_stops_when_the_router_refuses_the_login() -> None:
    result, _, steps = _export(LoginRefusedError())
    assert result.exit_code == 1
    assert "refused the login. Check the password (IB_PASSWORD or --password)" in result.output
    assert steps == []


def test_export_stops_while_logins_are_blocked() -> None:
    result, _, steps = _export(LoginBlockedError(15))
    assert result.exit_code == 1
    assert "Too many wrong passwords: the router at https://internetbox.swisscom.ch blocks logins for 15 s." in result.output
    assert steps == []


def test_export_starts_while_the_router_is_unreachable() -> None:
    result, _, steps = _export(requests.ConnectionError("no route to host"))
    assert result.exit_code == 0, result.output
    assert "Could not log in to the router yet, trying again every 30s: no route to host" in result.output
    assert steps == ["collect", "listen on 9101"]


# ── MCP server and its metrics collector ──────────────────────────────


def test_mcp_needs_the_password() -> None:
    result = runner.invoke(cli.app, ["mcp"], env={"IB_PASSWORD": ""})
    assert result.exit_code == 1
    assert "The MCP server needs the router password" in result.output


def test_mcp_checks_the_metrics_url() -> None:
    result = runner.invoke(cli.app, ["-p", "secret", "mcp", "--metrics-url", "ftp://127.0.0.1"])
    assert result.exit_code == 1
    assert "The metrics URL must look like http://127.0.0.1:9102" in result.output


def test_mcp_without_the_extra() -> None:
    missing = {name: None for name in sys.modules if name == "mcp" or name.startswith("mcp.")}
    with patch.dict(sys.modules, missing):
        sys.modules.pop("internetbox_client.mcp_server.server", None)
        result = runner.invoke(cli.app, ["-p", "secret", "mcp"])
    assert result.exit_code == 1
    assert 'pip install "pyinternetbox[mcp]"' in result.output


def test_mcp_runs_the_server() -> None:
    from internetbox_client.mcp_server.metrics import MetricsSender
    from internetbox_client.mcp_server.server import Options

    client = MagicMock()
    with (
        patch.object(cli, "_make_client", return_value=client),
        patch("internetbox_client.mcp_server.server.build_server") as build_server,
        patch.object(MetricsSender, "close") as close_sender,
    ):
        result = runner.invoke(cli.app, ["-p", "secret", "mcp", "--allow-disruptive", "--metrics-url", "http://127.0.0.1:9"])
    assert result.exit_code == 0, result.output
    assert result.output == ""  # stdout carries the MCP messages
    built_client, options, sender = build_server.call_args[0]
    assert built_client is client
    assert options == Options(allow_writes=False, allow_disruptive=True, show_secrets=False)
    assert isinstance(sender, MetricsSender)
    build_server.return_value.run.assert_called_once_with("stdio")
    assert client._sm.application_name == "pyinternetbox-mcp"
    close_sender.assert_called_once()
    client.close.assert_called_once()


def test_mcp_exporter() -> None:
    with patch("internetbox_client.mcp_server.exporter.make_server") as make_server:
        make_server.return_value.serve_forever.side_effect = KeyboardInterrupt
        result = runner.invoke(cli.app, ["mcp-exporter", "--port", "9999"])
    assert result.exit_code == 0
    make_server.assert_called_once_with("127.0.0.1", 9999)
    assert "listening on http://127.0.0.1:9999" in result.output
    make_server.return_value.server_close.assert_called_once()


def test_mcp_exporter_port_in_use() -> None:
    with patch("internetbox_client.mcp_server.exporter.make_server", side_effect=OSError("Address already in use")):
        result = runner.invoke(cli.app, ["mcp-exporter"])
    assert result.exit_code == 1
    assert "Could not listen on 127.0.0.1:9102: Address already in use" in result.output


# ── Snapshots ─────────────────────────────────────────────────────────


def _taken(**fields: Any) -> dict[str, Any]:
    """A snapshot, as snapshot.take() makes it."""
    taken = {
        "format": 1,
        "taken": "2026-12-11T16:00:00+01:00",
        "pyinternetbox": "0.12.0",
        "router": {"model": "IB5-P-00", "firmware": "15.21.34"},
        "secrets_shown": False,
        "parts": ["wifi.radios", "led.status_brightness", "wireguard.enabled"],
        "unavailable": {},
        "settings": {"wifi": {"radios": {"5GHz": {"power": 25}}}, "led": {"status_brightness": 50}, "wireguard": {"enabled": True}},
    }
    return taken | fields


def _saved(path, **fields: Any) -> str:
    path.write_text(json.dumps(_taken(**fields)))
    return str(path)


def test_snapshot_saves_a_file_only_the_user_can_read(client: MagicMock, tmp_path) -> None:
    path = tmp_path / "before.json"
    unavailable = {"wireguard.enabled": "not on this router (404)", "led.status_brightness": "not on this router (404)"}
    with patch("internetbox_client.snapshot.take", return_value=_taken(unavailable=unavailable)) as take:
        result = runner.invoke(cli.app, ["snapshot", str(path)])
    assert result.exit_code == 0, result.output
    take.assert_called_once_with(client, show_secrets=False)
    assert json.loads(path.read_text()) == _taken(unavailable=unavailable)
    if sys.platform != "win32":
        assert os.stat(path).st_mode & 0o777 == 0o600
    assert result.stdout == ""
    assert result.stderr == (
        f"Saved the IB5-P-00's settings to {path}. `ibox diff {path}` shows what changes.\n"
        "Left out, not on this router (404): wireguard.enabled, led.status_brightness\n"
    )


def test_snapshot_prints_it_without_a_file(client: MagicMock) -> None:
    with patch("internetbox_client.snapshot.take", return_value=_taken(secrets_shown=True)) as take:
        result = runner.invoke(cli.app, ["snapshot", "--show-secrets"])
    assert result.exit_code == 0, result.output
    take.assert_called_once_with(client, show_secrets=True)
    assert json.loads(result.stdout) == _taken(secrets_shown=True)
    assert result.stderr == ""


def test_diff_two_snapshots(tmp_path) -> None:
    old = _saved(tmp_path / "old.json")
    settings = {"wifi": {"radios": {"5GHz": {"power": "auto"}}}, "led": {"status_brightness": 50}, "wireguard": {"enabled": False}}
    new = _saved(tmp_path / "new.json", settings=settings, taken="2026-12-12T09:00:00+01:00")
    result = runner.invoke(cli.app, ["diff", old, new])
    assert result.exit_code == 0, result.output
    assert result.stdout == '~ wifi.radios["5GHz"].power: 25 -> "auto"\n~ wireguard.enabled: true -> false\n'
    assert result.stderr == "2 changes between 2026-12-11T16:00:00+01:00 and 2026-12-12T09:00:00+01:00.\n"
    result = runner.invoke(cli.app, ["diff", old, new, "--json"])
    assert json.loads(result.stdout) == [
        {"kind": "changed", "path": ["wifi", "radios", "5GHz", "power"], "old": 25, "new": "auto"},
        {"kind": "changed", "path": ["wireguard", "enabled"], "old": True, "new": False},
    ]


def test_diff_with_the_router_now(client: MagicMock, tmp_path) -> None:
    """The router's settings are read with or without secrets, like the snapshot's."""
    old = _saved(tmp_path / "old.json", secrets_shown=True)
    now = _taken(settings={**_taken()["settings"], "led": {"status_brightness": 100}}, secrets_shown=True)
    with patch("internetbox_client.snapshot.take", return_value=now) as take:
        result = runner.invoke(cli.app, ["diff", old])
    assert result.exit_code == 0, result.output
    take.assert_called_once_with(client, show_secrets=True)
    assert result.stdout == "~ led.status_brightness: 50 -> 100\n"
    assert result.stderr == "1 change since 2026-12-11T16:00:00+01:00.\n"


def test_diff_says_what_it_couldnt_compare(tmp_path) -> None:
    old = _saved(tmp_path / "old.json", unavailable={"wireguard.enabled": "the router answered 500: ..."})
    new = _saved(tmp_path / "new.json", router={"model": "IB5-P-00", "firmware": "15.22.10"})
    result = runner.invoke(cli.app, ["diff", old, new])
    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        "The firmware changed: 15.21.34 -> 15.22.10.",
        "Not compared, as only one snapshot has them: wireguard.enabled",
        "No changes between 2026-12-11T16:00:00+01:00 and 2026-12-11T16:00:00+01:00.",
    ]
    other = _saved(tmp_path / "other.json", router={"model": "IB4-00", "firmware": "15.21.36"})
    assert (
        runner.invoke(cli.app, ["diff", old, other]).stderr.splitlines()[0] == "The snapshots are of different models: IB5-P-00 and IB4-00."
    )


def test_diff_shows_secrets_only_when_asked(tmp_path) -> None:
    settings = {**_taken()["settings"], "wifi": {"networks": {"Wi-Fi 5GHz": {"password": "old-password"}}}}
    old = _saved(tmp_path / "old.json", settings=settings, secrets_shown=True, parts=["wifi"])
    settings["wifi"]["networks"]["Wi-Fi 5GHz"]["password"] = "new-password"
    new = _saved(tmp_path / "new.json", settings=settings, secrets_shown=True, parts=["wifi"])
    assert runner.invoke(cli.app, ["diff", old, new]).stdout == '~ wifi.networks["Wi-Fi 5GHz"].password: "<hidden>" -> "<hidden>"\n'
    shown = runner.invoke(cli.app, ["diff", old, new, "--show-secrets"]).stdout
    assert shown == '~ wifi.networks["Wi-Fi 5GHz"].password: "old-password" -> "new-password"\n'


def test_diff_with_a_file_that_isnt_a_snapshot(tmp_path) -> None:
    other = tmp_path / "internetbox.cfg"
    other.write_text("<config/>")
    result = runner.invoke(cli.app, ["diff", str(other)])
    assert result.exit_code == 1
    assert result.stderr == f"{other} isn't a snapshot of a router's settings, as `ibox snapshot` saves them.\n"
    result = runner.invoke(cli.app, ["diff", str(tmp_path / "missing.json")])
    assert result.exit_code == 1
    assert "No such file or directory" in result.stderr


# ── Watch ─────────────────────────────────────────────────────────────


def _watched(*events: Any) -> Iterator[Any]:
    """The events, then Ctrl-C."""
    yield from events
    raise KeyboardInterrupt


def test_watch_shows_the_events_until_ctrl_c() -> None:
    from internetbox_client.watch import Event

    time = datetime.fromisoformat("2026-12-11T17:10:51+01:00")
    events = [
        Event("joined", time=time, device="AA:BB:CC:DD:EE:01", name="Anna's phone", where="Wi-Fi 5GHz", ip="192.168.1.23"),
        Event("lost", time=time, reason="can't connect"),
    ]
    with patch.object(cli, "_make_client") as factory, patch("internetbox_client.watch.events", return_value=_watched(*events)) as watched:
        result = runner.invoke(cli.app, ["watch"])
    assert result.exit_code == 0, result.output
    factory.assert_called_once_with(application_name="pyinternetbox-watch")
    watched.assert_called_once_with(factory.return_value.__enter__.return_value)
    assert result.stdout.splitlines() == [
        "2026-12-11 17:10:51  Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)",
        "2026-12-11 17:10:51  Lost the router: can't connect. Trying again until it answers.",
    ]
    assert result.stderr == "Watching the router's devices. Ctrl-C stops.\n"
    factory.return_value.__exit__.assert_called_once()


def test_watch_as_json(client: MagicMock) -> None:
    from internetbox_client.watch import Event

    time = datetime.fromisoformat("2026-12-11T17:10:51+01:00")
    with patch(
        "internetbox_client.watch.events", return_value=_watched(Event("left", time=time, device="AA:BB:CC:DD:EE:01", name="Zürich"))
    ):
        result = runner.invoke(cli.app, ["watch", "--json"])
    assert result.exit_code == 0, result.output
    assert result.stdout == '{"time": "2026-12-11T17:10:51+01:00", "kind": "left", "device": "AA:BB:CC:DD:EE:01", "name": "Zürich"}\n'


def test_watch_without_the_router(client: MagicMock) -> None:
    with patch("internetbox_client.watch.events", side_effect=requests.ConnectionError("unreachable")):
        result = runner.invoke(cli.app, ["--host", "192.168.1.1", "watch"])
    assert result.exit_code == 1
    assert result.stderr.startswith("Could not connect to 192.168.1.1: unreachable")
