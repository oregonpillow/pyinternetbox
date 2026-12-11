# Changelog

What's new in each release of pyinternetbox. The newest release comes first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- **Documentation**: the [library reference](https://oregonpillow.github.io/pyinternetbox/reference/library/) lists all of `InternetBoxClient`'s arguments, with `timeout` and `application_name`, and points to the `snapshot` and `watch` modules.

## [0.14.0] - 2026-12-11

`ibox watch` shows the devices that join or leave the home network as it happens, and the new, renamed and removed ones.

### Added

- **Watching devices**: `ibox watch` shows the devices that join or leave the home network as it happens, e.g. `Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)`, and the ones that are new, renamed or removed from the router's device list. It listens to the router's events, as the web interface does, with reads only, and logs in as `pyinternetbox-watch`, so it doesn't end the web interface's session. If the router stops answering, e.g. while it restarts, it keeps trying, and then shows what happened in between. `--json` prints each event as a line of JSON. In Python, it's `watch.events()`. It was tried on an Internet Box 5 Pro. See [Watching devices](https://oregonpillow.github.io/pyinternetbox/watch/).
- **Library**: `InternetBoxClient(application_name=...)` gives the session a name of its own. Logging in with a name ends the session that had it, and the default is the web interface's, `"webui"`.

## [0.13.0] - 2026-12-11

The exporter counts the failures of the router's network processor, with an alert for them.

### Added

- **Exporter**: `internetbox_network_processor_failures_total` counts the failures of the router's network processor, which forwards its traffic, as its health monitor finds them, and `internetbox_network_processor_reboots_total` the restarts after one. The new `InternetBoxNetworkProcessorFailed` alert in `prometheus/alerts.yml` fires for an hour after a failure. In the library, the health monitor is `nmc.network_processor_health()`, and `ibox nmc network-processor-health --check BufferAllocated`, `CpuRxDiscard` or `ErrorLog` shows one of its checks. An Internet Box 5 Pro counted no failures, so the metrics are untested with real ones.

## [0.12.0] - 2026-12-11

Save the router's settings in a snapshot, and see later which of them changed with `ibox diff`: after trying something out, after an AI app changed settings, or after a firmware update.

### Added

- **Snapshots**: `ibox snapshot before.json` saves the router's settings to a file, and `ibox diff before.json` shows which changed since, e.g. `~ wifi.radios["5GHz"].channel: 36 -> "auto"`. A snapshot has the settings pyinternetbox can change, from Wi-Fi to the firewall, read with reads only, and leaves out live values, such as connected devices. Passwords and keys show as `"<hidden>"` unless you give `--show-secrets`, and the file is only readable by you on Linux and macOS. `ibox diff before.json after.json` compares two snapshots, and `--json` prints the changes as JSON. In Python, they're `snapshot.take()`, `snapshot.diff()`, `snapshot.save()` and `snapshot.load()`. See [Snapshots](https://oregonpillow.github.io/pyinternetbox/snapshots/).

## [0.11.0] - 2026-12-11

Give a Wi-Fi radio by its band, e.g. `ibox wifi radio 2.4GHz`, which finds it on any model, whatever its number or name. The exporter shows when the router is too hot, with an alert for it, and `ibox debug save-log-file --wait 600` waits until the router has saved its log file.

### Added

- **Wi-Fi radios by band**: `wifi.radio()`, `spectrum_info()`, `scan()`, `power()`, `latest_power()` and `per_antenna_rssi()` take a radio's band, `"2.4GHz"`, `"5GHz"` or `"6GHz"`, which finds it on any model, e.g. `ibox wifi radio 2.4GHz` or `ibox wifi power 5GHz auto`. The numbers differ between models: radio 0 is 5 GHz on an Internet Box 4, but 2.4 GHz on an Internet Box 2. Numbers and names still work.
- **Exporter**: `internetbox_thermal_mitigation_active` is 1 while the router is too hot and its thermal mitigation is on, as its web interface warns, and the new `InternetBoxTooHot` alert in `prometheus/alerts.yml` fires after 5 minutes of it. An Internet Box 5 Pro reports its mitigation as `Monitoring` all the time, which counts as 0. The [exporter page](https://oregonpillow.github.io/pyinternetbox/exporter/#router-metrics) now also lists `internetbox_temperature_celsius`.
- **Log file**: `debug.save_log_file(wait=600)` and `ibox debug save-log-file --wait 600` wait until the router has saved the log file, which it does after answering: an Internet Box 5 Pro took 40 seconds, and an Internet Box 2 several minutes. If it isn't saved by then, the library raises `TimeoutError`, and the CLI says so. Without `--wait`, `ibox debug save-log-file` says how to see when it's saved: `ibox debug status` shows `"FileStatus": "Ready"`.

### Fixed

- **Documentation**: `mitigation.status()` says which status means the router is too hot: only `Mitigation`. An Internet Box 5 Pro answers `Monitoring`, and an Internet Box 4 `Disabled`, when it isn't. Also, an Internet Box 5 Pro reached by its name, `internetbox.swisscom.ch`, through another DNS server, e.g. a Pi-hole, answers at Swisscom's public addresses, but over IPv6 only the login worked: later requests got no answer. [Routers](https://oregonpillow.github.io/pyinternetbox/reference/models/#internet-box-4-and-5-pro-differences) says so, and so does the CLI when the router doesn't answer in time.

## [0.10.0] - 2026-12-11

Set a radio's transmit power to any level it supports, or to automatic, e.g. on an Internet Box 5 Pro, whose levels differ from an Internet Box 4's. The Internet Box 5 Pro's Grafana dashboard no longer replaces the Internet Box 4's, and the MCP server says when a router has no WireGuard.

### Upgrade notes

- `wifi.power()` and `ibox wifi power` refuse a level the radio doesn't support, with a `ValueError`, before sending anything, e.g. 0 on an Internet Box 5 Pro. The library sent any level before. `TransmitPowerSupported` in `wifi.radio()` lists a radio's levels.

### Changed

- `wifi.power()` and `ibox wifi power` take every level the radio supports, e.g. 5 to 100 in steps of 5 on an Internet Box 5 Pro, and `"auto"` to let the router choose, e.g. `ibox wifi power 0 auto`. The CLI took only 0, 25, 50, 75 and 100. An Internet Box 2's radio was set to automatic.

### Fixed

- **MCP server**: `remote_access` says WireGuard is "not on this router" on a router without it, e.g. an Internet Box 2, instead of showing errors.
- **Grafana**: the Internet Box 5 Pro dashboard, `Internetbox5pro.json`, has its own ID and title, "Internetbox 5 Pro". It had those of the `Internetbox` dashboard, so importing one replaced the other.

## [0.9.0] - 2026-12-10

pyinternetbox works on the Internet Box 2, which only serves plain HTTP: give its address with `http://`. The exporter works on routers without a fiber port, temperature sensors or WireGuard, such as the Internet Box 2, and the Internet Box 5 Pro has a Grafana dashboard.

### Added

- **Internet Box 2**: give its address with `http://`, e.g. `ibox -H http://192.168.1.1`, `IB_HOSTNAME=http://192.168.1.1` or `InternetBoxClient(hostname="http://192.168.1.1")`, for the CLI, the exporter, the MCP server and the library. It only serves plain HTTP: when a router given with `http://` refuses HTTPS, the library uses HTTP and warns that the password crosses the home network unencrypted. A router that serves HTTPS, e.g. an Internet Box 4 or 5 Pro, still gets HTTPS, also when given with `http://`. The CLI suggests `http://` when a router refuses HTTPS. Tested with firmware 14.40.10, except the tests that interrupt the network, e.g. Wi-Fi off and on. See [Routers](https://oregonpillow.github.io/pyinternetbox/reference/models/#internet-box-2) for what it doesn't have, e.g. LEDs, temperature sensors and WireGuard, and how its Wi-Fi radios are numbered.
- **Grafana**: a dashboard for the Internet Box 5 Pro, `Internetbox5pro.json` in the [Grafana folder](https://github.com/oregonpillow/pyinternetbox/tree/master/grafana).

### Fixed

- The exporter counts the internet traffic of a router without a fiber port, e.g. an Internet Box 2 connected by Ethernet, on its WAN port: `internetbox_wan_rx_bytes_total` and the other internet traffic metrics name it in their `interface` label, e.g. `eth0`. They were missing. A router with a fiber port still counts `veip0`.
- The exporter's `temperature`, `wireguard`, `veip` and `lan_ports` collectors no longer fail, with an error in the log every cycle, on a router without temperature sensors, WireGuard, a fiber port or a fifth Ethernet port, e.g. an Internet Box 2: they leave out those metrics. The `wifi_stations` collector no longer fails on an access point whose radio is off or missing, e.g. an Internet Box 2's 5 GHz radio that reported `NotPresent`: it leaves out that access point's devices.

## [0.8.0] - 2026-12-08

pyinternetbox works on the Internet Box 5 Pro, Swisscom's Wi-Fi 7 router: its 6 GHz Wi-Fi has settings of its own, each band can be turned on or off, and the exporter finds the radios and access points a router has. A new timeout option sets how long to wait for the router's answers.

### Upgrade notes

- `wifi.status()` and `ibox wifi status` log in, so they need the router's password, also on an Internet Box 4. Without logging in, an Internet Box 5 Pro only says whether Wi-Fi is up.
- `sysbus.time_status()` and `ibox sysbus time-status` only say whether the router's clock is synchronized, e.g. `{"status": null, "data": {"status": "Synchronized"}}`: read `data.status` instead of `status.Status`. The time servers are no longer in the answer. An Internet Box 5 Pro answered the former read with nothing.
- `ibox wifi set-wps-enabled` asks before it runs: add `--yes` in scripts. The MCP server offers `wifi.set_wps_enabled()` only with `--allow-disruptive`. Turning WPS on or off restarts an Internet Box 5 Pro's Wi-Fi: wireless devices lose their connection for about 10 seconds.

### Added

- **Internet Box 5 Pro**: tested with firmware 15.21.34. Reading and changing settings work, including Wi-Fi off and on, each band off and on, WPS on and off, channels, and a restart. The features added since 0.7.0 were tested on an Internet Box 5 Pro only. See [Routers](https://oregonpillow.github.io/pyinternetbox/reference/models/#internet-box-4-and-5-pro-differences) for what differs from the Internet Box 4, e.g. the 5 Pro's Wi-Fi 7 multi-link, and services it doesn't have.
- **6 GHz Wi-Fi**: on a router with 6 GHz Wi-Fi of its own, e.g. an Internet Box 5 Pro, change the 6 GHz network on its own, like the web interface's 6 GHz page: its name, password and visibility (`wifi.set_network(ssid="Home 6G", band="6GHz")`, `ibox wifi set-network --ssid "Home 6G" --band 6GHz`) and its channel (`wifi.set_channel("6GHz", 37, "160MHz")`, `wifi.search_channel("6GHz")`). The widths are the web interface's: 80 MHz, 160 MHz, or `Auto` for 160 or 320 MHz. The MCP server's `set_wifi_network` and `set_wifi_channel` take 6 GHz too.
- **Wi-Fi bands**: turn one band on or off, e.g. 6 GHz on an Internet Box 5 Pro, like each band's switch in the web interface (`wifi.set_band_enabled()`, `ibox wifi set-band-enabled 6GHz false`). The CLI asks before it turns a band off. On an Internet Box 5 Pro, a band that's off also turns off Wi-Fi 7 multi-link, and with 6 GHz off, 5 GHz took no devices after the router restarted until Wi-Fi was turned off and on again.
- **Wi-Fi radios by name**: `wifi.radio()`, `spectrum_info()`, `scan()`, `power()`, `latest_power()` and `per_antenna_rssi()` take a radio's name as well as its number, e.g. `ibox wifi radio rad6g0` for an Internet Box 5 Pro's 6 GHz radio. The numbers only fit the Internet Box 4's radios, `wifi0_bcm` and `wifi1_bcm`.
- **Timeout**: how long to wait for each answer from the router, 30 seconds by default: `InternetBoxClient(timeout=60)`, `ibox --timeout 60`, or `IB_TIMEOUT=60` for the library, the CLI, the exporter and the MCP server. Connecting still gives up after 5 seconds, and Wi-Fi scans, backups and restores keep their own, longer limits.
- **IPv6 prefix delegation**: the IPv6 prefixes the router has delegated to routers behind it, on an Internet Box 5 Pro (`dhcp.ipv6_prefix_leases()`, `ibox dhcp ipv6-prefix-leases`). `dhcp.ipv6_prefix_information()` now says what it returns: the home network's prefix and the delegated one.
- **Exporter**: the Wi-Fi radio metrics have a `band` label, e.g. `5GHz`, so Prometheus starts new series for them. See [Wi-Fi radio metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#wi-fi-radio-metrics).

### Changed

- **Wi-Fi settings**: on a router with 6 GHz Wi-Fi of its own, e.g. an Internet Box 5 Pro, `wifi.set_network(band="5GHz")` no longer changes the 6 GHz network too, as its web interface doesn't. On a router without, e.g. an Internet Box 4, it still gives the WLAN-Boxes' 6 GHz network the 5 GHz settings. Without `band`, all bands change, 6 GHz included.

### Fixed

- **Exporter**: the Wi-Fi radio and traffic metrics and `internetbox_time_synchronized` work on an Internet Box 5 Pro. The exporter finds the radios and access points the router has, instead of assuming the Internet Box 4's two. `radio_id` stays the radio's number on an Internet Box 4, e.g. `0`, and is the radio's name on other models, e.g. `rad6g0`. Radios that are off have only their settings.
- **Exporter**: the traffic of an access point that's off, e.g. the guest Wi-Fi's, and of the fiber interface while the fiber isn't connected no longer makes the `wifi_traffic`, `wifi_guest_traffic` and `wan_traffic` collectors fail: an Internet Box 5 Pro has no counters for them then. Temperatures below absolute zero are left out: an Internet Box 5 Pro reads -274 °C for a radio that's off.
- **Wi-Fi on an Internet Box 5 Pro**: `wifi.set_enabled(True)` turns Wi-Fi back on. Firmware 15.21.34 refuses `Status` as read-only, which left Wi-Fi off, so `set_enabled()` sends `TempEnable` instead where `wifi.status()` has it, like the web interface. `wifi.summary()` shows whether Wi-Fi and WPS are on, the MCP server's router overview whether Wi-Fi is on, and the Wi-Fi setters check the Wi-Fi's settings, now that `wifi.status()` logs in.
- **Wi-Fi scan**: `wifi.scan()` waits up to 2 minutes for the router's answer. An Internet Box 5 Pro takes 38 seconds to scan 6 GHz, so the scan always failed after the 30 seconds the library waits for other answers.
- **LEDs**: `led.party_time()` and `led.morse_code()` set the LEDs back to the brightness they had before, also when they're interrupted, instead of to 100.
- **Documentation**: an Internet Box 5 Pro answers before it switches Wi-Fi or the guest Wi-Fi on or off. `wifi.set_enabled()` and `set_guest_enabled()` say to wait until `wifi.summary()` shows the change before the next one: changes within seconds of each other left Wi-Fi in the wrong state. `wifi.power()` also sets the radio's on switch, so use it only on radios that are on.

## [0.7.0] - 2026-12-06

The exporter shows each Wi-Fi device's traffic and link quality, drops of the internet line, and whether the router's clock, DynDNS host names and phone lines work. It now also shows when it couldn't read part of the router, and comes with example Prometheus alerts. The MCP server's setup is documented for Claude, VS Code, Codex, Gemini CLI and Hermes Agent.

### Added

- **Exporter**: what each access point counts for each Wi-Fi device connected to it, the guest Wi-Fi's included: the bytes and packets sent and received, errors, packets sent again, and the time since the device joined, e.g. `internetbox_wifi_station_tx_bytes_total`, `internetbox_wifi_station_tx_retransmissions_total` or `internetbox_wifi_station_connected_seconds`. A high share of packets sent again shows a poor Wi-Fi link. The metrics carry the device's name and MAC address. Unlike the router's per-device totals over the last day, week and month, they update with every collection. See [Wi-Fi device metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#wi-fi-device-metrics).
- **Exporter**: whether each of its collectors, e.g. `devices`, could read the router the last time, and how long that took (`internetbox_exporter_collector_success`, `internetbox_exporter_collector_duration_seconds`). A collector that fails, e.g. while the router restarts, keeps its metrics' last values: these show which ones are out of date. See [Exporter health metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#exporter-health-metrics).
- **Exporter**: whether the router keeps each DynDNS host name up to date (`internetbox_dyndns_host_up_to_date`).
- **Exporter**: the phone, as the web interface shows it: whether each phone line that's on works (`internetbox_phone_line_up`), the calls in the call list by type, missed, incoming or outgoing (`internetbox_phone_calls`), and the missed calls not marked as read (`internetbox_phone_missed_calls_unread`).
- **Clock sync**: whether the router's clock is synchronized with its time servers (`sysbus.time_status()`, `ibox sysbus time-status`, and `internetbox_time_synchronized` in the exporter).
- **Internet line drops**: by the router's name for it, how often the internet line went down at the physical layer, e.g. the fiber's light signal (`nmc.line_disconnections()`, `ibox nmc line-disconnections`, and `internetbox_wan_line_disconnections_total` in the exporter).
- **Example alerts**: Prometheus alerting rules for the exporter's metrics in the repository's `prometheus/alerts.yml`, e.g. when the internet is down, the internet line dropped, the router restarted, someone used a wrong password or another DHCP server is on the home network. `prometheus/alerts.test.yml` tests them with promtool. See [Alerts](https://oregonpillow.github.io/pyinternetbox/exporter/#alerts).
- **Documentation**: how to add the MCP server to Claude Code, Claude Desktop, VS Code (GitHub Copilot), Codex, Gemini CLI and Hermes Agent, besides OpenCode. Each app has its own settings file, and its own way to pass the router password on to the server. See [MCP server](https://oregonpillow.github.io/pyinternetbox/mcp/#setup).

### Fixed

- **Documentation**: what `voice.trunks()` and `voice.call_list()` return: when the web interface shows a phone line as working, and a call as missed, incoming or outgoing. The exporter page no longer says it has only a sample of the metrics, and has example queries for the new metrics.

## [0.6.0] - 2026-12-06

The exporter shows much more: which devices are online, whether the internet connection is up, the router's uptime and memory, packet errors, the guest Wi-Fi's traffic, and how often devices join the Wi-Fi, ask for an address or log in to the router. The library and `ibox` can read those last counts too. See [Exporter](https://oregonpillow.github.io/pyinternetbox/exporter/) for what each metric shows, with example queries.

### Added

- **Exporter**: whether each device on the home network is connected (`internetbox_device_active`), how many devices are connected through each Ethernet port and Wi-Fi access point (`internetbox_devices_connected`), and the speed of each Wi-Fi device's link, with its band and Wi-Fi standard (`internetbox_device_wifi_downlink_rate_kbps`, `internetbox_device_wifi_uplink_rate_kbps`).
- **Exporter**: whether the internet connection is up, as the web interface shows it (`internetbox_wan_connected`), the time since the router started (`internetbox_uptime_seconds`) and its memory (`internetbox_memory_total_bytes`, `_free_bytes`, `_buffered_bytes`, `_cached_bytes`).
- **Exporter**: the packets the internet connection and the Wi-Fi sent and received, and those with errors or dropped, e.g. `internetbox_wan_rx_packets_total` or `internetbox_wifi_tx_errors_total`. The guest Wi-Fi's traffic has metrics of its own, with the same packet counts: `internetbox_wifi_guest_rx_bytes_total`, `internetbox_wifi_guest_tx_bytes_total` and the like.
- **Wi-Fi joins**: how often devices joined and left an access point, the guest Wi-Fi's included, and how often joining failed (`wifi.association_counts()`, `ibox wifi association-counts`). In the exporter: `internetbox_wifi_association_successes_total`, `_failures_total`, `_security_failures_total`, `internetbox_wifi_disconnections_total` and `internetbox_wifi_fast_reconnections_total`.
- **DHCP server counts**: the DHCP messages the router received and sent since it started, by type, the ones it couldn't read or send, and whether it has noticed another DHCP server on the home network, e.g. a second router (`dhcp.stats()`, `ibox dhcp stats`). In the exporter: `internetbox_dhcp_messages_received_total`, `internetbox_dhcp_messages_sent_total`, `internetbox_dhcp_corrupt_packets_total`, `internetbox_dhcp_send_failures_total` and `internetbox_dhcp_second_server_detected`.
- **Login counts**: the logins to the router that worked, the exporter's own included, and those with a wrong password (`user_management.login_counters()`, `ibox user-management login-counters`). In the exporter: `internetbox_login_successes_total` and `internetbox_login_failures_total`.

### Fixed

- **Documentation**: the exporter's `internetbox_wifi_rx_bytes_total` and `internetbox_wifi_tx_bytes_total` don't count the guest Wi-Fi's traffic, which goes through an access point of its own, e.g. `wlguest2`. Also the unit of `devices.memory_status()`: KiB.

## [0.5.0] - 2026-12-05

Requests sent at the same time, e.g. two MCP tool calls, no longer fail after the router has ended the session. See which addresses the router's DHCP server has given out, and in the exporter, whether the guest Wi-Fi is on and when it turns itself off. The MCP server shows the guest Wi-Fi's time left correctly, and leaves the neighbours' device details out of Wi-Fi scans.

### Upgrade notes

- The `requests.Session` in `SessionManager.session` (also the `session` of the library's groups, e.g. `client.wifi.session`) no longer holds the login: it keeps neither the session cookie nor the `Authorization` header. Requests sent with it directly aren't logged in: send them with `SessionManager.get()` or `post()`, which log in and send both. `SessionManager.context_id` can no longer be set.

### Added

- **DHCP leases**: the addresses the router's DHCP server has given out, on the home network or the guest Wi-Fi, with the time each lease has left (`dhcp.leases()`, `ibox dhcp leases`). A lease can hold an address that neither the fixed IP addresses nor the device list show, e.g. after a fixed IP address was deleted, and the router then refuses that address to other devices.
- **Exporter**: whether the guest Wi-Fi is on (`internetbox_wifi_guest_enabled`) and the seconds until it turns itself off (`internetbox_wifi_guest_turns_off_in_seconds`). See [Guest Wi-Fi metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#guest-wi-fi-metrics).

### Changed

- The MCP server leaves `VendorIEs` out of Wi-Fi scans: the raw data the neighbours' access points add about themselves, which can name their devices, makers, models and serial numbers. The library and `ibox wifi scan` keep it.

### Fixed

- **Sessions**: requests sent at the same time after the router had ended the session, e.g. two MCP tool calls, could fail with HTTP 401 "Permission denied": the router's answer to the ended session could delete the new session's cookie.
- **MCP server**: `wifi_overview` showed when the guest Wi-Fi turns itself off as `turns_off_after_hours`, which was really a Unix time, e.g. 1796179303, and went on showing it after the guest Wi-Fi was turned off. It now shows the time left as `turns_off_in`, e.g. "2 h 59 min", and only while the guest Wi-Fi is on.
- `wifi.set_network()` on a router without a main Wi-Fi network raises `ValueError` saying so, instead of an unclear error.
- Ports, IP protocol numbers, schedule times and the wait in the router's answer to wrong passwords only take the digits 0 to 9. Other digits, e.g. full-width ones, were read as numbers or failed with an unclear error, and an unreadable wait, e.g. `NaN`, sent the password again with the next request.
- `dns.set_device_servers_ipv6()` refuses an address with a zone, e.g. `fe80::1%eth0`: the zone names an interface of this computer, which the router and the devices don't have.
- **Documentation**: the guest Wi-Fi's timer (`wifi.activation_timer()`, `wifi.guest()`, `wifi.set_guest_enabled()`): the seconds left, which keep counting down after the guest Wi-Fi is turned off, and that the router refuses to read the timer once it has run out. Also what `wifi.scan()` returns, what a guest access point's `wifi.station_stats()` lists, that the lights are off below a brightness of 30 (`led.set()`), what a WireGuard client's `PublicKey` is (`wireguard.clients()`), what `firewall.set_port_forwarding()` and `enable_port_forwarding()` return, and that a deleted fixed IP address can stay leased to its device (`dhcp.delete_static_lease()`).

## [0.4.0] - 2026-12-01

Turn port forwarding rules on and off, and change a device's fixed IP address, in the library and as `ibox` commands. A wrong router password is sent only once, so a process that runs for long, e.g. the exporter, can't make the router block logins. A few methods now refuse changes that the router accepts but handles badly: see the upgrade notes.

### Upgrade notes

- `wifi.set_guest_enabled(True)` raises `ValueError` while Wi-Fi is off. The router used to turn all of Wi-Fi back on with the guest Wi-Fi, which takes about 20 seconds. Turn Wi-Fi on first with `wifi.set_enabled(True)`.
- The WireGuard VPN server and a port forwarding rule for its UDP port (51820 on an Internet Box 4) can't be on together, and the router doesn't reliably refuse it: the server or the rule may stop working without an error. `wireguard.set_server_enabled(True)`, and `wireguard.set_enabled(True)` when it would turn the server back on, raise `ValueError` while such a rule is on: turn the rule off first, e.g. with `firewall.enable_port_forwarding(name, False)`. While the server is on, `firewall.set_port_forwarding()` raises `ValueError` for such a rule: forward only TCP or another port, or turn the server off first.
- A password the router refused isn't sent again: after 5 wrong passwords in a row, the router blocks logins for a while. A client that was refused raises `LoginRefusedError` for every later request without asking the router. It used to try again with each request. Once the password is right, create a new client, or restart the MCP server.

### Added

- **Port forwarding**: turn a rule on or off by its name or ID, keeping its other settings, like its switch in the web interface (`firewall.enable_port_forwarding()`). As in the web interface, this also works for ports that devices opened themselves with UPnP.
- **Fixed IP addresses**: change the address reserved for a device, on the home network or the guest Wi-Fi (`dhcp.change_static_lease()`). The router refuses a second reservation for a device, so `add_static_lease()` can't. The MCP server's `set_fixed_ip` now also changes the fixed IP address a device already has, where it used to fail.
- **Wi-Fi**: `wifi.station_stats()` also takes an access point's name, e.g. `"wlguest2"` for the devices on the guest Wi-Fi, whose traffic `events.log()` doesn't have.
- **Logins**: `LoginRefusedError` when the router refuses the password or user name, and `LoginBlockedError` when it blocks logins after too many wrong passwords, with the seconds to wait in `wait`. Both are subclasses of `requests.HTTPError`, so code that catches that keeps working. The CLI, the exporter and the MCP server say how long to wait.
- **Documentation**: the [Routers](https://oregonpillow.github.io/pyinternetbox/reference/models/) page compares the hardware of the Internet Box 3, 4, 5 and 5 Pro, shows what an Internet Box 4 reports about itself, and lists the `ibox` commands that show your router's.

### Changed

- `wifi.set_network()` changes all bands at once, like the web interface. Changed one after the other, a computer on the Wi-Fi could lose its connection after the first band, and the others stayed as they were. On Wi-Fi, the router's answer may still not arrive, although the change was made. If the router refuses a band, the bands it accepted keep their new settings.
- `devices.remove()` also deletes the device's fixed IP address on the guest Wi-Fi, which the web interface leaves.

### Fixed

- **Exporter**: the descriptions of the per-device traffic totals (`internetbox_device_{rx,tx}_bandwidth_last{day,week,month}_bytes`) had their directions the wrong way round: `rx` is what the device downloaded, `tx` what it uploaded. The metrics are unchanged. [Traffic metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#traffic-metrics-which-one-to-use) now says that they change about every 10 minutes, not hourly, and that they include the guest Wi-Fi's devices.
- `wireguard.add_client()` no longer stores "None" as the router's LAN address in the client's data if the router doesn't give one.
- **Documentation**: [Without a password](https://oregonpillow.github.io/pyinternetbox/reference/without-password/) no longer lists `sysbus.net_dev_stats()`, which needs the password, and names `sysbus.gpio()` correctly. `events.poll()` answers after about 10 seconds without events, and the router closes its channel if it isn't polled for more than about 8 seconds. `events.log()` says what it holds and for which devices.

## [0.3.2] - 2026-11-22

A documentation site, with a reference of every library method. The library, the CLI, the exporter and the MCP server work as before, so nothing changes when you upgrade.

### Added

- **Documentation site** at <https://oregonpillow.github.io/pyinternetbox/>, for the version on PyPI. It has what the README used to explain: getting started, the exporter's metrics, the MCP server's setup, the environment variables and the contributor docs. It also has a reference of every library method, generated from the docstrings. The README is now a short overview that links to it, and so do the PyPI project page and `ibox mcp --help`.

## [0.3.1] - 2026-11-22

See how often and why the router restarted, in the library, as `ibox nmc` commands, in the exporter and in the MCP server, and the internet connection's MTU. The exporter now needs the router password, and the Docker image no longer runs as root: see the upgrade notes.

### Upgrade notes

- `ibox export`, and so the Docker image, needs the router password (`IB_PASSWORD` or `--password`). It stops straight away if the password is missing or the router refuses it. It used to keep running, with only the fiber connection's `internetbox_veip_*` metrics, and try to log in again every cycle. If the router can't be reached, e.g. while it restarts, the exporter starts anyway and keeps trying, as before.
- The Docker image runs as an unprivileged user (UID 10001) instead of root, which Kubernetes' `runAsNonRoot` accepts, and no longer contains pip or uv. The exporter needs no files, so nothing changes for it. Files you mount into the container, e.g. a backup for `ibox nmc restore`, must be readable by UID 10001, and images built on it can't install packages with pip.

### Added

- **Restarts**: how often the router has started (`nmc.reboot_info()`), and when and why it started and shut down the last 10 times, e.g. after a power cut, a firmware upgrade or `nmc.reboot()` (`nmc.reboot_history()`).
- **Internet connection**: its MTU, the largest packet it sends without splitting it (`nmc.wan_mtu()`).
- **Exporter**: how often the router has started (`internetbox_boots_total`), so `increase()` shows its restarts. See [Restart metric](https://oregonpillow.github.io/pyinternetbox/exporter/#restart-metric).
- **MCP server**: `router_overview` shows how often the router has started (`boots`).

### Removed

- `requirements.txt` and `requirements-dev.txt` in the repository. Install from a clone with `pip install -e .`, or `uv sync` for development.

## [0.3.0] - 2026-11-22

More of the router's settings, in the library and as `ibox` commands: Wi-Fi band steering and standards, the DNS servers the router asks, firewall extras such as IPv6 pinholes, device types and DNS names, and overriding a device's access schedule for now. The exporter adds DNS query counters. Existing code, commands and metrics keep working as before.

### Added

- **Wi-Fi**: turn band steering on or off (`wifi.set_steering_enabled()`), leave a device out of band steering or keep it on the router or a WLAN-Box (`wifi.set_device_steering()`), choose the newest Wi-Fi standard each band offers, e.g. Wi-Fi 6 instead of 7 (`wifi.set_standard()`), and whether WLAN-Boxes turn their Wi-Fi on and off with the router's (`wifi.set_wlan_box_sync()`).
- **DNS**: set the DNS servers the router itself asks, e.g. a Pi-hole, or go back to the internet provider's (`dns.set_upstream_servers()`), turn the DNS cache on or off (`dns.set_cache_enabled()`), and count the DNS queries the router answered (`dns.metrics()`).
- **Fixed IP addresses**: also on the guest Wi-Fi, with `pool="guest"` for `dhcp.static_leases()`, `add_static_lease()` and `delete_static_lease()` (`--pool guest` in the CLI). `dhcp.ipv6_server_status()` tells whether the DHCPv6 server runs.
- **Devices**: set a device's type, which picks its icon (`devices.set_type()`, with the web interface's types in `DEVICE_TYPES`), give it a different name in the router's DNS than the one the web interface shows (`devices.set_dns_name()`, `remove_dns_name()`), go back to the name it was found with (`devices.reset_name()`), set every device's traffic counters to 0 (`devices.reset_traffic_counters()`) and delete a Wi-Fi device's recent traffic readings, which the web interface draws its graphs from (`devices.clear_traffic_history()`).
- **Parental controls**: allow or block a device's internet access now, whatever its schedule says, e.g. for one more evening (`scheduler.override_device_schedule()`). The override lasts until it's set back to `"schedule"`, or with `until_next_change=True` until the schedule next switches the other way.
- **Firewall**: whether the router answers pings from the internet (`firewall.respond_to_ping()`, `set_respond_to_ping()`), forwarding whole IP protocols such as GRE to a device (`firewall.protocol_forwarding()`, `set_protocol_forwarding()`, `delete_protocol_forwarding()`), IPv6 pinholes (`firewall.ipv6_pinholes()`, `set_ipv6_pinhole()`, `delete_ipv6_pinhole()`), deleting all port forwarding rules at once (`firewall.delete_all_port_forwarding()`), and how the router presents itself to devices over UPnP (`firewall.upnp_description()`).
- **Remote access**: turn DynDNS on or off for all hosts at once (`dyndns.set_enabled()`), and WireGuard as a whole, which the web interface can't (`wireguard.set_enabled()`). Like the web interface, `wireguard.set_server_enabled(True)` and `add_client()` create the VPN server first on a router that doesn't have one yet.
- **Troubleshooting**: save a log file for technical support and a Wi-Fi debug snapshot on the router (`debug.save_log_file()`, `debug.save_wifi_logs()`). The log file stays on the router: on regular firmware it can't be downloaded, and the admin account can't delete it.
- **Exporter**: DNS query counts since the router last booted: how many queries the router answered itself or passed on, how many answers its DNS cache added or dropped to make room, and per DNS server how many queries it sent, failed or retried (`internetbox_dns_*_total`). See [DNS query metrics](https://oregonpillow.github.io/pyinternetbox/exporter/#dns-query-metrics).
- **CLI**: turning band steering on, changing a Wi-Fi standard or the DNS servers the router asks, deleting all port forwarding rules, resetting the traffic counters and turning WireGuard off ask for confirmation first, and so does the MCP server.
- **MCP server**: `lan_settings` also lists the guest Wi-Fi's fixed IP addresses, and `parental_controls` shows whether a device's schedule is overridden.

### Changed

- `devices.block()` also ends an override that allows the device's internet access (see `scheduler.override_device_schedule()`). Otherwise the device would stay unblocked.
- When WireGuard is turned off, `wireguard.set_server_enabled()` and `add_client()` say how to turn it on (`wireguard.set_enabled(True)`).

## [0.2.0] - 2026-11-20

pyinternetbox can now change the router's settings, like the switches and forms of the web interface: Wi-Fi, devices, parental controls, firewall, DNS, VPN and more. A new MCP server, `ibox mcp`, lets AI apps such as OpenCode look at the router and, if you allow it, manage it.

### Upgrade notes

- `security.gateway_status()` (`ibox security gateway-status`) is replaced by `security.home_security_status()` (`ibox security home-security-status`), which reads the Home Security status the web interface shows.
- `mst.set()` now needs the device's MAC address, and takes the daily time limits: `mst.set(mac, enable=True, minutes_per_day=None, allowed_time=None)`. It used to take no arguments and couldn't set anything.

### Added

- **Changing settings**, in the library and as CLI commands (`ibox <group> --help` lists them):
  - Wi-Fi: turn Wi-Fi and the guest Wi-Fi on or off (the guest Wi-Fi also for a number of hours), change network names, passwords and visibility, set the channel and channel width or let the router choose one, and turn WPS on or off or start pairing.
  - Devices: rename them, block or allow their internet access, wake them with Wake-on-LAN, or remove them from the device list.
  - Parental controls: a weekly internet access schedule per device, daily time limits (`mst.set()`, `mst.delete()`) and a Wi-Fi schedule.
  - Firewall: IPv4 and IPv6 levels, port forwarding rules, the DMZ, UPnP, and the custom firewall's rules and basic policy.
  - Home network: fixed IP addresses for devices, static routes, the DNS servers the router gives devices (IPv4 and IPv6), and emptying the DNS cache.
  - Remote access: DynDNS hosts, and the WireGuard VPN server and its clients. `wireguard.add_client()` returns the new client's configuration, with its private key.
  - Backups: save all settings to a file and restore them (`ibox nmc backup`, `ibox nmc restore`), or back them up to Swisscom (`ibox nmc backup-to-swisscom`).
  - Restarting the router (`ibox nmc reboot`), editing and deleting phone book contacts, deleting calls or clearing the call list, and 6 GHz Wi-Fi power saving.
- **Overviews**: `ibox devices summary` and `ibox wifi summary` (`devices.summary()`, `wifi.summary()`) give a short list of the devices and the Wi-Fi networks, and `firewall.custom_rules()` lists the custom firewall rules.
- **MCP server** for AI apps such as OpenCode or Claude Desktop: `ibox mcp`, installed with `pip install "pyinternetbox[mcp]"`. It's read-only unless started with `--allow-writes` or `--allow-disruptive`. Changes that cut connections ask you first, and passwords and keys stay hidden unless you add `--show-secrets`. `ibox mcp-exporter` collects its usage metrics for Prometheus. See [MCP server](https://oregonpillow.github.io/pyinternetbox/mcp/) for the setup.
- **CLI**: commands that cut connections, e.g. a restart, turning Wi-Fi off or a new Wi-Fi password, ask for confirmation first. Add `--yes` to skip the question in scripts. Lists can be given comma-separated (`ibox dns set-device-servers 1.1.1.1,9.9.9.9`) and other values as JSON.
- **Library**: `action(method)` tells whether a method only reads, changes settings, or cuts connections (`"read"`, `"write"` or `"disruptive"`), and `hide_secrets()` replaces passwords and keys in a response with `"<hidden>"`. `nmc.wan_status(details=True)` also returns the public IP addresses, the gateway and the provider's DNS servers.
- **For contributors**: `scripts/discover_endpoints.py` and [docs/API_MAP.md](https://github.com/oregonpillow/pyinternetbox/blob/master/docs/API_MAP.md) list every endpoint the web interface uses and every function the router offers, and which ones the library covers.

### Changed

- The library logs in again by itself when the router ends the session, e.g. after 10 minutes without requests on an Internet Box 4 or after a restart, and sends the request once more. The request used to fail with HTTP 401, and the exporter missed a collection.
- When the router refuses a request, the error message includes the router's reason, e.g. "Router says: Invalid port-range (InternalPort, ExternalPort)". The CLI shows these errors, and invalid input such as a malformed MAC address, as a short message instead of a traceback.
- `firewall.custom_rule()` takes an optional `chain` argument for the IPv6 rules.

### Fixed

- `dect.ringtone()` no longer makes the router drop the connection. The Internet Box 4 doesn't offer it (HTTP 404).

## [0.1.1] - 2026-11-19

### Fixed

- Requests time out instead of hanging when the router can't be reached, and the CLI explains connection, timeout and SSL errors instead of showing a traceback. With the default host, it explains how to check that `internetbox.swisscom.ch` reaches the router.

## [0.1.0] - 2026-11-19

First release: the Python library, the `ibox` CLI and a Prometheus exporter with Grafana dashboards, for Swisscom and Wingo Internet Box routers. Published on PyPI and as the Docker image `oregonpillow/pyinternetbox`.

[Unreleased]: https://github.com/oregonpillow/pyinternetbox/compare/v0.14.0...HEAD
[0.14.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/oregonpillow/pyinternetbox/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/oregonpillow/pyinternetbox/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/oregonpillow/pyinternetbox/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/oregonpillow/pyinternetbox/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/oregonpillow/pyinternetbox/releases/tag/v0.1.0
