# Routers

## Supported models

| **Model**          | **Tested** | **Notes**                                                                                                                |
| ------------------ | ---------- | ------------------------------------------------------------------------------------------------------------------------ |
| Internet Box 2     | ✅         | Tested (firmware 14.40.10). Give its address with `http://`, and some services are missing: [see below](#internet-box-2) |
| Internet Box 3     | No         | Expected to work partially                                                                                               |
| Internet Box 4     | ✅         | Tested with version 0.7.0 (firmware 15.21.36). The features added since were tested on an Internet Box 5 Pro only        |
| Internet Box 5     | No         | Expected to work                                                                                                         |
| Internet Box 5 Pro | ✅         | Tested (firmware 15.21.34), with a few differences: [see below](#internet-box-4-and-5-pro-differences)                   |

To check your model run `ibox devices info`. Submit a PR if you have a model not listed here.

## Hardware

The Internet Boxes Swisscom has sold since 2019. Wingo uses the Internet Box 3 and 4 too. All four are made by Arcadyan, and run software by SoftAtHome, which also makes the software of Orange's Livebox. The web interface talks to the router through SoftAtHome's API, and so does this library.

|                       | **Internet Box 3**                                            | **Internet Box 4**                                | **Internet Box 5**                                | **Internet Box 5 Pro**                            |
| --------------------- | ------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------- |
| **Released**          | 2019                                                          | 2022                                              | 2025                                              | 2024                                              |
| **Arcadyan model**    | GRV951AZWAX34-A-LSW                                           | PRV65AX34AB-B-LSW                                 | unknown                                           | PRV65BE3448B-B-H1-LSW                             |
| **Reports itself as** | unknown                                                       | `IB4-00`                                          | unknown                                           | `IB5-P-00`                                        |
| **Copper line**       | ADSL, VDSL, G.fast                                            | –                                                 | ADSL, VDSL, G.fast                                | –                                                 |
| **Fibre line**        | 1 Gbit/s fibre module; 10 Gbit/s XGS-PON with the XGS-PON kit | 10 Gbit/s XGS-PON built in; 1 Gbit/s fibre module | 10 Gbit/s XGS-PON built in; 1 Gbit/s fibre module | 10 Gbit/s XGS-PON built in; 1 Gbit/s fibre module |
| **Ethernet ports**    | 1 × 2.5 Gbit/s, 4 × 1 Gbit/s                                  | 1 × 10 Gbit/s, 4 × 1 Gbit/s                       | 1 × 2.5 Gbit/s, 4 × 1 Gbit/s                      | 1 × 10 Gbit/s, 4 × 1 Gbit/s                       |
| **Wi-Fi**             | Wi-Fi 6                                                       | Wi-Fi 6                                           | Wi-Fi 7                                           | Wi-Fi 7                                           |
| **2.4 GHz**           | 3 × 3, 40 MHz, 860 Mbit/s                                     | 3 × 3, 40 MHz, 860 Mbit/s                         | 3 × 3, 1 Gbit/s                                   | 3 × 3, 1 Gbit/s                                   |
| **5 GHz**             | 4 × 4, 160 MHz, 4.8 Gbit/s                                    | 4 × 4, 160 MHz, 4.8 Gbit/s                        | 4 × 4, 5.8 Gbit/s                                 | 4 × 4, 5.8 Gbit/s                                 |
| **6 GHz**             | –                                                             | –                                                 | –                                                 | 4 × 4, 320 MHz, 11.5 Gbit/s                       |
| **Wi-Fi antennas**    | unknown                                                       | unknown                                           | 7                                                 | 11                                                |
| **Phone**             | 2 analog ports, DECT CAT-iq 2.0                               | 2 analog ports, DECT CAT-iq 2.0                   | 1 analog port, DECT CAT-iq 2.0                    | 1 analog port, DECT CAT-iq 2.0                    |
| **USB**               | USB 3.0                                                       | 1 × USB 3.0                                       | 1 × USB 3.0                                       | USB 3.0                                           |
| **Processor**         | unknown                                                       | unknown; Broadcom Wi-Fi                           | unknown                                           | unknown; Broadcom, says SoftAtHome                |
| **Memory**            | unknown                                                       | 1 GB                                              | unknown                                           | 2 GB                                              |
| **Power use**         | 10.1–11.6 W                                                   | 9.6–10.3 W                                        | 11.6–12 W                                         | 15.5–15.7 W                                       |
| **Power supply**      | 12 V, 3.2 A (38 W)                                            | 12 V, 3.2 A (38 W)                                | 12 V, 3.5 A (42 W)                                | 12 V, 3.5 A (42 W)                                |
| **Size**              | 33 × 213 × 237 mm                                             | 33 × 213 × 237 mm                                 | 33 × 211 × 233 mm                                 | 65 × 186 × 190 mm                                 |
| **Weight**            | 818 g                                                         | 865 g                                             | 860 g                                             | 1005 g                                            |

- **–**: the box doesn't have it
- **unknown**: no public source gives it
- **3 × 3, 4 × 4**: the Wi-Fi's antenna streams, sending × receiving
- **Mbit/s, Gbit/s** under Wi-Fi: the highest rate in theory, as Swisscom gives it

Notes:

- **Fibre**: the 1 Gbit/s fibre module plugs into a slot on the box. On the Internet Box 3, the XGS-PON kit replaces it for 10 Gbit/s.
- **6 GHz**: a WLAN-Box 3 adds 6 GHz Wi-Fi to the boxes without it, and every box extends its Wi-Fi with WLAN-Boxes (mesh).
- **Phone**: Swisscom gives CAT-iq 2.0 for the Internet Box 4, but the box itself reports CAT-iq 3.0 (`ibox dect standard-version`). Up to 5 HD-Phones connect to the DECT base.
- **USB**: for the Internet Box 3, sources differ between one and two USB ports.
- **Power use**: Swisscom's figure in normal use, with Wi-Fi, Ethernet and phone devices connected. It depends on the line, e.g. fibre or copper, so it's given from the lowest to the highest.
- **Weight**: the "module weight" in Swisscom's carbon footprint factsheets, which list the power supply separately.
- **Broadcom**: on the Internet Box 4, the Wi-Fi radios are called `wifi0_bcm` and `wifi1_bcm`, after Broadcom's driver. SoftAtHome says Swisscom's first Wi-Fi 7 box, the Internet Box 5 Pro, runs on Broadcom's chips. Its radios are called `rad2g0`, `rad5g0` and `rad6g0`.

## An Internet Box 4, as it reports itself

Read with this library from an Internet Box 4 with hardware version 4.3 and firmware 15.21.36:

- **Memory**: 1,001,700 kB, about 1 GB
- **Ethernet ports**: `ETH0` to `ETH3` at up to 1 Gbit/s, `ETH4` at up to 10 Gbit/s
- **Wi-Fi radios**:
  - `wifi0_bcm`: 5 GHz, 802.11a/n/ac/ax, channels up to 160 MHz
  - `wifi1_bcm`: 2.4 GHz, 802.11b/g/n/ax, channels up to 40 MHz
  - both: OFDMA, MU-MIMO and beamforming
- **Fibre line**: XGS-PON at 9.95 Gbit/s in each direction
- **Temperature sensors**: the processor, both Wi-Fi radios and the 10 Gbit/s Ethernet port
- **Position sensor**: an accelerometer, read by `ibox nmc orientation`
- **Phone**: 2 analog ports (`FXS1`, `FXS2`) and the DECT base, CAT-iq 3.0
- **USB**: 1 port

## An Internet Box 5 Pro, as it reports itself

Read with this library from an Internet Box 5 Pro with hardware version 3.1 and firmware 15.21.34:

- **Memory**: 2,032,500 kB, about 2 GB
- **Ethernet ports**: `ETH0` to `ETH3` at up to 1 Gbit/s, `ETH4` at up to 10 Gbit/s
- **Wi-Fi radios**:
  - `rad2g0`: 2.4 GHz, 802.11b/g/n/ax/be, channels up to 40 MHz
  - `rad5g0`: 5 GHz, 802.11a/n/ac/ax/be, channels up to 160 MHz
  - `rad6g0`: 6 GHz, 802.11ax/be, channels up to 320 MHz (160 MHz on firmware 15.10.20)
- **Wi-Fi access points**: `vap2g0priv`, `vap5g0priv` and `vap6g0priv`, and `vap2g0guest` for the guest Wi-Fi
- **Temperature sensors**: the processor and the three Wi-Fi radios. A radio that's off read -274 °C on firmware 15.10.20
- **Phone**: the DECT base, CAT-iq 3.0

The E2E tests pass: the read-only ones and those that change settings, including Wi-Fi off and on, each band off and on, WPS on and off, each band's channel and network settings, and a restart. Tests of what the box doesn't have are skipped: see the table below.

## Internet Box 4 and 5 Pro differences

Found with this library on an Internet Box 4 with firmware 15.21.36 and an Internet Box 5 Pro with firmware 15.21.34. Both run the same web interface (build 2638), so most differences come from the hardware. The library doesn't check the model: it asks the router, e.g. which radios it has, and whether `wifi.status()` has `TempEnable`. So the same code runs on both.

| **What**                                                                  | **Internet Box 4**                                                                                                | **Internet Box 5 Pro**                                                                                                                                                                                                                                                                                   |
| ------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Wi-Fi radios                                                              | `wifi0_bcm` (5 GHz), `wifi1_bcm` (2.4 GHz)                                                                        | `rad2g0`, `rad5g0`, `rad6g0`. Give them by band, e.g. `ibox wifi radio 6GHz`, or by name, e.g. `ibox wifi radio rad6g0`: the numbers, e.g. `ibox wifi radio 0`, are the Internet Box 4's                                                                                                                 |
| Wi-Fi access points                                                       | `wl0` (5 GHz), `wl1` (2.4 GHz), `wlguest2` for the guest Wi-Fi                                                    | `vap2g0priv`, `vap5g0priv`, `vap6g0priv`, `vap2g0guest` for the guest Wi-Fi                                                                                                                                                                                                                              |
| Wi-Fi on and off (`wifi.set_enabled()`)                                   | The router takes `Status`                                                                                         | The router refuses `Status` as read-only and takes `TempEnable`, like its web interface. The library sends whichever `wifi.status()` has                                                                                                                                                                 |
| Wi-Fi 7 multi-link (MLO)                                                  | –                                                                                                                 | The bands form one network. With a band off (`wifi.set_band_enabled()`), multi-link is off for all bands. With 6 GHz off, 5 GHz took no devices after a restart until Wi-Fi was turned off and on again. The web interface has no switch for it, and the router refuses `MLOEnable` to the admin account |
| 6 GHz network (`wifi.set_network()`, `set_channel()`)                     | Only with a WLAN-Box 3. Changing the 5 GHz network gives its 6 GHz network the same name, password and visibility | Its own name, password, visibility and channel, like its web interface's 6 GHz page: give `band="6GHz"`. Changing the 5 GHz network leaves it as it is                                                                                                                                                   |
| WPS on and off (`wifi.set_wps_enabled()`)                                 | Not checked                                                                                                       | Restarts the Wi-Fi a few seconds after the router answers: wireless devices lose their connection for about 10 seconds                                                                                                                                                                                   |
| Changes in quick succession (`wifi.set_enabled()`, `set_guest_enabled()`) | No problems seen                                                                                                  | The router answers before it switches. Turning Wi-Fi or the guest Wi-Fi off and on again within seconds left it in the wrong state, e.g. Wi-Fi off, and twice made Wi-Fi go down and up every minute for minutes                                                                                         |
| A radio that's off                                                        | –                                                                                                                 | Answers `wifi.spectrum_info()` and `wifi.latest_power()` with an error. On firmware 15.10.20, its access point had no traffic counters, and it read -274 °C                                                                                                                                              |
| Transmit power levels (`wifi.power()`)                                    | 0, 25, 50, 75 and 100, or automatic (`"auto"`)                                                                    | 5 to 100 in steps of 5, or automatic. Not 0                                                                                                                                                                                                                                                              |
| Wi-Fi scan (`wifi.scan()`)                                                | Under 30 seconds                                                                                                  | About 20 seconds on 2.4 GHz and 38 on 6 GHz. The library waits up to 2 minutes for a scan                                                                                                                                                                                                                |
| Position sensor (`nmc.orientation()`)                                     | ✅                                                                                                                | HTTP 404 (it answered on firmware 15.10.20)                                                                                                                                                                                                                                                              |
| Home security agent (`security.home_security_status()`)                   | ✅                                                                                                                | ✅ (HTTP 404 on firmware 15.10.20)                                                                                                                                                                                                                                                                       |
| MultipathTCP (`sysbus.multipath_tcp()`)                                   | ✅                                                                                                                | HTTP 404                                                                                                                                                                                                                                                                                                 |
| Mobile internet backup's devices (`wwan.device()`, `device_results()`)    | ✅                                                                                                                | HTTP 404                                                                                                                                                                                                                                                                                                 |
| By its name, through another DNS server, e.g. a Pi-hole                   | Not checked                                                                                                       | `internetbox.swisscom.ch` then leads to Swisscom's public addresses, where the box answers too, also from the home network. Over IPv4 everything worked. Over IPv6 the login worked, but later requests got no answer. Give its address instead, e.g. `--host 192.168.1.1`                               |

## Internet Box 2

Found with this library on an Internet Box 2 with firmware 14.40.10. It reports itself as `SG2-NP-00`, made by Askey, hardware version 2.6. The read-only E2E tests and those that change settings without interrupting the network were run. Wi-Fi off and on, channels and the other tests that interrupt the network were not.

- **HTTP only**: it serves its web interface and API over plain HTTP, and refuses HTTPS. Give its address with `http://`, e.g. `ibox -H http://192.168.1.1` or `IB_HOSTNAME=http://192.168.1.1`. The library then uses plain HTTP and warns that the password crosses the home network unencrypted. A router given with `http://` that serves HTTPS, e.g. an Internet Box 4, still gets HTTPS.
- **Missing** (HTTP 404): the LEDs, temperature sensors, WireGuard, the fibre port (`veip0`), `sysbus.gpio()`, `mitigation.status()`, `dect.ringtone()`, `nmc.orientation()` and the `security` group. The exporter leaves out their metrics.
- **Refused even to the admin account** (HTTP 401): `history.backup_entries()`, `history.upgrade_entries()`, `dhcp.ipv6_prefix_leases()` and `webui.release_notes()`.
- **Ethernet ports**: `ETH0` to `ETH3`, no `ETH4`. Connected to the internet by Ethernet, it counts the internet traffic on `eth0`, its WAN port, and the exporter reads it there.
- **Wi-Fi radios**: `wifi0_bcm` is 2.4 GHz and `wifi1_bcm` 5 GHz, the other way round from an Internet Box 4, so `ibox wifi radio 0` is 2.4 GHz. By band, `ibox wifi radio 2.4GHz` finds it on any model. The access points are `wl0` (2.4 GHz), `wl1` (5 GHz) and `wlguest2` for the guest Wi-Fi. On the box tested, the 5 GHz radio reported `NotPresent`, so only 2.4 GHz was tested.
- **Transmit power**: the 2.4 GHz radio's was `-1`, automatic, which `wifi.power("2.4GHz", "auto")` sets, or `ibox wifi power 2.4GHz auto`. Its levels are 0, 25, 50, 75 and 100, like an Internet Box 4's.
- **Log file**: after `debug.save_log_file()`, `debug.status()` took several minutes to show `"FileStatus": "Ready"`. `ibox debug save-log-file --wait 600` waits for it.

## Your router's hardware

| **What**                         | **Command**                                                                                                           |
| -------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Model, hardware and firmware     | `ibox devices info`                                                                                                   |
| Memory                           | `ibox devices memory-status`                                                                                          |
| An Ethernet port and its speed   | `ibox lan ethernet-port 4` (ports 0 to 4)                                                                             |
| A Wi-Fi radio                    | `ibox wifi radio 5GHz` (or `2.4GHz`, `6GHz`) on any model, or by number or name, e.g. `ibox wifi radio 0` or `rad6g0` |
| The Wi-Fi standards of each band | `ibox wifi steering-operating-standards`                                                                              |
| The fibre line                   | `ibox sysbus veip`                                                                                                    |
| Temperatures                     | `ibox temperature sensor`                                                                                             |
| Phone ports                      | `ibox voice handsets`                                                                                                 |
| DECT standard                    | `ibox dect standard-version`                                                                                          |
| Position sensor                  | `ibox nmc orientation` (not on an Internet Box 5 Pro with firmware 15.21.34)                                          |

If your box isn't in the table above, or something differs, please open an [issue](https://github.com/oregonpillow/pyinternetbox/issues) with what these commands show. Leave out the serial numbers and MAC addresses.

## Sources

- **All models**:
  - power use and power supplies: [energy consumption](https://www.swisscom.ch/en/residential/help/apps-and-services/energy-consumption.html) (Swisscom)
  - copper lines: [approved equipment list](https://www.swisscom.ch/content/dam/swisscom/de/ws/documents/D_BBCS-Dokumente/BBCS_CUG/e_bbcs_supporting-document_provedequipment.pdf) (Swisscom)
  - 6 GHz with a WLAN-Box: [WLAN-Box 3](https://www.swisscom.ch/en/residential/help/device/home-network/wlan-box3.html) (Swisscom)
  - SoftAtHome: [Internet Box 5 Pro](https://www.softathome.com/2024/11/27/swisscom-deploys-first-tri-band-wi-fi-7-home-gateway-in-switzerland-with-softathome/) and [Broadcom](https://www.softathome.com/2026/02/26/softathome-collaborates-with-broadcom-to-accelerate-wi-fi-8-roadmap-via-enhanced-prpl-integration/) (SoftAtHome)
  - Wingo: [Internet-Box hardware](https://www.wingo.ch/de/hilfe/internet-tv/internet-box-hardware) (Wingo)
- **Internet Box 3**:
  - [product page](https://web.archive.org/web/20250320044244/https://www.swisscom.ch/de/privatkunden/produkte/internetrouter/details.html/internet-box-3-ip-11039000) (archived, March 2025), [help page](https://www.swisscom.ch/en/residential/help/device/internet/internetbox3.html), [press release](https://www.swisscom.ch/de/about/news/2019/11/14-internet-box-3.html), [XGS-PON kit](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib3_xgs-pon-kit_en.pdf) (Swisscom)
  - [declaration of conformity](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib3_ce-doc_20230105.pdf) and [carbon footprint factsheet](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/pcf_factsheet_ib3.pdf) (Swisscom)
  - [Wi-Fi certificate](https://api.cert.wi-fi.org/api/certificate/download/public?variantId=15729) (Wi-Fi Alliance)
- **Internet Box 4**:
  - [product page](https://web.archive.org/web/20220126101935/https://www.swisscom.ch/de/privatkunden/produkte/internetrouter/details.html/internet-box-4-fibre-11050518) (archived, January 2022), [help page](https://www.swisscom.ch/en/residential/help/device/internet/internetbox4.html), [manual](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib4_a_fiber_11051369_07-23_en_web.pdf) (Swisscom)
  - [declaration of conformity](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib4_ce-doc_r3.pdf) and [carbon footprint factsheet](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/pcf_factsheet_ib4.pdf) (Swisscom)
  - [Wi-Fi certificate](https://api.cert.wi-fi.org/api/certificate/download/public?variantId=104576) (Wi-Fi Alliance)
  - "Reports itself as", memory and the Broadcom radio names: read from the router
- **Internet Box 5**:
  - [product page](https://www.swisscom.ch/de/privatkunden/produkte/internetrouter/details.html/internet-box-5-11063847), [help page](https://www.swisscom.ch/de/privatkunden/hilfe/geraet/internet/internetbox5.html) (Swisscom)
  - [declaration of conformity](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib5_ce-doc_2024-0730r1.pdf) and [carbon footprint factsheet](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/pcf_factsheet_ib5.pdf) (Swisscom)
- **Internet Box 5 Pro**:
  - [product page](https://www.swisscom.ch/de/privatkunden/produkte/internetrouter/details.html/internet-box-5-pro-11063851), [launch](https://www.swisscom.ch/de/about/news/2024/11/20-telco.html) (Swisscom)
  - [declaration of conformity](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/ib5_pro_ce-doc_2024-0920r1.pdf) and [carbon footprint factsheet](https://www.swisscom.ch/content/dam/assets/b2c/products/internet/help/pdf/pcf_factsheet_ib5pro.pdf) (Swisscom)
  - [Wi-Fi certificate](https://api.cert.wi-fi.org/api/certificate/download/public?variantId=133878) (Wi-Fi Alliance)
  - "Reports itself as", memory and the radio names: read from the router
