# Exporter

The exporter exposes router metrics in [Prometheus](https://prometheus.io/) format on port `9101`.
Only a sample of metrics are currently implemented - contributions are welcome!

It needs the router password (`IB_PASSWORD`, see [Environment variables](reference/environment-variables.md)), and stops straight away if it's missing or the router refuses it. If the router can't be reached, e.g. while it restarts, the exporter keeps trying.

## Running it

**with uv / pip**:

```sh
ibox export
```

**with Docker Compose**:

Set environment variables in [`docker-compose.yml`](https://github.com/oregonpillow/pyinternetbox/blob/master/docker-compose.yml), then:

```sh
docker compose up -d
```

Images are published to Docker Hub as [`oregonpillow/pyinternetbox`](https://hub.docker.com/r/oregonpillow/pyinternetbox):

| **Tag**        | **Contents**                                     |
| -------------- | ------------------------------------------------ |
| `latest`       | Most recent release                              |
| `X.Y.Z`, `X.Y` | A specific release / the latest patch of a minor |
| `edge`         | Latest commit on `master` (may be unstable)      |

Metrics will be available at `http://localhost:9101/metrics`.

example Prometheus config:

```yaml
scrape_configs:
  - job_name: "pyinternetbox"
    scrape_interval: 30s
    metrics_path: /metrics
    static_configs:
      - targets: ["localhost:9101"]
```

## Traffic metrics: which one to use

The router exposes several traffic figures that look similar but measure different things. `rx`/`tx` are from the
**router's point of view**: `rx` is what the router _received_ on that interface, `tx` is what it _sent_. The per-device
totals are the exception: their `rx`/`tx` are from the **device's point of view**.

| Metric                                                                                    | Interface                                                  | What it counts                                                                                                                 | `rx` means                               | `tx` means                                 | Type                                  | Includes wired devices  | Includes traffic between home devices |
| ----------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------- | ------------------------------------------ | ------------------------------------- | ----------------------- | ------------------------------------- |
| `internetbox_wan_rx_bytes_total` / `internetbox_wan_tx_bytes_total`                       | `veip0` (XGS-PON fibre, WAN)                               | All traffic between your home and the internet, from every device                                                              | **Downloaded** from the internet         | **Uploaded** to the internet               | Counter (bytes since router boot)     | ✅                      | ❌                                    |
| `internetbox_wifi_rx_bytes_total` / `internetbox_wifi_tx_bytes_total`                     | `wl0` (5 GHz), `wl1` (2.4 GHz)                             | All traffic over the Wi-Fi on each band, to the internet _and_ to other devices at home. The guest Wi-Fi's has its own metrics | Sent **by Wi-Fi devices** (their upload) | Sent **to Wi-Fi devices** (their download) | Counter (bytes since router boot)     | ❌                      | ✅ (Wi-Fi devices only)               |
| `internetbox_wifi_guest_rx_bytes_total` / `internetbox_wifi_guest_tx_bytes_total`         | The guest Wi-Fi's access points, e.g. `wlguest2` (2.4 GHz) | All traffic over the guest Wi-Fi                                                                                               | Sent **by guest Wi-Fi devices**          | Sent **to guest Wi-Fi devices**            | Counter (bytes)                       | ❌                      | –                                     |
| `internetbox_device_rx_bandwidth_last{day,week,month}_bytes` / `…_tx_…`                   | Per device (router device list)                            | The router's own per-device usage over a **rolling** window (last 24 h / 7 d / 30 d), recalculated about every 10 minutes      | **Downloaded** by the device             | **Uploaded** by the device                 | Gauge (rolling total, goes up & down) | ❌ (Wi-Fi devices only) | ❓ not verified                       |
| `internetbox_veip_downstream_curr_rate_kbps` / `internetbox_veip_upstream_curr_rate_kbps` | `veip0` (XGS-PON fibre, WAN)                               | The **link speed** the fibre connection is synced at (capacity), not traffic. Constant unless the link resyncs                 | –                                        | –                                          | Gauge (kbps)                          | –                       | –                                     |

Notes:

- **"How much did I download today?"** → `increase(internetbox_wan_rx_bytes_total[<seconds since midnight>s])`.
- **"How fast am I downloading right now?"** → `rate(internetbox_wan_rx_bytes_total[5m]) * 8` (bits per second). The
  `veip_*_curr_rate_kbps` metrics stay at the line speed (e.g. ~10 Gbit/s) no matter how much you download.
- **Wired traffic between home devices is not measured anywhere**: it is switched by the router's Ethernet switch and
  never counted, and per-port Ethernet counters (`eth0`-`eth4`) are not accessible with the `admin` user (HTTP 401).
- The router's `bridge` interface is **not** exported: it only sees traffic routed through the router (i.e. internet
  traffic, counted again from the LAN side with `rx`/`tx` swapped), so it duplicates the WAN counters.
- Counters restart from zero when the Internet Box reboots; Prometheus' `rate()` and `increase()` handle this.
- The internet connection, the Wi-Fi and the guest Wi-Fi also count packets, and the packets they lost: replace
  `bytes` in their metrics' names with `packets`, `errors` (packets with errors, or that failed to send) or `dropped`,
  e.g. `internetbox_wan_rx_dropped_total` or `internetbox_wifi_tx_errors_total`.
- The guest Wi-Fi's traffic isn't in the Wi-Fi metrics. The internet traffic includes it.
- The per-device rolling totals are only reported for Wi-Fi devices, the guest Wi-Fi's included. Their `rx` is what the
  device downloaded: it matches the `RxBytes` of the device's event log (`ibox events log <mac>`), which is what the
  access point sent to the device. The three totals change together, about every 10 minutes (sometimes 20), and can run
  up to a quarter of an hour behind. Now and then the last day's total drops by about half for one update, then comes
  back.

## DNS query metrics

The router answers the DNS queries of devices that use it as their DNS server (the default). It answers some itself and
passes the rest on to its DNS servers (your provider's, or those set with `ibox dns set-upstream-servers`). All of these
are counters that count since the router last booted.

| Metric                                    | Labels   | What it counts                                                        |
| ----------------------------------------- | -------- | --------------------------------------------------------------------- |
| `internetbox_dns_local_answered_total`    |          | Queries the router answered itself, from its cache or its own records |
| `internetbox_dns_queries_forwarded_total` |          | Queries the router passed on to a DNS server                          |
| `internetbox_dns_cache_inserted_total`    |          | Answers added to the router's DNS cache                               |
| `internetbox_dns_cache_live_freed_total`  |          | Answers dropped from the cache before they expired, to make room      |
| `internetbox_dns_queries_sent_total`      | `server` | Queries sent to that DNS server                                       |
| `internetbox_dns_queries_failed_total`    | `server` | Queries to that DNS server that failed                                |
| `internetbox_dns_queries_retried_total`   | `server` | Queries to that DNS server that were retried                          |

- **"Is my DNS server failing?"** → `increase(internetbox_dns_queries_failed_total[1h]) > 0`.
- The two cache counters stay at 0 while the router's DNS cache is off (see `ibox dns cache`).
- The router also reports `dns_auth_answered`, `fallback` and `dns_queries_failed_or_retried`. They aren't exported: the
  first two are unclear (always 0 so far), and the last is just failed + retried.

## Restart metrics

`internetbox_boots_total` counts how often the router has started: after a restart, a firmware upgrade or a power cut.
`internetbox_uptime_seconds` is the time since it last started.

- **"Did the router restart in the last day?"** → `increase(internetbox_boots_total[1d]) > 0`.
- `ibox nmc reboot-history` shows when and why it started the last 10 times.

## Router metrics

| Metric                              | Labels                  | What it shows                                                                                                                                      |
| ----------------------------------- | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `internetbox_wan_connected`         | `link_type`, `protocol` | 1 while the internet connection is up, as the web interface shows it: the line is up and the router has its address from the provider, 0 otherwise |
| `internetbox_memory_total_bytes`    |                         | The router's memory (RAM)                                                                                                                          |
| `internetbox_memory_free_bytes`     |                         | Memory the router doesn't use                                                                                                                      |
| `internetbox_memory_buffered_bytes` |                         | Memory the router uses for buffers, and frees when needed                                                                                          |
| `internetbox_memory_cached_bytes`   |                         | Memory the router uses to cache files, and frees when needed                                                                                       |

- **"Is the internet down?"** → `internetbox_wan_connected == 0`. `internetbox_device_internetbox_gpon_up_state` only
  shows whether the fiber line is up.
- **"How much memory does the router use?"** →
  `internetbox_memory_total_bytes - internetbox_memory_free_bytes - internetbox_memory_buffered_bytes - internetbox_memory_cached_bytes`.

## Device metrics

| Metric                                                                                    | Labels                                     | What it shows                                                                                                                                                   |
| ----------------------------------------------------------------------------------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `internetbox_device_active`                                                               | The device's, e.g. `Name`, `Key` and `MAC` | 1 while a device on the home network is connected, 0 after it left                                                                                              |
| `internetbox_devices_connected`                                                           | `interface`                                | The devices connected through an Ethernet port, e.g. `ETH4`, the Wi-Fi (`wl0`, `wl1`) or the guest Wi-Fi (`wlguest2`). 0 if only devices that left last used it |
| `internetbox_device_wifi_downlink_rate_kbps` / `internetbox_device_wifi_uplink_rate_kbps` | The device's, `band`, `standard`           | The speed of a Wi-Fi device's link, from the router to the device and back, when data last went that way, in kbps. Not its traffic                              |

- **"How many devices are online?"** → `sum(internetbox_devices_connected)`.
- **"Is the printer offline?"** → `internetbox_device_active{Name="printer"} == 0`.
- Devices behind a switch count on the port the switch is plugged into.
- `band` is e.g. `5GHz`, and `standard` the Wi-Fi standard the device uses, e.g. `ax` for Wi-Fi 6.

## Wi-Fi join metrics

They count how often devices joined and left each access point: `interface` is e.g. `wl0`, or `wlguest2` for the guest
Wi-Fi, and `band` its band.

| Metric                                                 | What it counts                                                                                                                  |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `internetbox_wifi_association_successes_total`         | Devices joining                                                                                                                 |
| `internetbox_wifi_association_failures_total`          | Attempts to join that failed                                                                                                    |
| `internetbox_wifi_association_security_failures_total` | By the router's name for it, attempts that failed the security check, e.g. with a wrong password. Stayed 0 on an Internet Box 4 |
| `internetbox_wifi_disconnections_total`                | Devices leaving                                                                                                                 |
| `internetbox_wifi_fast_reconnections_total`            | Devices joining again soon after leaving                                                                                        |

- **"Do devices fail to join the Wi-Fi more than usual?"** → compare
  `increase(internetbox_wifi_association_failures_total[1d])` with the days before. Some failures happen anyway: an Internet
  Box 4 counted 19 on its 2.4 GHz access point in 2.5 days, and 4 on its 5 GHz one.
- The exporter looks up the access points when it starts, and again after the router answers one of these requests
  with an error.

## DHCP metrics

The router's DHCP server gives the devices on the home network their addresses. These counters count since the router
last started.

| Metric                                     | Labels | What it counts                                                                                                                                              |
| ------------------------------------------ | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `internetbox_dhcp_messages_received_total` | `type` | Messages from devices: `discover` and `request` ask for an address, `release` gives one back, `decline` reports one in use, `inform` asks for settings only |
| `internetbox_dhcp_messages_sent_total`     | `type` | The router's answers: `offer` and `ack` give an address, `nak` refuses one                                                                                  |
| `internetbox_dhcp_corrupt_packets_total`   |        | Messages the router couldn't read                                                                                                                           |
| `internetbox_dhcp_send_failures_total`     |        | Answers the router couldn't send                                                                                                                            |
| `internetbox_dhcp_second_server_detected`  |        | 1 if the router has noticed another DHCP server on the home network, e.g. a second router, which gives out addresses of its own; 0 otherwise                |

- **"Is there another DHCP server on my network?"** → `internetbox_dhcp_second_server_detected == 1`.
- **"Are devices refused addresses?"** → `increase(internetbox_dhcp_messages_sent_total{type="nak"}[1h]) > 0`.
- `ibox dhcp stats` also shows a few counts that aren't exported, e.g. BOOTP requests, and the average time devices took
  to get an address.

## Login metrics

| Metric                              | What it counts                                                              |
| ----------------------------------- | --------------------------------------------------------------------------- |
| `internetbox_login_successes_total` | Logins to the router, the exporter's own included: one each time it logs in |
| `internetbox_login_failures_total`  | Logins with a wrong password                                                |

- **"Is someone guessing the router's password?"** → `increase(internetbox_login_failures_total[1h]) > 0`. After 5
  wrong passwords in a row, the router blocks logins for a while.

## Guest Wi-Fi metrics

| Metric                                        | What it shows                                                                    |
| --------------------------------------------- | -------------------------------------------------------------------------------- |
| `internetbox_wifi_guest_enabled`              | 1 while the guest Wi-Fi is on, 0 while it's off                                  |
| `internetbox_wifi_guest_turns_off_in_seconds` | Seconds until the guest Wi-Fi turns itself off, or 0 if it stays on or it is off |

- **"Does the guest Wi-Fi turn off within 10 minutes?"** → `internetbox_wifi_guest_turns_off_in_seconds < 600 > 0`.
- The timer is set when the guest Wi-Fi is turned on for some hours, e.g. with
  `ibox wifi set-guest-enabled true --hours 3`. The router keeps counting it down after the guest Wi-Fi is turned off,
  so the metric is 0 then.

## Grafana dashboards

Dashboards can be found in the [Grafana folder](https://github.com/oregonpillow/pyinternetbox/tree/master/grafana).

![Grafana traffic dashboard](https://raw.githubusercontent.com/oregonpillow/pyinternetbox/master/grafana/internetbox4_2.jpg)
