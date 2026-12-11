"""User-defined Prometheus metrics for the Internet Box exporter.

Add your own metrics here.  Each metric is a function decorated with
``@collector.register_collector`` (or registered via
``collector.register_collector(fn)``).  The function receives the
:class:`~internetbox_client.exporter.InternetBoxCollector` instance as its
only argument and calls ``col.update_gauge(...)`` to publish values.

``register_metrics(collector, client)`` is called automatically by the CLI
``export`` command.  Add new collectors inside that function following the
same pattern as the examples already there.
"""

from __future__ import annotations

import functools
import json
import logging
import re
from typing import TYPE_CHECKING

import requests

from internetbox_client.resources.wifi import _guest_seconds_left

if TYPE_CHECKING:
    from collections.abc import Callable

    from internetbox_client import InternetBoxClient
    from internetbox_client.exporter import InternetBoxCollector

logger = logging.getLogger(__name__)

# The router's error for an interface that has no network device: "Intf not bound to any NetDev.Link".
_NOT_BOUND = 196618


def _radio_id(radio: str) -> str:
    """A radio's radio_id label: the number in an Internet Box 4's radio name, e.g. "0" for "wifi0_bcm", or else the
    whole name, e.g. "rad5g0" on an Internet Box 5 Pro."""
    match = re.fullmatch(r"wifi(\d+)_bcm", radio)
    return match.group(1) if match else radio


def _error_codes(error: requests.HTTPError) -> set[int]:
    """The router's error numbers in a failed answer, e.g. {196618}."""
    try:
        return {problem.get("error") for problem in error.response.json()["errors"]}
    except (AttributeError, KeyError, TypeError, ValueError):
        return set()


def _read_if_there(read: Callable[[], str]) -> dict | None:
    """read()'s answer, or None if the router doesn't have what it reads: HTTP 404, e.g. an Internet Box 2's answer
    for its temperature sensors, WireGuard, veip0 or a fifth Ethernet port, none of which it has."""
    try:
        return json.loads(read())
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            return None
        raise


def register_metrics(collector: InternetBoxCollector, client: InternetBoxClient) -> None:
    """Register all metric collectors with *collector*.

    Called once by the CLI before the HTTP server starts.  Add new
    ``@collector.register_collector`` functions here.
    """

    # ── Default labels (attached to every metric) ─────────────────
    try:
        devices_data = json.loads(client.devices.get())
        ibox = next((d for d in devices_data.get("status", []) if d["Name"] == "internetbox"), None)
        if ibox:
            collector.default_labels = {"internetbox_model": ibox.get("ModelName", ""), "internetbox_serial": ibox.get("SerialNumber", "")}
    except Exception:
        logger.warning("Could not fetch default labels (ModelName/SerialNumber); they will be empty.")

    # ── Devices ───────────────────────────────────────────
    # The devices' names by MAC address, for metrics from calls that only give the MAC, e.g. Wi-Fi station stats.
    device_names: dict[str, str] = {}

    @collector.register_collector
    def collect_devices(col: InternetBoxCollector) -> None:
        data = json.loads(client.devices.get())
        connected: dict[str, int] = {}
        device_names.clear()
        device_names.update({d["PhysAddress"]: d.get("Name", "") for d in data.get("status", []) if d.get("PhysAddress")})
        for device in data.get("status", []):
            if device["Name"] == "internetbox":
                ibox_labels = {
                    "Name": device["Name"],
                    "Key": device["Key"],
                    "public_ipv4": device["ConnectionIPv4Address"],
                    "public_ipv6": device["ConnectionIPv6Address"],
                    "RemoteGateway": device["RemoteGateway"],
                    # these fields are already included as default labels
                    # "ModelName": device["ModelName"],
                    # "SerialNumber": device["SerialNumber"],
                    "FirewallLevel": device["FirewallLevel"],
                    "SoftwareVersion": device["SoftwareVersion"],
                    "Manufacturer": device["Manufacturer"],
                    "LinkType": device["LinkType"],
                }
                col.update_gauge(
                    name="internetbox_device_internetbox_gpon_up_state",
                    value=1 if device["LinkState"] == "up" else 0,
                    labels=ibox_labels,
                    description="GPON up state of the Internet Box (1 for Up, 0 for Down)",
                )
                col.update_gauge(
                    name="internetbox_device_internetbox_internet_enabled",
                    value=1 if device["Internet"] else 0,
                    labels=ibox_labels,
                    description="Internet enabled state of the Internet Box (1 for Enabled, 0 for Disabled)",
                )
                col.update_gauge(
                    name="internetbox_device_internetbox_iptv_enabled",
                    value=1 if device["IPTV"] else 0,
                    labels=ibox_labels,
                    description="IPTV enabled state of the Internet Box (1 for Enabled, 0 for Disabled)",
                )
                col.update_gauge(
                    name="internetbox_device_internetbox_telephony_enabled",
                    value=1 if device["Telephony"] else 0,
                    labels=ibox_labels,
                    description="Telephony enabled state of the Internet Box (1 for Enabled, 0 for Disabled)",
                )
                continue  # skip the Internet Box itself
            # IPAddress is deliberately not used as a label: it changes over time (e.g. IPv6 privacy
            # addresses), which would create a new series for the same device on every change.
            labels = {"Name": device["Name"], "Key": device["Key"]}
            if "Manufacturer" in device:
                labels.update({"Manufacturer": device["Manufacturer"]})
            if "ModelName" in device:
                labels.update({"ModelName": device["ModelName"]})
            if "PhysAddress" in device:
                labels.update({"MAC": device["PhysAddress"]})
            # only wireless devices have these fields
            if "DiscoveredDeviceName" in device:
                labels.update({"DiscoveredDeviceName": device["DiscoveredDeviceName"]})
            if "DiscoveredDeviceType" in device:
                labels.update({"DiscoveredDeviceType": device["DiscoveredDeviceType"]})

            # The list also has the router's interfaces, phone accounts and USB ports. devices.summary() leaves them out too.
            tags = str(device.get("Tags", "")).split()
            if "lan" in tags and "self" not in tags:
                active = 1 if device.get("Active") else 0
                col.update_gauge(
                    name="internetbox_device_active",
                    value=active,
                    labels=labels,
                    description="Device connected to the home network (1) or not (0)",
                )
                # Devices that left keep the interface they last used, or none.
                if device.get("InterfaceName"):
                    connected[device["InterfaceName"]] = connected.get(device["InterfaceName"], 0) + active

            # only wireless devices have these fields
            if "SignalStrength" in device:
                col.update_gauge(
                    name="internetbox_device_signal_strength",
                    value=device["SignalStrength"],
                    labels=labels,
                    description="Signal strength of connected device in dBm",
                )
            if "SignalNoiseRatio" in device:
                col.update_gauge(
                    name="internetbox_device_signal_noise_ratio_db",
                    value=device["SignalNoiseRatio"],
                    labels=labels,
                    description="Signal-to-noise ratio of connected device in dB",
                )
            if "LastDataDownlinkRate" in device:
                wifi_labels = {**labels, "band": device.get("OperatingFrequencyBand", ""), "standard": device.get("OperatingStandard", "")}
                col.update_gauge(
                    name="internetbox_device_wifi_downlink_rate_kbps",
                    value=device["LastDataDownlinkRate"],
                    labels=wifi_labels,
                    description="Speed of the Wi-Fi link from the router to the device when the router last sent it data, in kbps",
                )
                col.update_gauge(
                    name="internetbox_device_wifi_uplink_rate_kbps",
                    value=device.get("LastDataUplinkRate", 0),
                    labels=wifi_labels,
                    description="Speed of the Wi-Fi link from the device to the router when the device last sent data, in kbps",
                )

            for bandwidth_type in device.get("Bandwidth", {}):
                if bandwidth_type["Id"] == "Last1Day":
                    col.update_gauge(
                        name="internetbox_device_rx_bandwidth_lastday_bytes",
                        value=bandwidth_type["RxBytes"],
                        labels={**labels, "Id": "Last1Day"},
                        description="Data the device downloaded over the last day, in bytes",
                    )
                    col.update_gauge(
                        name="internetbox_device_tx_bandwidth_lastday_bytes",
                        value=bandwidth_type["TxBytes"],
                        labels={**labels, "Id": "Last1Day"},
                        description="Data the device uploaded over the last day, in bytes",
                    )
                elif bandwidth_type["Id"] == "Last1Week":
                    col.update_gauge(
                        name="internetbox_device_rx_bandwidth_lastweek_bytes",
                        value=bandwidth_type["RxBytes"],
                        labels={**labels, "Id": "Last1Week"},
                        description="Data the device downloaded over the last week, in bytes",
                    )
                    col.update_gauge(
                        name="internetbox_device_tx_bandwidth_lastweek_bytes",
                        value=bandwidth_type["TxBytes"],
                        labels={**labels, "Id": "Last1Week"},
                        description="Data the device uploaded over the last week, in bytes",
                    )
                elif bandwidth_type["Id"] == "Last1Month":
                    col.update_gauge(
                        name="internetbox_device_rx_bandwidth_lastmonth_bytes",
                        value=bandwidth_type["RxBytes"],
                        labels={**labels, "Id": "Last1Month"},
                        description="Data the device downloaded over the last month, in bytes",
                    )
                    col.update_gauge(
                        name="internetbox_device_tx_bandwidth_lastmonth_bytes",
                        value=bandwidth_type["TxBytes"],
                        labels={**labels, "Id": "Last1Month"},
                        description="Data the device uploaded over the last month, in bytes",
                    )

            for user_agent in device.get("UserAgents", []):
                col.update_gauge(
                    name="internetbox_device_user_agent_count",
                    value=len(device.get("UserAgents", [])),
                    labels={**labels, "Type": user_agent["Type"]},
                    description="Number of connections from device with this user agent string and type",
                )

        for interface, count in connected.items():
            col.update_gauge(
                name="internetbox_devices_connected",
                value=count,
                labels={"interface": interface},
                description="Devices connected to the home network through this interface, e.g. ETH4 or wl0",
            )

    # ── Temperature sensors ──────────────────────────────────────────
    @collector.register_collector
    def collect_temperature(col: InternetBoxCollector) -> None:
        data = _read_if_there(client.temperature.sensor)
        if data is None:
            return
        for sensor_name, sensor in data.get("status", {}).items():
            # An Internet Box 5 Pro's sensors of radios that are off read -274 °C, below absolute zero.
            if sensor["Value"] < -273.15:
                continue
            col.update_gauge(
                name="internetbox_temperature_celsius",
                value=sensor["Value"],
                labels={"sensor": sensor_name, "status": sensor["Status"]},
                description="Hardware temperature sensor reading in °C",
            )

    @collector.register_collector
    def collect_thermal_mitigation(col: InternetBoxCollector) -> None:
        data = _read_if_there(client.mitigation.status)
        if data is None:
            return
        # Only "Mitigation" is on: an Internet Box 5 Pro answers "Monitoring" all the time, an Internet Box 4 "Disabled".
        col.update_gauge(
            name="internetbox_thermal_mitigation_active",
            value=int((data.get("status") or {}).get("Status") == "Mitigation"),
            labels=None,
            description="1 while the router is too hot and its thermal mitigation is on, 0 otherwise",
        )

    # ── Wi-Fi radios and access points ─────────────────────────────
    # The Wi-Fi's and the guest Wi-Fi's access points by name, with their band, their radio and whether they're the
    # guest Wi-Fi's, e.g. {"wl0": ("5GHz", "wifi0_bcm", False), "wlguest2": ("2.4GHz", "wifi1_bcm", True)}. Finding them
    # reads about 100 KB, so it's done once, and again after a collector that uses them fails.
    access_points: dict[str, tuple[str, str, bool]] = {}

    def wifi_access_points() -> dict[str, tuple[str, str, bool]]:
        if not access_points:
            main, guest = client.wifi._access_points()
            for found, is_guest in ((main, False), (guest, True)):
                access_points.update(
                    {name: (settings.get("Band") or "", settings.get("Radio") or "", is_guest) for name, settings in found.items()}
                )
        return access_points

    def wifi_radios() -> dict[str, str]:
        """The radios the access points use, with their band, e.g. {"wifi0_bcm": "5GHz", "wifi1_bcm": "2.4GHz"}."""
        return {radio: band for band, radio, _ in wifi_access_points().values() if radio}

    def finds_wifi(collect: Callable[[InternetBoxCollector], None]) -> Callable[[InternetBoxCollector], None]:
        """Forget the radios and access points when collect fails, so the next run finds them again."""

        @functools.wraps(collect)
        def collect_or_forget(col: InternetBoxCollector) -> None:
            try:
                collect(col)
            except Exception:
                access_points.clear()
                raise

        return collect_or_forget

    def radio_up(radio: str) -> bool:
        """Whether the radio is on: RadioStatus "Up" in wifi.radio(). Unknown radios count as on."""
        return not radio or (json.loads(client.wifi.radio(radio)).get("status") or {}).get("RadioStatus") == "Up"

    def read_radio(read: Callable[[str], str], radio: str) -> dict:
        """read(radio)'s answer, or {} if the radio is off: the router then answers getLatestPower and getSpectrumInfo
        with an error (seen on an Internet Box 5 Pro)."""
        try:
            return json.loads(read(radio))
        except requests.HTTPError:
            if radio_up(radio):
                raise
            return {}

    # ── Wi-Fi signal strength ───────────────────────────────────────
    @collector.register_collector
    @finds_wifi
    def collect_wifi_signal(col: InternetBoxCollector) -> None:
        for radio, band in wifi_radios().items():
            for antenna, value in (read_radio(client.wifi.latest_power, radio).get("status") or {}).items():
                col.update_gauge(
                    name="internetbox_wifi_signal_dbm",
                    value=value,
                    labels={"antenna": antenna, "radio_id": _radio_id(radio), "band": band},
                    description="Wi-Fi signal strength in dBm",
                )

    # ── Wi-Fi radio settings ─────────────────────────────────────────
    @collector.register_collector
    @finds_wifi
    def collect_wifi_radio(col: InternetBoxCollector) -> None:
        for radio, band in wifi_radios().items():
            status = json.loads(client.wifi.radio(radio)).get("status", {})
            labels = {"name": status["Name"], "radio_id": _radio_id(radio), "band": band}
            col.update_gauge(
                name="internetbox_wifi_noise_dbm", value=status["Noise"], labels=labels, description="Wi-Fi noise level in dBm"
            )
            col.update_gauge(name="internetbox_wifi_channel", value=status["Channel"], labels=labels, description="Wi-Fi channel")
            col.update_gauge(
                name="internetbox_wifi_status",
                value=1 if status["RadioStatus"] == "Up" else 0,
                labels=labels,
                description="Wi-Fi radio up (1) or down (0)",
            )
            col.update_gauge(
                name="internetbox_wifi_channel_load", value=status["ChannelLoad"], labels=labels, description="Wi-Fi channel load in %"
            )
            col.update_gauge(
                name="internetbox_wifi_interference", value=status["Interference"], labels=labels, description="Wi-Fi interference in %"
            )

    # ── Guest Wi-Fi ───────────────────────────────────────────
    @collector.register_collector
    def collect_wifi_guest(col: InternetBoxCollector) -> None:
        enabled = bool(json.loads(client.wifi.guest()).get("data", {}).get("Enable"))
        col.update_gauge(
            name="internetbox_wifi_guest_enabled", value=int(enabled), labels=None, description="Guest Wi-Fi on (1) or off (0)"
        )
        # The timer also counts down while the guest Wi-Fi is off.
        col.update_gauge(
            name="internetbox_wifi_guest_turns_off_in_seconds",
            value=_guest_seconds_left(client.wifi) if enabled else 0,
            labels=None,
            description="Seconds until the guest Wi-Fi turns itself off, or 0 if it stays on or is off",
        )

    # ── Wi-Fi Spectrum Info ───────────────────────────────────────
    @collector.register_collector
    @finds_wifi
    def collect_wifi_spectrum(col: InternetBoxCollector) -> None:
        for radio, band in wifi_radios().items():
            for channel in read_radio(client.wifi.spectrum_info, radio).get("status") or []:
                labels = {
                    "radio_id": _radio_id(radio),
                    "band": band,
                    # Not sent by an Internet Box 5 Pro.
                    "isBanned": str(channel.get("isBanned", "")),
                    "bandwidth": str(channel["bandwidth"]),
                    "channel": str(channel["channel"]),
                }
                col.update_gauge(
                    name="internetbox_wifi_spectrum_availability",
                    value=channel["availability"],
                    labels=labels,
                    description="Wi-Fi spectrum availability in %",
                )
                col.update_gauge(
                    name="internetbox_wifi_spectrum_noise_dbm",
                    value=channel["noiselevel"],
                    labels=labels,
                    description="Wi-Fi spectrum noise level in dBm",
                )

    # ── DNS status ───────────────────────────────────────────
    @collector.register_collector
    def collect_dns_status(col: InternetBoxCollector) -> None:
        data = json.loads(client.dns.settings())
        for name, setting in data.get("status", {}).items():
            col.update_gauge(
                name="internetbox_dns_server_enabled",
                value=1 if setting["Status"] == "Enabled" else 0,
                labels={"setting": name, "dns": setting["DNS"]},
                description="DNS server enabled (1) or disabled (0)",
            )

    # ── DNS queries (cumulative counters since the router booted) ─────
    dns_totals = {
        "dns_local_answered": "DNS queries the Internet Box answered itself (from its cache or its own records) since it last booted",
        "dns_queries_forwarded": "DNS queries the Internet Box passed on to a DNS server since it last booted",
        "dns_cache_inserted": "Answers added to the Internet Box's DNS cache since it last booted",
        "dns_cache_live_freed": "Unexpired answers dropped from the Internet Box's DNS cache to make room since it last booted",
    }
    dns_per_server = {
        "dns_queries_sent": "DNS queries the Internet Box sent to this DNS server since it last booted",
        "dns_queries_failed": "DNS queries to this DNS server that failed since the Internet Box last booted",
        "dns_queries_retried": "DNS queries to this DNS server that were retried since the Internet Box last booted",
    }

    @collector.register_collector
    def collect_dns_queries(col: InternetBoxCollector) -> None:
        stats = json.loads(client.dns.metrics()).get("status", {})
        for key, description in dns_totals.items():
            if key in stats:
                col.update_counter(name=f"internetbox_{key}", value=stats[key], labels=None, description=description)
        # Each DNS server the router passes queries on to has its own entry, keyed by its address.
        for server, counts in stats.items():
            if not isinstance(counts, dict):
                continue
            for key, description in dns_per_server.items():
                if key in counts:
                    col.update_counter(name=f"internetbox_{key}", value=counts[key], labels={"server": server}, description=description)

    # ── DHCP server (cumulative counters since the router booted) ─────
    @collector.register_collector
    def collect_dhcp(col: InternetBoxCollector) -> None:
        stats = json.loads(client.dhcp.stats()).get("status", {})
        for field in ("Discover", "Request", "Decline", "Release", "Inform"):
            if field in stats:
                col.update_counter(
                    name="internetbox_dhcp_messages_received",
                    value=stats[field],
                    labels={"type": field.lower()},
                    description="DHCP messages of this type the Internet Box received from devices since it last booted",
                )
        for field in ("Offer", "ACK", "NAK"):
            if field in stats:
                col.update_counter(
                    name="internetbox_dhcp_messages_sent",
                    value=stats[field],
                    labels={"type": field.lower()},
                    description="DHCP answers of this type the Internet Box sent to devices since it last booted",
                )
        if "CorruptPackets" in stats:
            col.update_counter(
                name="internetbox_dhcp_corrupt_packets",
                value=stats["CorruptPackets"],
                labels=None,
                description="DHCP messages the Internet Box couldn't read since it last booted",
            )
        if "TxFailure" in stats:
            col.update_counter(
                name="internetbox_dhcp_send_failures",
                value=stats["TxFailure"],
                labels=None,
                description="DHCP answers the Internet Box couldn't send since it last booted",
            )
        if "SecondServerDetected" in stats:
            col.update_gauge(
                name="internetbox_dhcp_second_server_detected",
                value=1 if stats["SecondServerDetected"] else 0,
                labels=None,
                description="Another DHCP server noticed on the home network (1) or not (0)",
            )

    # ── Crash Reports ───────────────────────────────────────────
    @collector.register_collector
    def collect_crash_reports(col: InternetBoxCollector) -> None:
        data = json.loads(client.oops_tracker.status())
        col.update_gauge(
            name="internetbox_crash_report_count",
            value=data["status"]["Count"],
            labels=None,
            description="Number of crash reports collected by the Internet Box",
        )

    # ── Logins ───────────────────────────────────────────
    @collector.register_collector
    def collect_logins(col: InternetBoxCollector) -> None:
        counts = json.loads(client.user_management.login_counters()).get("status", {})
        if "LoginSuccessCounter" in counts:
            col.update_counter(
                name="internetbox_login_successes",
                value=counts["LoginSuccessCounter"],
                labels=None,
                description="Logins to the Internet Box, the exporter's own included",
            )
        if "LoginFailureCounter" in counts:
            col.update_counter(
                name="internetbox_login_failures",
                value=counts["LoginFailureCounter"],
                labels=None,
                description="Logins to the Internet Box with a wrong password",
            )

    # ── Boots ───────────────────────────────────────────
    @collector.register_collector
    def collect_boots(col: InternetBoxCollector) -> None:
        data = json.loads(client.nmc.reboot_info())
        col.update_counter(
            name="internetbox_boots",
            value=data["status"]["BootCounter"],
            labels=None,
            description="Times the Internet Box has started, e.g. after a restart, a firmware upgrade or a power cut",
        )

    @collector.register_collector
    def collect_network_processor(col: InternetBoxCollector) -> None:
        data = _read_if_there(client.nmc.network_processor_health)
        if data is None:
            return
        status = data.get("status") or {}
        if "FailureCount" in status:
            col.update_counter(
                name="internetbox_network_processor_failures",
                value=status["FailureCount"],
                labels=None,
                description="Times the health monitor of the Internet Box's network processor, which forwards its traffic, found it failing",
            )
        if "RebootCount" in status:
            col.update_counter(
                name="internetbox_network_processor_reboots",
                value=status["RebootCount"],
                labels=None,
                description="Times the Internet Box restarted as its network processor failed",
            )

    @collector.register_collector
    def collect_uptime(col: InternetBoxCollector) -> None:
        data = json.loads(client.devices.info())
        col.update_gauge(
            name="internetbox_uptime_seconds",
            value=data["status"]["UpTime"],
            labels=None,
            description="Seconds since the Internet Box started",
        )

    # ── Memory ───────────────────────────────────────────
    memory = {
        "Total": ("internetbox_memory_total_bytes", "Memory (RAM) of the Internet Box, in bytes"),
        "Free": ("internetbox_memory_free_bytes", "Memory the Internet Box doesn't use, in bytes"),
        "Buffered": ("internetbox_memory_buffered_bytes", "Memory the Internet Box uses for buffers and frees when needed, in bytes"),
        "Cached": ("internetbox_memory_cached_bytes", "Memory the Internet Box uses to cache files and frees when needed, in bytes"),
    }

    @collector.register_collector
    def collect_memory(col: InternetBoxCollector) -> None:
        status = json.loads(client.devices.memory_status()).get("status", {})
        for field, (name, description) in memory.items():
            if field in status:
                # The router counts in KiB.
                col.update_gauge(name=name, value=status[field] * 1024, labels=None, description=description)

    # ── Port Forwarding Rules ───────────────────────────────────────────
    @collector.register_collector
    def collect_port_forwarding(col: InternetBoxCollector) -> None:
        data = json.loads(client.firewall.port_forwarding())
        col.update_gauge(
            name="internetbox_firewall_port_forwarding_rules_count",
            value=len(data.get("status", [])),
            labels=None,
            description="Number of port forwarding rules",
        )
        for rule in data.get("status", {}).values():
            col.update_gauge(
                name="internetbox_firewall_port_forwarding_rule_enabled",
                value=1 if rule["Status"] == "Enabled" else 0,
                labels={
                    "Id": rule["Id"].replace("webui_", ""),  # remove "webui_" prefix from rule ID for cleaner labels
                    "ExternalPort": rule["ExternalPort"],
                    "InternalPort": rule["InternalPort"],
                    "DestinationIPAddress": rule["DestinationIPAddress"],
                },
                description="Port forwarding rule enabled (1) or disabled (0)",
            )

    # ── LAN Ports ───────────────────────────────────────────
    @collector.register_collector
    def collect_lan_ports(col: InternetBoxCollector) -> None:
        for port_id in range(5):
            data = _read_if_there(functools.partial(client.lan.ethernet_port, port=port_id))
            if data is None:  # e.g. ETH4 on an Internet Box 2, which has ETH0 to ETH3
                continue
            port = data.get("status", {})
            labels = {
                "Name": port["Name"],
                "MaxBitRateSupported": str(port["MaxBitRateSupported"]),
                "PortState": port["PortState"],
                "CurrentDuplexMode": port["CurrentDuplexMode"],
            }
            col.update_gauge(
                name="internetbox_lan_port_active",
                value=1 if port["Active"] else 0,
                labels=labels,
                description="LAN port link status (1 for Up, 0 for Down)",
            )
            col.update_gauge(
                name="internetbox_lan_port_current_bitrate_mbps",
                value=port["CurrentBitRate"],
                labels=labels,
                description="LAN port current link speed in Mbps",
            )

    # ── VPN ───────────────────────────────────────────
    @collector.register_collector
    def collect_vpn(col: InternetBoxCollector) -> None:
        data = json.loads(client.vpn.servers_config())
        for server in data.get("data", {}).get("config", {}).get("Server", []):
            labels = {"server": server["Name"]}
            col.update_gauge(
                name="internetbox_vpn_server_enabled",
                value=1 if server["Enable"] else 0,
                labels=labels,
                description="VPN server enabled (1) or disabled (0)",
            )
            clients = server.get("Client", [])
            col.update_gauge(
                name="internetbox_vpn_clients_enabled_count",
                value=sum(1 for c in clients if c["Enable"]),
                labels=labels,
                description="Number of enabled VPN client accounts",
            )
            col.update_gauge(
                name="internetbox_vpn_clients_disabled_count",
                value=sum(1 for c in clients if not c["Enable"]),
                labels=labels,
                description="Number of disabled VPN client accounts",
            )
            col.update_gauge(
                name="internetbox_vpn_clients_connected_count",
                value=sum(1 for c in clients if c["Connected"]),
                labels=labels,
                description="Number of currently connected VPN clients",
            )

    # ── WireGuard ───────────────────────────────────────────
    @collector.register_collector
    def collect_wireguard(col: InternetBoxCollector) -> None:
        data = _read_if_there(client.wireguard.server_status)
        if data is None:
            return
        for key, server in data.get("status", {}).items():
            if not server:  # skip empty entries like "WireGuard.Server."
                continue
            alias = server.get("Alias", key)
            col.update_gauge(
                name="internetbox_wireguard_server_enabled",
                value=1 if server["Enable"] else 0,
                labels={"alias": alias, "listen_port": str(server["ListenPort"])},
                description="WireGuard server enabled (1) or disabled (0)",
            )

        data = json.loads(client.wireguard.clients())
        # Group clients by server ID (e.g. "WireGuard.Server.1.Client.2." → server "1")
        servers: dict[str, list[dict]] = {}
        for key, client_obj in data.get("status", {}).items():
            if not client_obj:
                continue
            # key format: "WireGuard.Server.<id>.Client.<id>."
            parts = key.split(".")
            server_id = parts[2] if len(parts) > 2 else "unknown"
            servers.setdefault(server_id, []).append(client_obj)

        for server_id, clients in servers.items():
            labels = {"server_id": server_id}
            col.update_gauge(
                name="internetbox_wireguard_clients_enabled_count",
                value=sum(1 for c in clients if c["Enable"]),
                labels=labels,
                description="Number of enabled WireGuard clients",
            )
            col.update_gauge(
                name="internetbox_wireguard_clients_disabled_count",
                value=sum(1 for c in clients if not c["Enable"]),
                labels=labels,
                description="Number of disabled WireGuard clients",
            )

    # ── VEIP (XGS-PON optical interface) ────────────────────────────
    @collector.register_collector
    def collect_veip(col: InternetBoxCollector) -> None:
        data = _read_if_there(client.sysbus.veip)
        veip = (data or {}).get("status", {})
        if not veip:
            return
        labels = {"name": veip["Name"], "pon_mode": veip["PonMode"], "serial_number": veip["SerialNumber"]}
        col.update_gauge(
            name="internetbox_veip_enabled",
            value=1 if veip["Enable"] else 0,
            labels=labels,
            description="VEIP interface enabled (1) or disabled (0)",
        )
        col.update_gauge(
            name="internetbox_veip_signal_rx_power_dBm",
            value=veip["SignalRxPower"] / 1000,
            labels=labels,
            description="VEIP optical receive power in dBm",
        )
        col.update_gauge(
            name="internetbox_veip_signal_tx_power_dBm",
            value=veip["SignalTxPower"] / 1000,
            labels=labels,
            description="VEIP optical transmit power in dBm",
        )
        col.update_gauge(
            name="internetbox_veip_downstream_max_rate_kbps",
            value=veip["DownstreamMaxRate"],
            labels=labels,
            description="VEIP downstream maximum rate in kbps",
        )
        col.update_gauge(
            name="internetbox_veip_upstream_max_rate_kbps",
            value=veip["UpstreamMaxRate"],
            labels=labels,
            description="VEIP upstream maximum rate in kbps",
        )
        col.update_gauge(
            name="internetbox_veip_downstream_curr_rate_kbps",
            value=veip["DownstreamCurrRate"],
            labels=labels,
            description="VEIP downstream current rate in kbps",
        )
        col.update_gauge(
            name="internetbox_veip_upstream_curr_rate_kbps",
            value=veip["UpstreamCurrRate"],
            labels=labels,
            description="VEIP upstream current rate in kbps",
        )

    # ── WAN traffic (cumulative counters for all internet traffic) ──────
    # Besides the bytes, getNetDevStats counts the packets, and those lost to errors or dropped.
    packet_counts = {
        "RxPackets": ("rx_packets", "Packets received"),
        "TxPackets": ("tx_packets", "Packets sent"),
        "RxErrors": ("rx_errors", "Packets received with errors"),
        "TxErrors": ("tx_errors", "Packets that failed to send"),
        "RxDropped": ("rx_dropped", "Received packets dropped"),
        "TxDropped": ("tx_dropped", "Packets dropped instead of sent"),
    }

    def update_packet_counters(col: InternetBoxCollector, prefix: str, stats: dict, labels: dict[str, str], where: str) -> None:
        for field, (suffix, what) in packet_counts.items():
            if field in stats:
                col.update_counter(name=f"{prefix}_{suffix}", value=stats[field], labels=labels, description=f"{what} {where}")

    def net_dev_stats(interface: str) -> dict:
        """The interface's traffic counters, or {} while it has no network device. An Internet Box 5 Pro had none for a
        Wi-Fi access point that's off, nor for veip0 without a fiber connection."""
        try:
            return json.loads(client.sysbus.net_dev_stats(interface)).get("status") or {}
        except requests.HTTPError as error:
            if _NOT_BOUND in _error_codes(error):
                return {}
            raise

    @collector.register_collector
    def collect_wan_traffic(col: InternetBoxCollector) -> None:
        interface = "veip0"
        stats = net_dev_stats(interface)
        # A router without veip0 has no fiber port, e.g. an Internet Box 2: its internet traffic is counted on the lowest
        # network device below the internet connection, e.g. eth0, its Ethernet WAN port.
        if not stats and _read_if_there(client.sysbus.veip) is None:
            found = client.sysbus._net_devices("data")
            if not found:
                return
            interface = found[-1]
            stats = net_dev_stats(interface)
        if not stats:
            return
        labels = {"interface": interface}
        col.update_counter(
            name="internetbox_wan_rx_bytes",
            value=stats["RxBytes"],
            labels=labels,
            description="Total bytes received from the internet (downloaded) since the Internet Box last booted",
        )
        col.update_counter(
            name="internetbox_wan_tx_bytes",
            value=stats["TxBytes"],
            labels=labels,
            description="Total bytes sent to the internet (uploaded) since the Internet Box last booted",
        )
        update_packet_counters(col, "internetbox_wan", stats, labels, "on the internet connection since the Internet Box last booted")

    # ── Internet connection ───────────────────────────────────────────
    @collector.register_collector
    def collect_wan_status(col: InternetBoxCollector) -> None:
        status = json.loads(client.nmc.wan_status(details=True)).get("data") or {}
        col.update_gauge(
            name="internetbox_wan_connected",
            value=1 if _has_internet(status) else 0,
            labels={"link_type": status.get("LinkType", ""), "protocol": status.get("Protocol", "")},
            description="Internet connection up (1) or down (0), as the web interface shows it",
        )

    # ── Wi-Fi traffic (cumulative counters per access point) ─────────
    @collector.register_collector
    @finds_wifi
    def collect_wifi_traffic(col: InternetBoxCollector) -> None:
        for name, (band, radio, guest) in wifi_access_points().items():
            if guest:
                continue
            stats = net_dev_stats(name)
            if not stats:
                continue
            labels = {"interface": name, "radio_id": _radio_id(radio), "band": band}
            col.update_counter(
                name="internetbox_wifi_rx_bytes",
                value=stats["RxBytes"],
                labels=labels,
                description="Total bytes received from Wi-Fi clients on this radio since the Internet Box last booted",
            )
            col.update_counter(
                name="internetbox_wifi_tx_bytes",
                value=stats["TxBytes"],
                labels=labels,
                description="Total bytes sent to Wi-Fi clients on this radio since the Internet Box last booted",
            )
            update_packet_counters(col, "internetbox_wifi", stats, labels, "on this radio since the Internet Box last booted")

    @collector.register_collector
    @finds_wifi
    def collect_wifi_guest_traffic(col: InternetBoxCollector) -> None:
        for name, (band, _, guest) in wifi_access_points().items():
            if not guest:
                continue
            stats = net_dev_stats(name)
            if not stats:
                continue
            labels = {"interface": name, "band": band}
            col.update_counter(
                name="internetbox_wifi_guest_rx_bytes",
                value=stats["RxBytes"],
                labels=labels,
                description="Total bytes received from guest Wi-Fi devices on this access point",
            )
            col.update_counter(
                name="internetbox_wifi_guest_tx_bytes",
                value=stats["TxBytes"],
                labels=labels,
                description="Total bytes sent to guest Wi-Fi devices on this access point",
            )
            update_packet_counters(col, "internetbox_wifi_guest", stats, labels, "on this guest Wi-Fi access point")

    association_counts = {
        "Success": ("internetbox_wifi_association_successes", "Times a device joined this Wi-Fi access point"),
        "Fail": ("internetbox_wifi_association_failures", "Attempts to join this Wi-Fi access point that failed"),
        "FailSecurity": (
            "internetbox_wifi_association_security_failures",
            "Attempts to join this Wi-Fi access point that failed the security check, e.g. with a wrong password",
        ),
        "Disconnect": ("internetbox_wifi_disconnections", "Times a device left this Wi-Fi access point"),
        "FastReconnects": ("internetbox_wifi_fast_reconnections", "Times a device joined this Wi-Fi access point again soon after leaving"),
    }

    @collector.register_collector
    @finds_wifi
    def collect_wifi_associations(col: InternetBoxCollector) -> None:
        for name, (band, _, _) in wifi_access_points().items():
            counts = json.loads(client.wifi.association_counts(name)).get("status", {})
            for field, (metric, description) in association_counts.items():
                if field in counts:
                    col.update_counter(name=metric, value=counts[field], labels={"interface": name, "band": band}, description=description)

    # ── Wi-Fi devices, per access point ─────────────────────────────
    station_counts = {
        "RxBytes": ("rx_bytes", "Bytes the access point received from the device since it joined"),
        "TxBytes": ("tx_bytes", "Bytes the access point sent to the device since it joined"),
        "RxPacketCount": ("rx_packets", "Packets the access point received from the device since it joined"),
        "TxPacketCount": ("tx_packets", "Packets the access point sent to the device since it joined"),
        "RxErrors": ("rx_errors", "Packets from the device received with errors since it joined"),
        "TxErrors": ("tx_errors", "Packets to the device that failed to send since it joined"),
        "Tx_Retransmissions": ("tx_retransmissions", "Packets the access point sent to the device again since it joined"),
        "Tx_RetransmissionsFailed": (
            "tx_retransmissions_failed",
            "Packets the access point sent to the device again without success since it joined",
        ),
        "Rx_Retransmissions": ("rx_retransmissions", "Packets the device sent to the access point again since it joined"),
    }

    @collector.register_collector
    @finds_wifi
    def collect_wifi_stations(col: InternetBoxCollector) -> None:
        for name, (band, radio, _) in wifi_access_points().items():
            try:
                stations = json.loads(client.wifi.station_stats(name)).get("status") or []
            except requests.HTTPError:
                # An Internet Box 2 has no station list for an access point on a radio that's missing ("NotPresent").
                if radio_up(radio):
                    raise
                continue
            for station in stations:
                # The list keeps devices that left, with the counts of their last connection.
                if not station.get("Active"):
                    continue
                mac = station.get("MACAddress", "")
                labels = {"interface": name, "band": band, "MAC": mac, "Name": device_names.get(mac, "")}
                for field, (suffix, description) in station_counts.items():
                    if field in station:
                        col.update_counter(
                            name=f"internetbox_wifi_station_{suffix}", value=station[field], labels=labels, description=description
                        )
                if "ConnectionDuration" in station:
                    col.update_gauge(
                        name="internetbox_wifi_station_connected_seconds",
                        value=station["ConnectionDuration"],
                        labels=labels,
                        description="Seconds since the device joined this access point",
                    )

    # ── DynDNS ───────────────────────────────────────────
    @collector.register_collector
    def collect_dyndns(col: InternetBoxCollector) -> None:
        for host in json.loads(client.dyndns.hosts()).get("status") or []:
            if not host.get("enable"):
                continue
            col.update_gauge(
                name="internetbox_dyndns_host_up_to_date",
                value=1 if host.get("status") == "UPDATED" else 0,
                labels={"service": host.get("service", ""), "hostname": host.get("hostname", ""), "status": host.get("status", "")},
                description="DynDNS host name the router has updated (1) or not (0), e.g. after an error or while DynDNS is off",
            )

    # ── Clock ───────────────────────────────────────────
    @collector.register_collector
    def collect_time(col: InternetBoxCollector) -> None:
        status = (json.loads(client.sysbus.time_status()).get("data") or {}).get("status")
        if status:
            col.update_gauge(
                name="internetbox_time_synchronized",
                value=1 if status == "Synchronized" else 0,
                labels=None,
                description="Router's clock synchronized with its time servers (1) or not (0)",
            )

    # ── Internet line drops ─────────────────────────────────────
    @collector.register_collector
    def collect_line_disconnections(col: InternetBoxCollector) -> None:
        status = json.loads(client.nmc.line_disconnections()).get("status", {})
        if "Count" in status:
            col.update_counter(
                name="internetbox_wan_line_disconnections",
                value=status["Count"],
                labels=None,
                description="Times the internet line went down at the physical layer, e.g. the fiber's light signal, as the router counts them",
            )

    # ── Telephony ───────────────────────────────────────────
    @collector.register_collector
    def collect_phone_lines(col: InternetBoxCollector) -> None:
        for trunk in json.loads(client.voice.trunks()).get("status") or []:
            if trunk.get("signalingProtocol") != "SIP":
                continue
            for line in trunk.get("trunk_lines", []):
                # Like the web interface: lines that are off aren't a problem.
                if line.get("enable") == "Enabled":
                    col.update_gauge(
                        name="internetbox_phone_line_up",
                        value=1 if line.get("status") == "Up" else 0,
                        labels={"line": line.get("name", "")},
                        description="Phone line working (1) or not (0), as the web interface shows it",
                    )

    @collector.register_collector
    def collect_phone_calls(col: InternetBoxCollector) -> None:
        calls = json.loads(client.voice.call_list()).get("status") or []
        counts = {"missed": 0, "incoming": 0, "outgoing": 0}
        unread = 0
        for call in calls:
            # How the web interface sorts the calls
            kind = "missed" if call.get("callType") == "missed" else "outgoing" if call.get("callOrigin") == "local" else "incoming"
            counts[kind] += 1
            if kind == "missed" and call.get("viewed") is False:
                unread += 1
        for kind, count in counts.items():
            col.update_gauge(
                name="internetbox_phone_calls", value=count, labels={"type": kind}, description="Calls of this type in the call list"
            )
        col.update_gauge(
            name="internetbox_phone_missed_calls_unread",
            value=unread,
            labels=None,
            description="Missed calls not marked as read: the number the web interface shows",
        )


def _has_internet(wan: dict) -> bool:
    """Whether nmc.wan_status(details=True)'s data shows a working internet connection, the way the web UI decides it."""
    state = wan.get("ConnectionState")
    up = state in ("Bound", "Connected") or (state == "Renewing" and wan.get("Protocol") == "dhcp")
    return up and wan.get("LinkState") == "up" and wan.get("IPAddress") != "0.0.0.0"
