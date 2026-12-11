# Snapshots

A snapshot saves the router's settings to a file, so you can later see what changed since: after trying something out, after an AI app changed settings through the [MCP server](mcp.md), after a firmware update, or to notice changes nobody told you about.

```sh
ibox snapshot before.json
# ... later
ibox diff before.json
```

```text
~ wifi.radios["5GHz"].channel: 36 -> "auto"
~ devices["AA:BB:CC:DD:EE:01"].type (Anna's laptop): "computer" -> "laptop"
+ devices["AA:BB:CC:DD:EE:03"]: {"name": "Pixel-7", "type": "smartphone"}
- dhcp.static_leases.default["AA:BB:CC:DD:EE:02"] (printer): "192.168.1.20"
4 changes since 2026-12-11T16:00:00+01:00.
```

In the changes:

- `+` is a setting that was added
- `-` is a setting that was removed
- `~` is a setting that changed

Changes that belong to a device give its name in brackets. The path is in the snapshot's `settings`, in `jq` notation: `jq '.settings.wifi.radios' before.json` shows the radios.

`ibox diff` reads the router's settings now, with reads only. To compare two snapshots instead, give both: `ibox diff before.json after.json`. `--json` prints the changes as JSON. The summary and notes go to stderr, so the changes on stdout can be piped.

`ibox snapshot` without a file prints the snapshot.

## What's in a snapshot

The settings pyinternetbox can change, read with reads only:

- **Wi-Fi**: on or off, WPS, each network's name, password, encryption and visibility, each band's switch, channel, channel width, transmit power and Wi-Fi standards, the guest Wi-Fi's switch, band steering and the devices left out of it, WLAN-Box sync, the Wi-Fi schedule and 6 GHz power saving
- **Devices**: their names, types and DNS names
- **Parental controls**: access schedules and daily time limits, which also show which devices are blocked
- **DHCP**: IP address reservations on the home and guest networks
- **DNS**: the servers the router asks, the servers for devices, and the DNS cache switch
- **DynDNS**: its switch and hosts
- **Firewall**: the levels, ping replies, UPnP, port forwarding (without the rules devices open themselves with UPnP), protocol forwarding, DMZ, IPv6 pinholes, custom rules and their basic actions
- **WireGuard**: its switch, the server and its clients
- **LEDs**: their brightness
- **Static routes** and the **phone book**

Live values aren't in it, such as which devices are connected, counters, or the channel the router picked when it chooses one itself. So two snapshots only differ where a setting changed. A snapshot also has the router's model and firmware: `ibox diff` says when the firmware changed.

Parts the router doesn't answer are left out, and `ibox snapshot` lists them, e.g. WireGuard and the LEDs on an Internet Box 2, which answers 404. `ibox diff` only compares parts both snapshots have, and lists the others.

Taking a snapshot takes a few seconds: about 50 requests, and one more for each device with a time limit.

## Passwords and keys

Passwords and keys, such as the Wi-Fi password, show as `"<hidden>"`, so a snapshot can be shared, e.g. in a bug report. It still shows your devices and how your network is set up, so `ibox snapshot` saves it to a file only you can read (mode 600 on Linux and macOS).

With `--show-secrets`, the snapshot keeps them, and `ibox diff` sees when they change: comparing it with the router reads them too. `ibox diff` then says that a password changed, as `"<hidden>" -> "<hidden>"`, and shows the passwords themselves only with `ibox diff --show-secrets`.

## Not a backup

A snapshot can't be loaded back into the router. To save all settings and restore them, use the router's own backup: `ibox nmc backup > internetbox.cfg` and `ibox nmc restore internetbox.cfg`. Its file isn't meant to be read, though: a snapshot shows what changed.

## In Python

```python
from internetbox_client import InternetBoxClient, snapshot

with InternetBoxClient() as ibox:
    before = snapshot.take(ibox)
    ibox.led.set("Status", 50)
    for change in snapshot.diff(before, snapshot.take(ibox)):
        print(change)  # ~ led.status_brightness: 100 -> 50
```

`snapshot.save()` and `snapshot.load()` write and read the files that `ibox snapshot` saves.

<!-- prettier-ignore-start -->

::: internetbox_client.snapshot.take
    options:
      show_root_heading: true
      heading_level: 3

::: internetbox_client.snapshot.diff
    options:
      show_root_heading: true
      heading_level: 3

::: internetbox_client.snapshot.Change
    options:
      show_root_heading: true
      heading_level: 3

::: internetbox_client.snapshot.save
    options:
      show_root_heading: true
      heading_level: 3

::: internetbox_client.snapshot.load
    options:
      show_root_heading: true
      heading_level: 3

<!-- prettier-ignore-end -->
