# Watching devices

`ibox watch` shows the devices that join or leave the home network as it happens, and the ones that are new, renamed or removed from the router's device list:

```sh
ibox watch
```

```text
Watching the router's devices. Ctrl-C stops.
2026-12-11 17:10:51  New device: Device-112 joined on ETH4 (AA:BB:CC:DD:EE:04)
2026-12-11 17:15:09  Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)
2026-12-11 17:22:32  printer is now called office printer (AA:BB:CC:DD:EE:03, 192.168.1.40)
2026-12-11 18:40:12  Anna's phone left (AA:BB:CC:DD:EE:01, 192.168.1.23)
```

It reads the router's device list, then listens to the router's events about it, as the web interface does, with reads only. A device "joins" and "leaves" when the router's device list shows it as connected or not, as in `ibox devices get`. It was tried on an Internet Box 5 Pro.

`--json` prints each event as a line of JSON:

<!-- prettier-ignore -->
```json
{"time": "2026-12-11T17:15:09+01:00", "kind": "joined", "device": "AA:BB:CC:DD:EE:01", "name": "Anna's phone", "where": "Wi-Fi 5GHz", "ip": "192.168.1.23"}
```

`kind` is `joined`, `left`, `new` (a device the router hadn't seen before joined), `renamed` (with `old_name`), `removed`, `lost` (with `reason`) or `back`. `where` is the Wi-Fi band, e.g. `Wi-Fi 5GHz` or `guest Wi-Fi 2.4GHz`, or the Ethernet port, e.g. `ETH4`. A device that left keeps its last `where` and `ip`.

To pipe them to `jq`, e.g. for the new devices only:

```sh
ibox watch --json | jq --unbuffered 'select(.kind == "new")'
```

## When the router restarts

If the router stops answering, e.g. while it restarts, `ibox watch` says so and keeps trying, every 5 seconds at first, then less often, up to every minute. Once the router answers, it shows the devices that joined, left, were new, renamed or removed in between:

```text
2026-12-11 19:02:00  Lost the router: no answer in time. Trying again until it answers.
2026-12-11 19:04:10  The router answers again.
2026-12-11 19:04:10  Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)
```

`ibox watch` logs in as `pyinternetbox-watch`, so it doesn't end the web interface's session, nor the other way round.

## In Python

```python
from internetbox_client import InternetBoxClient, watch

with InternetBoxClient(application_name="pyinternetbox-watch") as ibox:
    for event in watch.events(ibox):
        print(event)  # Anna's phone joined on Wi-Fi 5GHz (AA:BB:CC:DD:EE:01, 192.168.1.23)
```

<!-- prettier-ignore-start -->

::: internetbox_client.watch.events
    options:
      show_root_heading: true
      heading_level: 3

::: internetbox_client.watch.Event
    options:
      show_root_heading: true
      heading_level: 3

<!-- prettier-ignore-end -->
