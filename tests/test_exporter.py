"""Tests for the Prometheus exporter collector."""

from __future__ import annotations

import json
import operator
from collections.abc import Callable
from unittest.mock import MagicMock

import pytest
import requests
from prometheus_client import CollectorRegistry, generate_latest

from internetbox_client.exporter import InternetBoxCollector
from internetbox_client.metrics import register_metrics


def _metrics_text(collector: InternetBoxCollector) -> str:
    registry = CollectorRegistry()
    registry.register(collector)
    return generate_latest(registry).decode()


class TestInternetBoxCollector:
    def test_gauge_output(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        col.update_gauge("test_temp_celsius", 42, labels={"sensor": "cpu"}, description="Temp")
        text = _metrics_text(col)
        assert "# TYPE test_temp_celsius gauge" in text
        assert 'test_temp_celsius{sensor="cpu"} 42.0' in text

    def test_counter_output(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        col.update_counter("test_rx_bytes", 1234, labels={"interface": "veip0"}, description="Bytes")
        text = _metrics_text(col)
        assert "# TYPE test_rx_bytes_total counter" in text
        assert 'test_rx_bytes_total{interface="veip0"} 1234.0' in text

    def test_stale_samples_pruned_after_successful_callback(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        devices = ["phone", "laptop"]

        @col.register_collector
        def collect(c: InternetBoxCollector) -> None:
            for name in devices:
                c.update_gauge("test_device_up", 1, labels={"Name": name})

        col._run_callbacks()
        assert 'Name="laptop"' in _metrics_text(col)

        devices.remove("laptop")
        col._run_callbacks()
        text = _metrics_text(col)
        assert 'Name="phone"' in text
        assert 'Name="laptop"' not in text

    def test_samples_kept_when_callback_fails(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        fail = False

        @col.register_collector
        def collect(c: InternetBoxCollector) -> None:
            if fail:
                raise RuntimeError("router unreachable")
            c.update_gauge("test_device_up", 1, labels={"Name": "phone"})

        col._run_callbacks()
        fail = True
        col._run_callbacks()
        assert 'Name="phone"' in _metrics_text(col)

    def test_other_callbacks_not_pruned(self) -> None:
        col = InternetBoxCollector(client=MagicMock())

        @col.register_collector
        def first(c: InternetBoxCollector) -> None:
            c.update_gauge("test_a", 1)

        @col.register_collector
        def second(c: InternetBoxCollector) -> None:
            c.update_gauge("test_b", 2)

        col._run_callbacks()
        text = _metrics_text(col)
        assert "test_a 1.0" in text
        assert "test_b 2.0" in text

    def test_samples_set_outside_callbacks_never_pruned(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        col.update_gauge("test_static", 7)
        col._run_callbacks()
        col._run_callbacks()
        assert "test_static 7.0" in _metrics_text(col)

    def test_collector_health(self) -> None:
        """Each collector's last run, by its name without "collect_", e.g. a failure that left its metrics as they were."""
        col = InternetBoxCollector(client=MagicMock())
        fail = False

        @col.register_collector
        def collect_wifi(c: InternetBoxCollector) -> None:
            if fail:
                raise RuntimeError("router unreachable")
            c.update_gauge("test_wifi_up", 1)

        @col.register_collector
        def other(c: InternetBoxCollector) -> None:
            c.update_gauge("test_other", 1)

        col._run_callbacks()
        text = _metrics_text(col)
        assert "# TYPE internetbox_exporter_collector_success gauge" in text
        assert 'internetbox_exporter_collector_success{collector="wifi"} 1.0' in text
        assert 'internetbox_exporter_collector_success{collector="other"} 1.0' in text
        assert 'internetbox_exporter_collector_duration_seconds{collector="wifi"}' in text

        fail = True
        col._run_callbacks()
        text = _metrics_text(col)
        assert 'internetbox_exporter_collector_success{collector="wifi"} 0.0' in text
        assert 'internetbox_exporter_collector_success{collector="other"} 1.0' in text
        assert "test_wifi_up 1.0" in text

    def test_collector_health_has_the_default_labels(self) -> None:
        col = InternetBoxCollector(client=MagicMock())
        col.default_labels = {"internetbox_model": "IB4-00"}
        col.register_collector(lambda c: None)
        col._run_callbacks()
        assert 'internetbox_exporter_collector_success{collector="<lambda>",internetbox_model="IB4-00"} 1.0' in _metrics_text(col)


# Shape of DNS/Server:getMetrics on an Internet Box 4, with a second DNS server added.
_DNS_METRICS = {
    "dns_cache_inserted": 0,
    "dns_cache_live_freed": 0,
    "dns_queries_forwarded": 1484,
    "dns_auth_answered": 0,
    "dns_local_answered": 134574,
    "fallback": 0,
    "192.168.0.53": {"dns_queries_sent": 1484, "dns_queries_failed_or_retried": 2, "dns_queries_failed": 0, "dns_queries_retried": 2},
    "9.9.9.9": {"dns_queries_sent": 10, "dns_queries_failed_or_retried": 1, "dns_queries_failed": 1, "dns_queries_retried": 0},
}


class TestDnsQueryMetrics:
    @staticmethod
    def _collect(status: dict) -> str:
        client = MagicMock()
        client.devices.get.return_value = json.dumps({"status": []})
        client.dns.metrics.return_value = json.dumps({"status": status})
        col = InternetBoxCollector(client=client)
        register_metrics(col, client)
        col._callbacks = [cb for cb in col._callbacks if cb.__name__ == "collect_dns_queries"]
        col._run_callbacks()
        return _metrics_text(col)

    def test_totals_are_counters(self) -> None:
        text = self._collect(_DNS_METRICS)
        assert "# TYPE internetbox_dns_local_answered_total counter" in text
        assert "internetbox_dns_local_answered_total 134574.0" in text
        assert "internetbox_dns_queries_forwarded_total 1484.0" in text
        assert "internetbox_dns_cache_inserted_total 0.0" in text
        assert "internetbox_dns_cache_live_freed_total 0.0" in text

    def test_per_server_counters(self) -> None:
        text = self._collect(_DNS_METRICS)
        assert 'internetbox_dns_queries_sent_total{server="192.168.0.53"} 1484.0' in text
        assert 'internetbox_dns_queries_retried_total{server="192.168.0.53"} 2.0' in text
        assert 'internetbox_dns_queries_sent_total{server="9.9.9.9"} 10.0' in text
        assert 'internetbox_dns_queries_failed_total{server="9.9.9.9"} 1.0' in text

    def test_unclear_and_combined_counts_not_exported(self) -> None:
        text = self._collect(_DNS_METRICS)
        assert "auth_answered" not in text
        assert "fallback" not in text
        assert "failed_or_retried" not in text

    def test_missing_counts_skipped(self) -> None:
        text = self._collect({"dns_queries_forwarded": 5})
        assert "internetbox_dns_queries_forwarded_total 5.0" in text
        assert "internetbox_dns_local_answered" not in text
        assert "internetbox_dns_queries_sent" not in text


def test_boots_are_a_counter() -> None:
    client = MagicMock()
    client.devices.get.return_value = json.dumps({"status": []})
    # Shape of NMC/Reboot:get on an Internet Box 4.
    client.nmc.reboot_info.return_value = json.dumps(
        {"status": {"Flush": False, "BootCounter": 33, "WatchdogRebootCounter": 20, "RebootSinceLastUpgrade": 1}}
    )
    col = InternetBoxCollector(client=client)
    register_metrics(col, client)
    col._callbacks = [cb for cb in col._callbacks if cb.__name__ == "collect_boots"]
    col._run_callbacks()
    text = _metrics_text(col)
    assert "# TYPE internetbox_boots_total counter" in text
    assert "internetbox_boots_total 33.0" in text


def _timer_ran_out() -> requests.HTTPError:
    response = requests.Response()
    response.status_code = 500
    # NMC/WlanTimer:getActivationTimer on an Internet Box 4, a day after the guest Wi-Fi's timer had run out.
    response._content = b'{"status": null, "errors": [{"error": 1245187, "description": "Time left is not valid (<0)", "info": ""}]}'
    return requests.HTTPError("500 Server Error", response=response)


class TestGuestWifiMetrics:
    @staticmethod
    def _collect(enabled: bool, timer: object) -> str:
        client = MagicMock()
        client.devices.get.return_value = json.dumps({"status": []})
        # ActivationTimeout is a Unix time, and stays after the guest Wi-Fi is turned off.
        client.wifi.guest.return_value = json.dumps({"status": None, "data": {"Enable": enabled, "ActivationTimeout": 1796179303}})
        if isinstance(timer, Exception):
            client.wifi.activation_timer.side_effect = timer
        else:
            client.wifi.activation_timer.return_value = json.dumps({"status": timer})
        col = InternetBoxCollector(client=client)
        register_metrics(col, client)
        col._callbacks = [cb for cb in col._callbacks if cb.__name__ == "collect_wifi_guest"]
        col._run_callbacks()
        return _metrics_text(col)

    @pytest.mark.parametrize(
        "enabled,timer,seconds",
        [
            (True, 10740, 10740),
            (True, 0, 0),  # stays on
            (True, _timer_ran_out(), 0),
            (False, 10740, 0),  # the timer also counts down while the guest Wi-Fi is off
        ],
    )
    def test_seconds_left(self, enabled: bool, timer: object, seconds: int) -> None:
        text = self._collect(enabled, timer)
        assert f"internetbox_wifi_guest_enabled {float(enabled)}" in text
        assert f"internetbox_wifi_guest_turns_off_in_seconds {float(seconds)}" in text

    def test_other_errors_skip_the_metrics(self) -> None:
        response = requests.Response()
        response.status_code = 500
        assert "internetbox_wifi_guest_turns_off_in_seconds" not in self._collect(True, requests.HTTPError(response=response))


def _client() -> MagicMock:
    client = MagicMock()
    client.devices.get.return_value = json.dumps({"status": []})
    return client


def _collector(client: MagicMock, *names: str) -> InternetBoxCollector:
    """A collector with only the named callbacks of register_metrics."""
    col = InternetBoxCollector(client=client)
    register_metrics(col, client)
    col._callbacks = [cb for cb in col._callbacks if cb.__name__ in names]
    assert len(col._callbacks) == len(names)
    return col


def _samples(col: InternetBoxCollector) -> dict[str, float]:
    """The samples by name and labels, e.g. {'internetbox_devices_connected{interface="wl0"}': 2.0}. Leaves out the
    exporter's own metrics about its collectors."""
    lines = [
        line.rsplit(" ", 1) for line in _metrics_text(col).splitlines() if line and not line.startswith(("#", "internetbox_exporter_"))
    ]
    return {sample: float(value) for sample, value in lines}


def _device(key: str, name: str, tags: str, active: bool, interface: str = "", **fields: object) -> dict:
    return {"Key": key, "Name": name, "Tags": tags, "Active": active, "InterfaceName": interface, **fields}


class TestDeviceMetrics:
    # Shapes of the devices.get() entries on an Internet Box 4: home network devices, and the router's interfaces and
    # phone accounts, which the list also has.
    DEVICES = [
        _device("AA:AA:AA:AA:AA:01", "laptop", "lan edev mac physical eth ipv4 ipv6 events", True, "ETH4"),
        _device(
            "AA:AA:AA:AA:AA:02",
            "phone",
            "lan edev mac physical wifi ipv4 ipv6 events",
            True,
            "wl0",
            SignalStrength=-54,
            LastDataDownlinkRate=1134230,
            LastDataUplinkRate=1080880,
            OperatingFrequencyBand="5GHz",
            OperatingStandard="ax",
        ),
        _device("AA:AA:AA:AA:AA:03", "tablet", "lan edev mac physical wifi", False, "wl0"),
        _device("AA:AA:AA:AA:AA:04", "old", "lan edev mac physical", False),
        _device("AA:AA:AA:AA:AA:05", "guest-phone", "lan edev mac physical wifi", False, "wlguest2"),
        _device("ETH0", "ETH0", "eth interface lan self", True),
        _device("Account1", "Account1", "voice", False),
    ]

    def _collect(self) -> dict[str, float]:
        client = _client()
        client.devices.get.return_value = json.dumps({"status": self.DEVICES})
        col = _collector(client, "collect_devices")
        col._run_callbacks()
        return _samples(col)

    def test_active(self) -> None:
        active = {k: v for k, v in self._collect().items() if k.startswith("internetbox_device_active{")}
        assert active == {
            'internetbox_device_active{Key="AA:AA:AA:AA:AA:01",Name="laptop"}': 1.0,
            'internetbox_device_active{Key="AA:AA:AA:AA:AA:02",Name="phone"}': 1.0,
            'internetbox_device_active{Key="AA:AA:AA:AA:AA:03",Name="tablet"}': 0.0,
            'internetbox_device_active{Key="AA:AA:AA:AA:AA:04",Name="old"}': 0.0,
            'internetbox_device_active{Key="AA:AA:AA:AA:AA:05",Name="guest-phone"}': 0.0,
        }

    def test_connected_per_interface(self) -> None:
        """Interfaces only devices that left last used show 0. Devices without an interface aren't counted."""
        connected = {k: v for k, v in self._collect().items() if k.startswith("internetbox_devices_connected")}
        assert connected == {
            'internetbox_devices_connected{interface="ETH4"}': 1.0,
            'internetbox_devices_connected{interface="wl0"}': 1.0,
            'internetbox_devices_connected{interface="wlguest2"}': 0.0,
        }

    def test_wifi_link_rates(self) -> None:
        samples = self._collect()
        labels = 'Key="AA:AA:AA:AA:AA:02",Name="phone",band="5GHz",standard="ax"'
        assert samples[f"internetbox_device_wifi_downlink_rate_kbps{{{labels}}}"] == 1134230
        assert samples[f"internetbox_device_wifi_uplink_rate_kbps{{{labels}}}"] == 1080880
        assert sum(1 for k in samples if k.startswith("internetbox_device_wifi_downlink_rate_kbps")) == 1


def test_temperatures_below_absolute_zero_are_left_out() -> None:
    client = _client()
    # Shape of Temperature/Sensor:get on an Internet Box 5 Pro with its 2.4 GHz radio off, shortened.
    client.temperature.sensor.return_value = json.dumps(
        {
            "status": {
                "cpu": {"Enable": True, "Status": "Enabled", "Value": 50},
                "rad2g0": {"Enable": True, "Status": "Enabled", "Value": -274},
                "rad6g0": {"Enable": True, "Status": "Enabled", "Value": 53},
            }
        }
    )
    col = _collector(client, "collect_temperature")
    col._run_callbacks()
    assert _samples(col) == {
        'internetbox_temperature_celsius{sensor="cpu",status="Enabled"}': 50,
        'internetbox_temperature_celsius{sensor="rad6g0",status="Enabled"}': 53,
    }


@pytest.mark.parametrize(("status", "active"), [("Mitigation", 1), ("Monitoring", 0), ("Disabled", 0)])
def test_thermal_mitigation(status: str, active: int) -> None:
    """On only for "Mitigation": an Internet Box 5 Pro answers "Monitoring" all the time, an Internet Box 4 "Disabled"."""
    client = _client()
    client.mitigation.status.return_value = json.dumps({"status": {"Status": status}})
    col = _collector(client, "collect_thermal_mitigation")
    col._run_callbacks()
    assert _samples(col) == {"internetbox_thermal_mitigation_active": active}


def test_uptime() -> None:
    client = _client()
    client.devices.info.return_value = json.dumps({"status": {"Manufacturer": "Arcadyan", "UpTime": 220096, "NumberOfReboots": 1}})
    col = _collector(client, "collect_uptime")
    col._run_callbacks()
    assert _samples(col)["internetbox_uptime_seconds"] == 220096


def test_memory_in_bytes() -> None:
    """The router counts in KiB."""
    client = _client()
    # Shape of DeviceInfo/MemoryStatus:get on an Internet Box 4.
    client.devices.memory_status.return_value = json.dumps(
        {"status": {"Total": 1001700, "Free": 498224, "Buffered": 39288, "Cached": 114264}}
    )
    col = _collector(client, "collect_memory")
    col._run_callbacks()
    assert _samples(col) == {
        "internetbox_memory_total_bytes": 1001700 * 1024,
        "internetbox_memory_free_bytes": 498224 * 1024,
        "internetbox_memory_buffered_bytes": 39288 * 1024,
        "internetbox_memory_cached_bytes": 114264 * 1024,
    }


# Shape of NMC:getWANStatus's data with details on an Internet Box 4.
_WAN = {"LinkType": "gpon", "LinkState": "up", "Protocol": "dhcp", "ConnectionState": "Bound", "IPAddress": "203.0.113.7"}


class TestWanConnected:
    @pytest.mark.parametrize(
        "changes,connected",
        [
            ({}, 1),
            ({"ConnectionState": "Renewing"}, 1),  # a DHCP lease being renewed, like the web UI
            ({"ConnectionState": "Renewing", "Protocol": "ppp"}, 0),
            ({"ConnectionState": "Connected", "Protocol": "ppp"}, 1),
            ({"ConnectionState": "Idle"}, 0),
            ({"LinkState": "down"}, 0),
            ({"IPAddress": "0.0.0.0"}, 0),
        ],
    )
    def test_like_the_web_ui(self, changes: dict, connected: int) -> None:
        client = _client()
        client.nmc.wan_status.return_value = json.dumps({"status": True, "data": {**_WAN, **changes}})
        col = _collector(client, "collect_wan_status")
        col._run_callbacks()
        protocol = changes.get("Protocol", "dhcp")
        assert _samples(col) == {f'internetbox_wan_connected{{link_type="gpon",protocol="{protocol}"}}': connected}
        client.nmc.wan_status.assert_called_once_with(details=True)


# Shape of NeMo/Intf/<interface>:getNetDevStats on an Internet Box 4, shortened.
_NETDEV = {
    "RxPackets": 260208340,
    "TxPackets": 264612442,
    "RxBytes": 283722747646,
    "TxBytes": 254988572383,
    "RxErrors": 0,
    "TxErrors": 1184,
    "RxDropped": 2,
    "TxDropped": 9,
    "Multicast": 14663,
    "RxCrcErrors": 0,
}


def _router_error(status_code: int, errors: list[dict]) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps({"status": None, "errors": errors}).encode()
    return requests.HTTPError(f"{status_code} Error", response=response)


# An Internet Box 5 Pro's answer for an access point that's off, e.g. to getNetDevStats.
_NOT_BOUND = [
    {"error": 196618, "description": "Intf not bound to any NetDev.Link", "info": "vap2g0priv"},
    {"error": 196639, "description": "Function execution failed", "info": "getNetDevStats"},
]


def test_wan_packet_counters() -> None:
    client = _client()
    client.sysbus.net_dev_stats.return_value = json.dumps({"status": _NETDEV})
    col = _collector(client, "collect_wan_traffic")
    col._run_callbacks()
    text = _metrics_text(col)
    assert "# TYPE internetbox_wan_rx_dropped_total counter" in text
    samples = {k.split("{")[0]: v for k, v in _samples(col).items()}
    assert samples == {
        "internetbox_wan_rx_bytes_total": 283722747646,
        "internetbox_wan_tx_bytes_total": 254988572383,
        "internetbox_wan_rx_packets_total": 260208340,
        "internetbox_wan_tx_packets_total": 264612442,
        "internetbox_wan_rx_errors_total": 0,
        "internetbox_wan_tx_errors_total": 1184,
        "internetbox_wan_rx_dropped_total": 2,
        "internetbox_wan_tx_dropped_total": 9,
    }


def test_wan_traffic_without_fiber() -> None:
    """An Internet Box 5 Pro without a fiber connection has no counters for veip0, though it has veip0."""
    client = _client()
    client.sysbus.net_dev_stats.side_effect = _router_error(404, [{**_NOT_BOUND[0], "info": "veip0"}, _NOT_BOUND[1]])
    client.sysbus.veip.return_value = json.dumps({"status": {"Name": "veip0", "Enable": True}})
    col = _collector(client, "collect_wan_traffic")
    col._run_callbacks()
    assert _samples(col) == {}
    assert 'internetbox_exporter_collector_success{collector="wan_traffic"} 1.0' in _metrics_text(col)
    client.sysbus._net_devices.assert_not_called()


def _not_found(info: str) -> requests.HTTPError:
    """An Internet Box 2's answer for something it doesn't have, e.g. veip0, as it has no fiber port."""
    return _router_error(404, [{"error": 196618, "description": "Object or parameter not found", "info": info}])


def _internet_box_2_net_dev_stats(interface: str) -> str:
    if interface == "veip0":
        raise _not_found("NeMo/Intf/veip0")
    return json.dumps({"status": _NETDEV})


def test_wan_traffic_without_a_fiber_port() -> None:
    """An Internet Box 2 connected by Ethernet: its internet traffic goes through eth0."""
    client = _client()
    client.sysbus.net_dev_stats.side_effect = _internet_box_2_net_dev_stats
    client.sysbus.veip.side_effect = _not_found("NeMo/Intf/veip0")
    client.sysbus._net_devices.return_value = ["vlan_data", "eth0"]
    col = _collector(client, "collect_wan_traffic")
    col._run_callbacks()
    samples = _samples(col)
    assert samples['internetbox_wan_rx_bytes_total{interface="eth0"}'] == 283722747646
    assert samples['internetbox_wan_rx_packets_total{interface="eth0"}'] == 260208340
    client.sysbus._net_devices.assert_called_once_with("data")


def test_wan_traffic_without_a_network_device() -> None:
    client = _client()
    client.sysbus.net_dev_stats.side_effect = _internet_box_2_net_dev_stats
    client.sysbus.veip.side_effect = _not_found("NeMo/Intf/veip0")
    client.sysbus._net_devices.return_value = []
    col = _collector(client, "collect_wan_traffic")
    col._run_callbacks()
    assert _samples(col) == {}
    assert 'internetbox_exporter_collector_success{collector="wan_traffic"} 1.0' in _metrics_text(col)


def _ethernet_port(port: int) -> str:
    """Devices.Device.ETH<port> on an Internet Box 2 with a device on ETH3, shortened: ETH0 to ETH3, no ETH4."""
    if port == 4:
        raise _not_found("Devices.Device.ETH4")
    active = port == 3
    return json.dumps(
        {
            "status": {
                "Name": f"ETH{port}",
                "Active": active,
                "MaxBitRateSupported": 1000,
                "CurrentBitRate": 1000 if active else 0,
                "PortState": "forwarding" if active else "disabled",
                "CurrentDuplexMode": "Full" if active else "",
            }
        }
    )


class TestWhatTheRouterDoesNotHave:
    """An Internet Box 2 has no fiber port, temperature sensors, thermal mitigation, WireGuard nor ETH4: it answers HTTP 404."""

    def test_lan_ports(self) -> None:
        client = _client()
        client.lan.ethernet_port.side_effect = _ethernet_port
        col = _collector(client, "collect_lan_ports")
        col._run_callbacks()
        active = {
            sample.split('Name="')[1].split('"')[0]: value for sample, value in _samples(col).items() if "_lan_port_active{" in sample
        }
        assert active == {"ETH0": 0, "ETH1": 0, "ETH2": 0, "ETH3": 1}
        assert 'internetbox_exporter_collector_success{collector="lan_ports"} 1.0' in _metrics_text(col)

    @pytest.mark.parametrize(
        ("collector", "read"),
        [
            ("collect_temperature", lambda client: client.temperature.sensor),
            ("collect_thermal_mitigation", lambda client: client.mitigation.status),
            ("collect_wireguard", lambda client: client.wireguard.server_status),
            ("collect_veip", lambda client: client.sysbus.veip),
        ],
    )
    def test_left_out(self, collector: str, read: Callable[[MagicMock], MagicMock]) -> None:
        client = _client()
        read(client).side_effect = _not_found("Temperature/Sensor")
        col = _collector(client, collector)
        col._run_callbacks()
        assert _samples(col) == {}
        assert f'internetbox_exporter_collector_success{{collector="{collector.removeprefix("collect_")}"}} 1.0' in _metrics_text(col)
        client.wireguard.clients.assert_not_called()

    def test_other_errors_still_fail(self) -> None:
        client = _client()
        client.lan.ethernet_port.side_effect = _router_error(500, [{"error": 13, "description": "Permission denied"}])
        col = _collector(client, "collect_lan_ports")
        col._run_callbacks()
        assert 'internetbox_exporter_collector_success{collector="lan_ports"} 0.0' in _metrics_text(col)


# wifi._access_points() on an Internet Box 4 and an Internet Box 5 Pro: the Wi-Fi's and the guest Wi-Fi's access
# points, shortened.
_IB4_ACCESS_POINTS = (
    {"wl0": {"Band": "5GHz", "Radio": "wifi0_bcm"}, "wl1": {"Band": "2.4GHz", "Radio": "wifi1_bcm"}},
    {"wlguest2": {"Band": "2.4GHz", "Radio": "wifi1_bcm"}},
)
_IB5_PRO_ACCESS_POINTS = (
    {
        "vap2g0priv": {"Band": "2.4GHz", "Radio": "rad2g0"},
        "vap5g0priv": {"Band": "5GHz", "Radio": "rad5g0"},
        "vap6g0priv": {"Band": "6GHz", "Radio": "rad6g0"},
    },
    {"vap2g0guest": {"Band": "2.4GHz", "Radio": "rad2g0"}},
)


def test_wifi_packet_counters() -> None:
    client = _client()
    client.wifi._access_points.return_value = _IB4_ACCESS_POINTS
    client.sysbus.net_dev_stats.return_value = json.dumps({"status": _NETDEV})
    col = _collector(client, "collect_wifi_traffic")
    col._run_callbacks()
    samples = _samples(col)
    assert samples['internetbox_wifi_tx_errors_total{band="2.4GHz",interface="wl1",radio_id="1"}'] == 1184
    assert samples['internetbox_wifi_rx_dropped_total{band="5GHz",interface="wl0",radio_id="0"}'] == 2
    assert not any("wlguest2" in sample for sample in samples)


def test_wifi_traffic_leaves_out_access_points_that_are_off() -> None:
    """An Internet Box 5 Pro has no counters for an access point that's off. The radio_id is the radio's name."""
    client = _client()
    client.wifi._access_points.return_value = _IB5_PRO_ACCESS_POINTS

    def net_dev_stats(name: str) -> str:
        if name != "vap6g0priv":
            raise _router_error(404, _NOT_BOUND)
        return json.dumps({"status": _NETDEV})

    client.sysbus.net_dev_stats.side_effect = net_dev_stats
    col = _collector(client, "collect_wifi_traffic", "collect_wifi_guest_traffic")
    col._run_callbacks()
    samples = _samples(col)
    assert {sample.split("{")[1] for sample in samples} == {'band="6GHz",interface="vap6g0priv",radio_id="rad6g0"}'}
    assert 'internetbox_exporter_collector_success{collector="wifi_guest_traffic"} 1.0' in _metrics_text(col)
    assert 'internetbox_exporter_collector_success{collector="wifi_traffic"} 1.0' in _metrics_text(col)


def test_wifi_traffic_fails_on_other_errors() -> None:
    client = _client()
    client.wifi._access_points.return_value = _IB5_PRO_ACCESS_POINTS
    client.sysbus.net_dev_stats.side_effect = _router_error(500, [{"error": 65539, "description": "Unknown system error"}])
    col = _collector(client, "collect_wifi_traffic")
    col._run_callbacks()
    assert 'internetbox_exporter_collector_success{collector="wifi_traffic"} 0.0' in _metrics_text(col)


class TestWifiRadioMetrics:
    @staticmethod
    def _client(access_points: tuple[dict, dict], up: set[str]) -> MagicMock:
        """A router whose radios in up are on. Radios that are off answer getLatestPower and getSpectrumInfo with an
        error, like an Internet Box 5 Pro's."""
        client = _client()
        client.wifi._access_points.return_value = access_points
        radios = {s["Radio"]: s["Band"] for found in access_points for s in found.values()}

        def radio(name: str) -> str:
            # Shape of NeMo/Intf/<radio>:get, shortened.
            status = "Up" if name in up else "Down"
            return json.dumps(
                {
                    "status": {
                        "Name": name,
                        "RadioStatus": status,
                        "OperatingFrequencyBand": radios[name],
                        "Noise": -86,
                        "Channel": 53,
                        "ChannelLoad": 4,
                        "Interference": 2,
                    }
                }
            )

        def if_up(answer: dict) -> object:
            def read(name: str) -> str:
                if name not in up:
                    raise _router_error(500, [{"error": 65539, "description": "Unknown system error", "info": "WiFi.Radio.wifi2"}])
                return json.dumps(answer)

            return read

        client.wifi.radio.side_effect = radio
        client.wifi.latest_power.side_effect = if_up({"status": {"Antenna 0": 18.0, "Antenna 1": 17.5}})
        # Shape of an Internet Box 5 Pro's NeMo/Intf/<radio>:getSpectrumInfo entry: an Internet Box 4's also has
        # isBanned and Bonus.
        channel = {"bandwidth": "20MHz", "channel": 1, "noiselevel": -92, "accesspoints": 0, "ourUsage": 0, "availability": 100}
        client.wifi.spectrum_info.side_effect = if_up({"status": [channel]})
        return client

    def _collect(self, access_points: tuple[dict, dict], up: set[str]) -> tuple[dict[str, float], str]:
        client = self._client(access_points, up)
        col = _collector(client, "collect_wifi_signal", "collect_wifi_radio", "collect_wifi_spectrum")
        col._run_callbacks()
        return _samples(col), _metrics_text(col)

    def test_internet_box_4_radios_by_number(self) -> None:
        samples, _ = self._collect(_IB4_ACCESS_POINTS, {"wifi0_bcm", "wifi1_bcm"})
        assert samples['internetbox_wifi_status{band="5GHz",name="wifi0_bcm",radio_id="0"}'] == 1
        assert samples['internetbox_wifi_status{band="2.4GHz",name="wifi1_bcm",radio_id="1"}'] == 1
        assert samples['internetbox_wifi_signal_dbm{antenna="Antenna 1",band="2.4GHz",radio_id="1"}'] == 17.5
        assert sum(1 for sample in samples if sample.startswith("internetbox_wifi_spectrum_availability")) == 2

    def test_internet_box_5_pro_radios_by_name(self) -> None:
        """Every radio's settings, and the signal and spectrum of those that are on."""
        samples, text = self._collect(_IB5_PRO_ACCESS_POINTS, {"rad6g0"})
        assert {sample: value for sample, value in samples.items() if sample.startswith("internetbox_wifi_status")} == {
            'internetbox_wifi_status{band="2.4GHz",name="rad2g0",radio_id="rad2g0"}': 0,
            'internetbox_wifi_status{band="5GHz",name="rad5g0",radio_id="rad5g0"}': 0,
            'internetbox_wifi_status{band="6GHz",name="rad6g0",radio_id="rad6g0"}': 1,
        }
        assert samples['internetbox_wifi_channel{band="6GHz",name="rad6g0",radio_id="rad6g0"}'] == 53
        # The radios that are off have only their settings.
        assert {sample.split("{")[0] for sample in samples if 'radio_id="rad6g0"' not in sample} == {
            "internetbox_wifi_status",
            "internetbox_wifi_channel",
            "internetbox_wifi_noise_dbm",
            "internetbox_wifi_channel_load",
            "internetbox_wifi_interference",
        }
        labels = 'band="6GHz",bandwidth="20MHz",channel="1",isBanned="",radio_id="rad6g0"'
        assert samples[f"internetbox_wifi_spectrum_availability{{{labels}}}"] == 100
        for collector in ("wifi_signal", "wifi_radio", "wifi_spectrum"):
            assert f'internetbox_exporter_collector_success{{collector="{collector}"}} 1.0' in text

    @pytest.mark.parametrize(
        "collector,call",
        [
            ("collect_wifi_signal", "wifi.latest_power"),
            ("collect_wifi_radio", "wifi.radio"),
            ("collect_wifi_spectrum", "wifi.spectrum_info"),
        ],
    )
    def test_radios_found_again_after_an_error(self, collector: str, call: str) -> None:
        client = self._client(_IB4_ACCESS_POINTS, {"wifi0_bcm", "wifi1_bcm"})
        col = _collector(client, collector)
        col._run_callbacks()
        operator.attrgetter(call)(client).side_effect = requests.HTTPError("404 Client Error")
        col._run_callbacks()
        assert client.wifi._access_points.call_count == 1
        col._run_callbacks()
        assert client.wifi._access_points.call_count == 2

    @pytest.mark.parametrize("collector", ["collect_wifi_signal", "collect_wifi_spectrum"])
    def test_errors_of_radios_that_are_on_fail(self, collector: str) -> None:
        client = self._client(_IB5_PRO_ACCESS_POINTS, {"rad6g0"})
        client.wifi.radio.side_effect = lambda name: json.dumps({"status": {"Name": name, "RadioStatus": "Up"}})
        col = _collector(client, collector)
        col._run_callbacks()
        assert f'internetbox_exporter_collector_success{{collector="{collector.removeprefix("collect_")}"}} 0.0' in _metrics_text(col)


class TestWifiAccessPointMetrics:
    @staticmethod
    def _client() -> MagicMock:
        client = _client()
        client.wifi._access_points.return_value = _IB4_ACCESS_POINTS
        client.sysbus.net_dev_stats.side_effect = lambda name: json.dumps({"status": {**_NETDEV, "RxBytes": len(name)}})
        # Shape of NeMo/Intf/<access point>/AssociationCount:get on an Internet Box 4.
        counts = {"Success": 23, "Fail": 19, "FailSecurity": 0, "Disconnect": 22, "FastReconnects": 7, "ResetCounters": False}
        client.wifi.association_counts.side_effect = lambda name: json.dumps({"status": counts})
        # NeMo/Intf/<access point>:getStationStats: a device connected to wl0 and one that left.
        stations = {"wl0": [_STATION, {**_STATION, "MACAddress": "AA:AA:AA:AA:AA:03", "Active": False}], "wl1": [], "wlguest2": []}
        client.wifi.station_stats.side_effect = lambda name: json.dumps({"status": stations[name]})
        return client

    def test_guest_traffic(self) -> None:
        col = _collector(self._client(), "collect_wifi_guest_traffic")
        col._run_callbacks()
        samples = _samples(col)
        assert samples['internetbox_wifi_guest_rx_bytes_total{band="2.4GHz",interface="wlguest2"}'] == len("wlguest2")
        assert samples['internetbox_wifi_guest_tx_errors_total{band="2.4GHz",interface="wlguest2"}'] == 1184
        assert not any('interface="wl0"' in k or 'interface="wl1"' in k for k in samples)

    def test_associations_of_every_access_point(self) -> None:
        col = _collector(self._client(), "collect_wifi_associations")
        col._run_callbacks()
        samples = _samples(col)
        for name, band in (("wl0", "5GHz"), ("wl1", "2.4GHz"), ("wlguest2", "2.4GHz")):
            labels = f'{{band="{band}",interface="{name}"}}'
            assert samples[f"internetbox_wifi_association_successes_total{labels}"] == 23
            assert samples[f"internetbox_wifi_association_failures_total{labels}"] == 19
            assert samples[f"internetbox_wifi_association_security_failures_total{labels}"] == 0
            assert samples[f"internetbox_wifi_disconnections_total{labels}"] == 22
            assert samples[f"internetbox_wifi_fast_reconnections_total{labels}"] == 7
        assert "ResetCounters" not in _metrics_text(col)

    def test_access_points_found_once(self) -> None:
        client = self._client()
        col = _collector(client, "collect_wifi_guest_traffic", "collect_wifi_associations")
        col._run_callbacks()
        col._run_callbacks()
        client.wifi._access_points.assert_called_once()

    @pytest.mark.parametrize(
        "collector,call",
        [
            ("collect_wifi_traffic", "sysbus.net_dev_stats"),
            ("collect_wifi_guest_traffic", "sysbus.net_dev_stats"),
            ("collect_wifi_associations", "wifi.association_counts"),
            ("collect_wifi_stations", "wifi.station_stats"),
        ],
    )
    def test_access_points_found_again_after_an_error(self, collector: str, call: str) -> None:
        """e.g. after the router's access points changed."""
        client = self._client()
        col = _collector(client, collector)
        col._run_callbacks()
        operator.attrgetter(call)(client).side_effect = requests.HTTPError("404 Client Error")
        col._run_callbacks()
        assert client.wifi._access_points.call_count == 1
        col._run_callbacks()
        assert client.wifi._access_points.call_count == 2

    def test_stations(self) -> None:
        """The devices connected now, with their names from the device list."""
        client = self._client()
        client.devices.get.return_value = json.dumps(
            {"status": [_device("AA:AA:AA:AA:AA:02", "phone", "lan edev mac physical wifi", True, "wl0", PhysAddress="AA:AA:AA:AA:AA:02")]}
        )
        col = _collector(client, "collect_devices", "collect_wifi_stations")
        col._run_callbacks()
        samples = {k: v for k, v in _samples(col).items() if k.startswith("internetbox_wifi_station_")}
        labels = '{MAC="AA:AA:AA:AA:AA:02",Name="phone",band="5GHz",interface="wl0"}'
        assert samples == {
            f"internetbox_wifi_station_rx_bytes_total{labels}": 258466881,
            f"internetbox_wifi_station_tx_bytes_total{labels}": 15788889853,
            f"internetbox_wifi_station_rx_packets_total{labels}": 1272293,
            f"internetbox_wifi_station_tx_packets_total{labels}": 3737345,
            f"internetbox_wifi_station_rx_errors_total{labels}": 0,
            f"internetbox_wifi_station_tx_errors_total{labels}": 5,
            f"internetbox_wifi_station_tx_retransmissions_total{labels}": 178832,
            f"internetbox_wifi_station_tx_retransmissions_failed_total{labels}": 5,
            f"internetbox_wifi_station_rx_retransmissions_total{labels}": 3374,
            f"internetbox_wifi_station_connected_seconds{labels}": 57047,
        }

    def test_station_not_in_the_device_list(self) -> None:
        col = _collector(self._client(), "collect_wifi_stations")
        col._run_callbacks()
        assert _samples(col)['internetbox_wifi_station_tx_errors_total{MAC="AA:AA:AA:AA:AA:02",Name="",band="5GHz",interface="wl0"}'] == 5

    @pytest.mark.parametrize(("radio_status", "success"), [("NotPresent", "1.0"), ("Up", "0.0")])
    def test_stations_of_an_access_point_without_its_radio(self, radio_status: str, success: str) -> None:
        """An Internet Box 2 whose 5 GHz radio is missing has no station list for wl1, its 5 GHz access point."""
        client = self._client()
        stations = client.wifi.station_stats.side_effect
        not_mapped = _router_error(
            500,
            [
                {"error": 196611, "description": "Not mapped", "info": "NeMo.Intf.wl1"},
                {"error": 196639, "description": "Function execution failed", "info": "getStationStats"},
            ],
        )

        def station_stats(name: str) -> str:
            if name == "wl1":
                raise not_mapped
            return stations(name)

        client.wifi.station_stats.side_effect = station_stats
        client.wifi.radio.return_value = json.dumps({"status": {"RadioStatus": radio_status}})
        col = _collector(client, "collect_wifi_stations")
        col._run_callbacks()
        assert f'internetbox_exporter_collector_success{{collector="wifi_stations"}} {success}' in _metrics_text(col)
        client.wifi.radio.assert_called_once_with("wifi1_bcm")
        if radio_status == "NotPresent":
            assert any('interface="wl0"' in sample for sample in _samples(col))


# Shape of an entry of NeMo/Intf/<access point>:getStationStats on an Internet Box 4, shortened.
_STATION = {
    "MACAddress": "AA:AA:AA:AA:AA:02",
    "Active": True,
    "DeviceType": "Data",
    "SignalStrength": -46,
    "RxBytes": 258466881,
    "TxBytes": 15788889853,
    "RxPacketCount": 1272293,
    "TxPacketCount": 3737345,
    "RxErrors": 0,
    "TxErrors": 5,
    "Retransmissions": 0,
    "Tx_Retransmissions": 178832,
    "Tx_RetransmissionsFailed": 5,
    "Rx_Retransmissions": 3374,
    "ConnectionDuration": 57047,
}


# Shape of DHCPv4/Server/Stats:get on an Internet Box 4.
_DHCP_STATS = {
    "State": "Running",
    "CorruptPackets": 1,
    "Discover": 38,
    "Request": 110,
    "Decline": 3,
    "Release": 2,
    "Inform": 4,
    "BOOTP": 0,
    "OtherMessageTypes": 0,
    "Offer": 35,
    "ACK": 110,
    "NAK": 5,
    "ForceRenew": 0,
    "TxFailure": 6,
    "RelayOptionDropped": 0,
    "SecondServerDetected": False,
    "DoraCyclesAverageDuration_short_ms": 0,
    "DoraCyclesAverageDuration_normal_ms": 57,
}


class TestDhcpMetrics:
    @staticmethod
    def _collect(stats: dict) -> InternetBoxCollector:
        client = _client()
        client.dhcp.stats.return_value = json.dumps({"status": stats})
        col = _collector(client, "collect_dhcp")
        col._run_callbacks()
        return col

    def test_messages(self) -> None:
        samples = _samples(self._collect(_DHCP_STATS))
        received = {"discover": 38, "request": 110, "decline": 3, "release": 2, "inform": 4}
        sent = {"offer": 35, "ack": 110, "nak": 5}
        assert {k: v for k, v in samples.items() if "_received_" in k} == {
            f'internetbox_dhcp_messages_received_total{{type="{kind}"}}': count for kind, count in received.items()
        }
        assert {k: v for k, v in samples.items() if "_sent_" in k} == {
            f'internetbox_dhcp_messages_sent_total{{type="{kind}"}}': count for kind, count in sent.items()
        }
        assert samples["internetbox_dhcp_corrupt_packets_total"] == 1
        assert samples["internetbox_dhcp_send_failures_total"] == 6

    @pytest.mark.parametrize("detected", [False, True])
    def test_second_server(self, detected: bool) -> None:
        samples = _samples(self._collect({**_DHCP_STATS, "SecondServerDetected": detected}))
        assert samples["internetbox_dhcp_second_server_detected"] == int(detected)

    def test_other_counts_not_exported(self) -> None:
        names = " ".join(_samples(self._collect(_DHCP_STATS))).lower()
        for name in ("bootp", "forcerenew", "relay", "dora", "other", "state"):
            assert name not in names


def test_logins_are_counters() -> None:
    client = _client()
    # Shape of UserManagement:getLoginCounters on an Internet Box 4.
    client.user_management.login_counters.return_value = json.dumps(
        {"status": {"LoginSuccessCounter": 146, "LoginFailureCounter": 1, "AdminWebuiSuccessCounter": 0}}
    )
    col = _collector(client, "collect_logins")
    col._run_callbacks()
    assert "# TYPE internetbox_login_failures_total counter" in _metrics_text(col)
    assert _samples(col) == {"internetbox_login_successes_total": 146, "internetbox_login_failures_total": 1}


class TestDynDNS:
    @staticmethod
    def _collect(*hosts: dict) -> dict[str, float]:
        client = _client()
        client.dyndns.hosts.return_value = json.dumps({"status": list(hosts)})
        col = _collector(client, "collect_dyndns")
        col._run_callbacks()
        return _samples(col)

    # Shape of a host of DynDNS:getHosts on an Internet Box 4, without its user name and password.
    HOST = {
        "service": "Swisscom",
        "hostname": "home.example.ch",
        "status": "UPDATED",
        "last_update": "2026-12-05T11:58:37Z",
        "enable": True,
    }

    @pytest.mark.parametrize("status,up_to_date", [("UPDATED", 1), ("BLOCKED", 0), ("ERROR", 0)])
    def test_host(self, status: str, up_to_date: int) -> None:
        assert self._collect({**self.HOST, "status": status}) == {
            f'internetbox_dyndns_host_up_to_date{{hostname="home.example.ch",service="Swisscom",status="{status}"}}': up_to_date
        }

    def test_hosts_that_are_off_are_left_out(self) -> None:
        assert self._collect({**self.HOST, "enable": False, "status": "DISABLED"}) == {}


@pytest.mark.parametrize("status,synchronized", [("Synchronized", 1), ("Unsynchronized", 0), ("Disabled", 0)])
def test_time_synchronized(status: str, synchronized: int) -> None:
    client = _client()
    # Shape of Time:getStatus on an Internet Box 4. An Internet Box 5 Pro without an internet connection answered "Disabled".
    client.sysbus.time_status.return_value = json.dumps({"status": None, "data": {"status": status}})
    col = _collector(client, "collect_time")
    col._run_callbacks()
    assert _samples(col) == {"internetbox_time_synchronized": synchronized}


def test_line_disconnections_are_a_counter() -> None:
    client = _client()
    # Shape of NMC/Debug/L1Disconnection:get on an Internet Box 4, with a count.
    client.nmc.line_disconnections.return_value = json.dumps({"status": {"Count": 2, "LastOccurrence": "2026-12-04T03:12:09Z"}})
    col = _collector(client, "collect_line_disconnections")
    col._run_callbacks()
    assert "# TYPE internetbox_wan_line_disconnections_total counter" in _metrics_text(col)
    assert _samples(col) == {"internetbox_wan_line_disconnections_total": 2}


def test_network_processor_failures_are_counters() -> None:
    client = _client()
    # Shape of NMC/BCMRunner/HealthMonitor:get on an Internet Box 5 Pro, with counts.
    status = {"Enable": True, "FailureDate": "2026-12-04T03:12:09Z", "FailureCount": 3, "RebootCount": 1}
    client.nmc.network_processor_health.return_value = json.dumps({"status": status})
    col = _collector(client, "collect_network_processor")
    col._run_callbacks()
    text = _metrics_text(col)
    assert "# TYPE internetbox_network_processor_failures_total counter" in text
    assert "# TYPE internetbox_network_processor_reboots_total counter" in text
    assert _samples(col) == {"internetbox_network_processor_failures_total": 3, "internetbox_network_processor_reboots_total": 1}


def test_no_network_processor_metrics_without_its_health_monitor() -> None:
    client = _client()
    response = requests.Response()
    response.status_code = 404
    client.nmc.network_processor_health.side_effect = requests.HTTPError("404 Client Error", response=response)
    col = _collector(client, "collect_network_processor")
    col._run_callbacks()
    assert _samples(col) == {}


class TestPhone:
    @staticmethod
    def _line(name: str, enable: str, status: str) -> dict:
        return {"name": name, "enable": enable, "status": status, "event_subscribe_lines": []}

    def test_lines_that_are_on(self) -> None:
        """Like the web interface: a line works when it's "Up". Lines that are off aren't listed."""
        client = _client()
        # Shape of VoiceService/VoiceApplication:listTrunks on an Internet Box 4.
        lines = [self._line("LINE1", "Enabled", "Up"), self._line("LINE2", "Enabled", "Error"), self._line("LINE3", "Disabled", "Disabled")]
        client.voice.trunks.return_value = json.dumps(
            {
                "status": [
                    {"name": "SIP-Trunk", "signalingProtocol": "SIP", "enable": "Enabled", "trunk_lines": lines},
                    # The web interface only reads the SIP trunk.
                    {"name": "Other", "signalingProtocol": "MGCP", "trunk_lines": [self._line("LINE9", "Enabled", "Up")]},
                ]
            }
        )
        col = _collector(client, "collect_phone_lines")
        col._run_callbacks()
        assert _samples(col) == {'internetbox_phone_line_up{line="LINE1"}': 1, 'internetbox_phone_line_up{line="LINE2"}': 0}

    def test_no_phone_service(self) -> None:
        """An Internet Box 4 without phone service lists its ten lines as off."""
        client = _client()
        lines = [self._line(f"LINE{n}", "Disabled", "Disabled") for n in range(1, 11)]
        client.voice.trunks.return_value = json.dumps({"status": [{"name": "SIP-Trunk", "signalingProtocol": "SIP", "trunk_lines": lines}]})
        col = _collector(client, "collect_phone_lines")
        col._run_callbacks()
        assert _samples(col) == {}

    def test_calls(self) -> None:
        """Sorted like the web interface, which also counts the missed calls not marked as read."""
        client = _client()
        calls = [
            {"callId": "1", "callType": "missed", "callOrigin": "external", "viewed": False},
            {"callId": "2", "callType": "missed", "callOrigin": "external", "viewed": True},
            {"callId": "3", "callType": "succeeded", "callOrigin": "external", "viewed": True},
            {"callId": "4", "callType": "succeeded", "callOrigin": "local", "viewed": True},
            {"callId": "5", "callType": "succeeded", "callOrigin": "local", "viewed": False},
        ]
        client.voice.call_list.return_value = json.dumps({"status": calls})
        col = _collector(client, "collect_phone_calls")
        col._run_callbacks()
        assert _samples(col) == {
            'internetbox_phone_calls{type="missed"}': 2,
            'internetbox_phone_calls{type="incoming"}': 1,
            'internetbox_phone_calls{type="outgoing"}': 2,
            "internetbox_phone_missed_calls_unread": 1,
        }

    def test_empty_call_list(self) -> None:
        client = _client()
        client.voice.call_list.return_value = json.dumps({"status": []})
        col = _collector(client, "collect_phone_calls")
        col._run_callbacks()
        assert _samples(col)["internetbox_phone_missed_calls_unread"] == 0
        assert _samples(col)['internetbox_phone_calls{type="missed"}'] == 0
