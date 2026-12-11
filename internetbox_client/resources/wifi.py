import contextlib
import itertools
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import requests

from internetbox_client.utils.APIClient import SCAN_TIMEOUT, APIClient
from internetbox_client.utils.helpers import normalize_mac
from internetbox_client.utils.labels import disruptive, write

# The web UI offers these 5 GHz channels, though the radio supports more. 52 to 112 are DFS channels.
_5GHZ_CHANNELS = (36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112)
# The web UI's channel widths. 5 GHz "Auto" is 80 or 160 MHz, 6 GHz "Auto" 160 or 320 MHz.
_BANDWIDTHS = {"2.4GHz": ("20MHz", "40MHz"), "5GHz": ("80MHz", "Auto"), "6GHz": ("80MHz", "160MHz", "Auto")}
# The Wi-Fi standards the web UI offers, by band and newest standard: 4 is its "Wi-Fi 4 and lower", 5 "Wi-Fi 5 and lower".
_STANDARDS = {
    "2.4GHz": {7: "b,g,n,ax,be", 6: "b,g,n,ax", 4: "b,g,n"},
    "5GHz": {7: "a,n,ac,ax,be", 6: "a,n,ac,ax", 5: "a,n,ac"},
    "6GHz": {7: "ax,be", 6: "ax"},
}
_STANDARD_FIELDS = {"2.4GHz": "Enabled24GHz", "5GHz": "Enabled5GHz", "6GHz": "Enabled6GHz"}
# getActivationTimer's error once the guest Wi-Fi's timer has run out: "Time left is not valid (<0)".
_TIMER_RAN_OUT = 1245187


def _check_ssid(ssid: str, network: str) -> None:
    """Raise unless the web UI would accept ssid as a network name."""
    if not re.fullmatch(r"[ -~]{2,32}", ssid):
        raise ValueError(f"The {network} name must be 2 to 32 letters, digits, spaces or symbols (no accents or emoji), got {ssid!r}")
    if ssid != ssid.strip(" "):
        raise ValueError(f"The {network} name must not start or end with a space, got {ssid!r}")


def _check_password(password: str, network: str) -> None:
    """Raise unless the web UI would accept password. The message never contains it."""
    if not re.fullmatch(r"[ -~]{12,63}", password):
        raise ValueError(f"The {network} password must be 12 to 63 letters, digits, spaces or symbols (no accents or emoji).")
    if not all(re.search(kind, password) for kind in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^a-zA-Z0-9]")):
        raise ValueError(
            f"The {network} password must contain a lower-case letter, an upper-case letter, a digit and a symbol such as - or !."
        )


def _password(access_point: dict) -> str | None:
    return (access_point.get("Security") or {}).get("KeyPassPhrase")


def _radio_name(mibs: dict, access_point: str) -> str | None:
    """The radio an access point runs on, e.g. "wifi0_bcm". RadioReference is empty, so it comes from "base"."""
    return next(iter(((mibs.get("base") or {}).get(access_point) or {}).get("LLIntf") or {}), None)


def _access_point(id: int | str) -> str:
    """An access point's name, e.g. "wl0", from its number or name."""
    name = f"wl{id}" if isinstance(id, int) or id.isdigit() else id
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError(f'An access point is a number or a name such as "wlguest2", got {id!r}')
    return name


def _radio_interface(id: int | str) -> str:
    """A radio's name, e.g. "wifi0_bcm", from its number or name."""
    name = f"wifi{id}_bcm" if isinstance(id, int) or id.isdigit() else id
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError(f'A radio is a band such as "5GHz", a number or a name such as "rad5g0", got {id!r}')
    return name


def _network_summary(network: str, access_point: dict) -> dict:
    security = access_point.get("Security") or {}
    return {
        "network": network,
        "band": access_point.get("Band"),
        "ssid": access_point.get("SSID"),
        "password": security.get("KeyPassPhrase"),
        "encryption": security.get("ModeEnabled"),
        "up": access_point.get("VAPStatus") == "Up",
        "visible": access_point.get("SSIDAdvertisementEnabled"),
        "channel": access_point.get("Channel"),
        "connected_devices": access_point.get("ActiveAssociatedDeviceNumberOfEntries"),
    }


def _check_changes(changed: dict, others: dict, ssid: str | None, password: str | None, network: str, other_network: str) -> None:
    """Raise if the web UI would refuse the new name or password for the changed access points. A value they all have
    already isn't checked, so current settings can always be written back."""
    if ssid is not None and any(access_point.get("SSID") != ssid for access_point in changed.values()):
        _check_ssid(ssid, network)
        if ssid in {access_point.get("SSID") for access_point in others.values()}:
            raise ValueError(f"The {network} name must be different from the {other_network} name.")
    if password is None:
        return
    if any((access_point.get("Security") or {}).get("ModeEnabled") == "None" for access_point in changed.values()):
        raise ValueError(f"The {network} has no encryption, so it has no password. Choose an encryption in the web UI first.")
    if any(_password(access_point) != password for access_point in changed.values()):
        _check_password(password, network)
        if password in {_password(access_point) for access_point in others.values()}:
            raise ValueError(f"The {network} password must be different from the {other_network} password.")


class Wifi(APIClient):
    """Query and configure Wi-Fi radios, SSIDs, guest networks, and band steering."""

    def status(self) -> str:
        """Get Wi-Fi status: whether Wi-Fi is on (Enable), whether the bands share their settings (ConfigurationMode)
        and whether WPS is on (WPSEnable).

        An Internet Box 4 answers in "data", an Internet Box 5 Pro in "status". Without logging in, the Internet Box 5
        Pro only answers Status, so this logs in.
        """
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Wifi:get", data)

    def summary(self) -> str:
        """A short overview of the Wi-Fi and guest Wi-Fi networks: name, password, channel and devices of each band.

        Each band's entry also has its encryption and whether it's up and visible. The overview also says whether Wi-Fi
        and WPS are on and whether the bands share their settings. The access points' full settings take about 60 KB in
        lan.mibs() and in guest_mibs().

        Returns:
            str: a JSON object, e.g. {"enabled": true, "bands_share_settings": false, "wps": true, "networks": [{"network":
                "Wi-Fi", "band": "5GHz", "ssid": "MyHome", ...}]}

        """
        settings = self._settings()
        main, guest = self._access_points()
        networks = [_network_summary("Wi-Fi", access_point) for access_point in main.values()]
        networks += [_network_summary("guest Wi-Fi", access_point) for access_point in guest.values()]
        summary = {
            "enabled": settings.get("Enable"),
            "bands_share_settings": settings.get("ConfigurationMode"),
            "wps": settings.get("WPSEnable"),
            "networks": networks,
        }
        return json.dumps(summary, ensure_ascii=False)

    @disruptive
    def set_enabled(self, enable: bool) -> str:
        """Turn all Wi-Fi networks on or off, like the Wi-Fi switch in the web UI.

        Turning Wi-Fi off disconnects every wireless device, including this computer if it uses Wi-Fi. Turn it back on
        from a wired connection or with the button on the router. The guest network stays off when Wi-Fi comes back on
        (the web UI's switch doesn't turn it on again either): use set_guest_enabled() for that. A band turned off with
        set_band_enabled() stays off too.

        The router answers before it switches, and an Internet Box 5 Pro (firmware 15.21.34) turns Wi-Fi off a few
        seconds later: turning it back on before that once left it off. Wait until summary() shows the networks down.

        Args:
            enable (bool): True to turn Wi-Fi on, False to turn it off.

        Returns:
            str: response content

        """
        current = self._settings()
        # Like the web UI: an Internet Box 5 Pro refuses Status as read-only and takes TempEnable (seen on firmware 15.21.34).
        parameters = {"Enable": enable, "TempEnable" if "TempEnable" in current else "Status": enable}
        if "ConfigurationMode" in current:
            parameters["ConfigurationMode"] = current["ConfigurationMode"]
        return self.post("/sysbus/NMC/Wifi:set", {"parameters": parameters})

    @disruptive
    def set_band_enabled(self, band: Literal["2.4GHz", "5GHz", "6GHz"], enable: bool) -> str:
        """Turn one band's Wi-Fi on or off, like each band's switch in the web UI's Wi-Fi settings.

        Devices on the band move to another band, or lose their connection if they can't. The guest Wi-Fi uses the same
        radios, so it stops on that band too. Turning Wi-Fi as a whole off and on (set_enabled()) keeps each band's
        setting. summary() shows which bands are up: a band takes about 20 seconds to come back on.

        Seen on an Internet Box 5 Pro (firmware 15.21.34): a band that's off turns off Wi-Fi 7 multi-link (MLO) for the
        others too (MLDStatus "BSSDisabled" in lan.mibs()). With 6 GHz off, after the router restarted, 5 GHz showed as
        up but no device could join it until Wi-Fi was turned off and on again with set_enabled(). With all bands on,
        it restarted normally.

        Args:
            band (str): "2.4GHz" or "5GHz", or "6GHz" on a router that has it, e.g. an Internet Box 5 Pro.
            enable (bool): True to turn the band on, False to turn it off.

        Returns:
            str: response content

        Raises:
            ValueError: if the router has no such band, or doesn't accept the change.

        """
        access_point, radio_name, _ = self._radio(band)
        return self._set_wlan_mibs(access_point, {"wlanradio": {radio_name: {"PersistentEnable": enable}}})

    @disruptive
    def set_network(
        self,
        ssid: str | None = None,
        password: str | None = None,
        visible: bool | None = None,
        band: Literal["2.4GHz", "5GHz", "6GHz"] | None = None,
    ) -> str:
        """Change the Wi-Fi network's name, password or visibility, like the Wi-Fi settings in the web UI.

        Settings you leave out stay as they are, and so does the encryption. Wireless devices lose their connection
        while the router applies the change, and must then reconnect with the new name and password. The guest network
        has its own settings: see set_guest_network().

        Like the web UI, this saves all bands at once. A computer on the Wi-Fi may lose its connection then, so the
        router's answer may not arrive, e.g. a timeout, although the change was made: see summary() once it's back.

        A router without 6 GHz Wi-Fi of its own, e.g. an Internet Box 4, keeps a 6 GHz network for WLAN-Box 3 extenders:
        changing the 5 GHz network gives it the same name, password and visibility. The web UI does that too, except
        while the bands have separate settings and a WLAN-Box 3 is connected: it then has a page of its own for the
        6 GHz network, which this can't change.

        Args:
            ssid (str | None): network name, 2 to 32 letters, digits, spaces or symbols, e.g. "MyHome".
            password (str | None): 12 to 63 characters, with a lower-case letter, an upper-case letter, a digit and a
                symbol such as - or !.
            visible (bool | None): False hides the network name: devices then have to enter it to join.
            band (str | None): "2.4GHz", "5GHz" or "6GHz" to change one band only, e.g. "6GHz" on an Internet Box 5
                Pro. Only when the bands have separate settings (see ConfigurationMode in status()). Default: all bands.

        Returns:
            str: response content

        Raises:
            ValueError: if the router has no such Wi-Fi network, a value would be refused by the web UI, or the router
                doesn't accept the change. Bands the router accepted keep their new settings.

        """
        if ssid is None and password is None and visible is None:
            raise ValueError("Nothing to change: give ssid, password or visible.")
        main, guest = self._access_points()
        changed = main
        if band is not None:
            if band not in _BANDWIDTHS:
                raise ValueError(f'band must be "2.4GHz", "5GHz" or "6GHz", got {band!r}')
            if self._settings().get("ConfigurationMode"):
                raise ValueError("The Wi-Fi bands share their settings (combined mode), so a single band can't be changed.")
            changed = {name: access_point for name, access_point in main.items() if access_point["Band"] == band}
            if not changed:
                raise ValueError(f"This router has no {band} Wi-Fi network.")
        if not changed:
            raise ValueError("This router has no Wi-Fi network to change.")
        _check_changes(changed, guest, ssid, password, "Wi-Fi", "guest Wi-Fi")
        new_settings = {}
        for name, access_point in changed.items():
            security = access_point.get("Security") or {}
            new_settings[name] = {
                "SSID": access_point.get("SSID") if ssid is None else ssid,
                "SSIDAdvertisementEnabled": access_point.get("SSIDAdvertisementEnabled") if visible is None else visible,
                "Security": {
                    "KeyPassPhrase": security.get("KeyPassPhrase") if password is None else password,
                    "WEPKey": security.get("WEPKey"),
                    "ModeEnabled": security.get("ModeEnabled"),
                },
            }
        if ssid is not None or password is not None:
            # Devices treat bands with the same name as one network, so they need the same password.
            after = {
                name: (new_settings[name]["SSID"], new_settings[name]["Security"]["KeyPassPhrase"])
                if name in new_settings
                else (access_point.get("SSID"), _password(access_point))
                for name, access_point in main.items()
            }
            for first, second in itertools.combinations(after, 2):
                if after[first][0] == after[second][0] and after[first][1] != after[second][1]:
                    raise ValueError(
                        f"The {main[first]['Band']} and {main[second]['Band']} networks would have the same name but different "
                        "passwords. Give them the same password, or different names."
                    )
        saves, copies = [], []
        # A router with 6 GHz Wi-Fi of its own has it among the access points; its web UI then leaves it out when the
        # 5 GHz settings change (seen on an Internet Box 5 Pro).
        copy_to_6ghz = not any(access_point["Band"] == "6GHz" for access_point in main.values())
        # Like the web UI, all bands are saved at once: a computer on one band may lose its connection as soon as that
        # band has its new settings, and couldn't send the others after it.
        with ThreadPoolExecutor(max_workers=2 * len(new_settings)) as pool:
            for name, settings in new_settings.items():
                saves.append(pool.submit(self._set_wlan_config, name, settings))
                if copy_to_6ghz and main[name]["Band"] == "5GHz":
                    copies.append(pool.submit(self._copy_to_6ghz, settings))
        responses = [save.result() for save in saves]
        for copy in copies:
            copy.result()
        return responses[-1]

    @disruptive
    def set_guest_network(self, ssid: str | None = None, password: str | None = None) -> str:
        """Change the guest Wi-Fi network's name or password, like the guest Wi-Fi settings in the web UI.

        Settings you leave out stay as they are, and so do the encryption and whether the guest network is on (see
        set_guest_enabled()). Devices on the guest network must reconnect with the new name and password.

        Args:
            ssid (str | None): network name, 2 to 32 letters, digits, spaces or symbols, different from the Wi-Fi's.
            password (str | None): 12 to 63 characters, with a lower-case letter, an upper-case letter, a digit and a
                symbol such as - or !, different from the Wi-Fi's.

        Returns:
            str: response content

        Raises:
            ValueError: if a value would be refused by the web UI, or the router doesn't accept the change.

        """
        if ssid is None and password is None:
            raise ValueError("Nothing to change: give ssid or password.")
        main, guest = self._access_points()
        if not guest:
            raise ValueError("This router has no guest Wi-Fi network.")
        _check_changes(guest, main, ssid, password, "guest Wi-Fi", "Wi-Fi")
        response = ""
        for name, access_point in guest.items():
            security = access_point.get("Security") or {}
            settings = {
                "SSID": access_point.get("SSID") if ssid is None else ssid,
                "Security": {
                    "KeyPassPhrase": security.get("KeyPassPhrase") if password is None else password,
                    "WEPKey": security.get("WEPKey"),
                    "ModeEnabled": security.get("ModeEnabled"),
                },
            }
            response = self._set_wlan_config(name, settings)
        return response

    @disruptive
    def set_wps_enabled(self, enable: bool) -> str:
        """Turn WPS on or off, like the WPS switch in the web UI's Wi-Fi settings.

        With WPS on, the WPS button on the router or start_wps_pairing() lets a device join without the password.

        Turning WPS on or off restarts the Wi-Fi: wireless devices lose their connection for about 10 seconds (seen on
        an Internet Box 5 Pro with firmware 15.21.34, a few seconds after the router answered). Writing the current
        setting back changes nothing.

        Args:
            enable (bool): True to turn WPS on, False to turn it off.

        Returns:
            str: response content

        """
        data = {"parameters": {"enable": enable}}
        return self.post("/sysbus/NMC/Wifi:setWPSEnable", data)

    @write
    def start_wps_pairing(self) -> str:
        """Start WPS pairing, like pressing the WPS button on the router.

        For the next 2 minutes, a device that starts WPS (push button) joins the Wi-Fi without the password. The
        response doesn't say whether one did: the router reports that as an event. stop_wps_pairing() ends it early.

        Returns:
            str: response content

        Raises:
            ValueError: if WPS is off. Turn it on with set_wps_enabled(True).

        """
        if not self._settings().get("WPSEnable"):
            raise ValueError("WPS is turned off. Turn it on first with set_wps_enabled(True) (ibox wifi set-wps-enabled true).")
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Wifi:startPairing", data)

    @write
    def stop_wps_pairing(self) -> str:
        """Stop WPS pairing started with the WPS button or start_wps_pairing()."""
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Wifi:stopPairing", data)

    @disruptive
    def set_channel(self, band: Literal["2.4GHz", "5GHz", "6GHz"], channel: int | Literal["auto"], bandwidth: str | None = None) -> str:
        """Set a band's Wi-Fi channel, or let the router choose it, like the channel settings in the web UI.

        Devices on the band lose their connection for a moment while the radio changes channel. On 5 GHz channels 52 to
        112 (DFS), the router first listens for radar for about a minute, and moves to another channel by itself when
        it hears one. The guest network uses the same radios, so it changes too.

        Args:
            band (str): "2.4GHz", "5GHz", or "6GHz" on a router with 6 GHz Wi-Fi, e.g. an Internet Box 5 Pro.
            channel (int | str): a channel, or "auto" to let the router choose. 2.4 and 6 GHz: one of the radio's
                PossibleChannels in lan.mibs(), usually 1 to 13 on 2.4 GHz and 1 to 93 (every fourth) on 6 GHz. 5 GHz:
                36 to 64 or 100 to 112, like the web UI.
            bandwidth (str | None): channel width. 2.4 GHz: "20MHz" or "40MHz". 5 GHz: "80MHz", or "Auto" for 80 or
                160 MHz. 6 GHz: "80MHz", "160MHz", or "Auto" for 160 or 320 MHz. Default: keep the current width.

        Returns:
            str: response content

        Raises:
            ValueError: if the router has no such band, the channel or width isn't one the web UI offers, or the
                router doesn't accept the change.

        """
        if band in _BANDWIDTHS and bandwidth is not None and bandwidth not in _BANDWIDTHS[band]:
            raise ValueError(f"The {band} bandwidth must be one of {list(_BANDWIDTHS[band])}, got {bandwidth!r}")
        access_point, radio_name, radio = self._radio(band)
        if channel == "auto":
            settings: dict = {"AutoChannelEnable": True}
        else:
            if band == "5GHz":
                allowed = _5GHZ_CHANNELS
            else:
                possible = str(radio.get("PossibleChannels") or "").split(",")
                allowed = tuple(int(c) for c in possible if c.strip().isdigit()) or (tuple(range(1, 14)) if band == "2.4GHz" else ())
            if isinstance(channel, bool) or channel not in allowed:
                raise ValueError(f'The {band} channel must be "auto" or one of {", ".join(map(str, allowed))}, got {channel!r}')
            settings = {"Channel": channel, "AutoChannelEnable": False}
        if bandwidth is not None:
            settings["OperatingChannelBandwidth"] = bandwidth
        return self._set_wlan_mibs(access_point, {"wlanradio": {radio_name: settings}})

    @disruptive
    def search_channel(self, band: Literal["2.4GHz", "5GHz", "6GHz"]) -> str:
        """Let the router choose a band's channel again now, like "Search again" in the web UI's Wi-Fi settings.

        Only when the band's channel is set to "auto" (see set_channel()). Finding a channel may take a minute; if the
        router moves to another one, devices on the band lose their connection for a moment.

        Args:
            band (str): "2.4GHz", "5GHz", or "6GHz" on a router with 6 GHz Wi-Fi.

        Returns:
            str: response content

        Raises:
            ValueError: if the router has no such band, or its channel is set by hand.

        """
        _, radio_name, radio = self._radio(band)
        if not radio.get("AutoChannelEnable"):
            raise ValueError(
                f"The {band} channel is set by hand (channel {radio.get('Channel')}). Let the router choose it with "
                f'set_channel("{band}", "auto") (ibox wifi set-channel {band} auto).'
            )
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{radio_name}:startAutoChannelSelection", data)

    def _settings(self) -> dict:
        """The settings in status(), e.g. ConfigurationMode and WPSEnable."""
        response = json.loads(self.status())
        return response.get("status") or response.get("data") or {}

    def _mibs(self, interface: str) -> dict:
        """The access points, radios and base settings below interface, e.g. "lan"."""
        data = {"parameters": {"mibs": "wlanvap || wlanradio || base", "flag": "", "traverse": "down"}}
        return json.loads(self.post(f"/sysbus/NeMo/Intf/{interface}:getMIBs", data))["status"]

    def _access_points(self) -> tuple[dict[str, dict], dict[str, dict]]:
        """The Wi-Fi and the guest Wi-Fi access points by name, e.g. "wl0": their settings, with their radio's name, band
        and channel added as "Radio", "Band" and "Channel"."""
        found = []
        for interface in ("lan", "guest"):
            mibs = self._mibs(interface)
            radios = mibs.get("wlanradio") or {}
            access_points = {}
            for name, settings in (mibs.get("wlanvap") or {}).items():
                radio_name = _radio_name(mibs, name)
                radio = radios.get(radio_name) or {}
                access_points[name] = {
                    **settings,
                    "Radio": radio_name,
                    "Band": radio.get("OperatingFrequencyBand"),
                    "Channel": radio.get("Channel"),
                }
            found.append(access_points)
        main, guest = found
        # The guest interface also lists the Wi-Fi's access points.
        return main, {name: settings for name, settings in guest.items() if name not in main}

    def _radio(self, band: str) -> tuple[str, str, dict]:
        """The Wi-Fi access point on band, e.g. "wl0", its radio, e.g. "wifi0_bcm", and the radio's settings."""
        if band not in _BANDWIDTHS:
            raise ValueError(f'band must be "2.4GHz", "5GHz" or "6GHz", got {band!r}')
        mibs = self._mibs("lan")
        radios = mibs.get("wlanradio") or {}
        for access_point in mibs.get("wlanvap") or {}:
            radio = _radio_name(mibs, access_point)
            if radio in radios and radios[radio].get("OperatingFrequencyBand") == band:
                return access_point, radio, radios[radio]
        raise ValueError(f"This router has no {band} Wi-Fi network.")

    def _find_radio(self, id: int | str) -> str:
        """A radio's name from its number, its name or its band, e.g. "rad5g0" for "5GHz" on an Internet Box 5 Pro."""
        if id not in _BANDWIDTHS:
            return _radio_interface(id)
        radios = self._mibs("lan").get("wlanradio") or {}
        name = next((name for name, radio in radios.items() if radio.get("OperatingFrequencyBand") == id), None)
        if name is None:
            raise ValueError(f"This router has no {id} Wi-Fi radio.")
        return name

    def _set_wlan_config(self, access_point: str, settings: dict) -> str:
        """Save an access point's settings. Raises unless the router answers with a null status, like the web UI."""
        return self._set_wlan_mibs(access_point, {"wlanvap": {access_point: settings}})

    def _set_wlan_mibs(self, access_point: str, mibs: dict) -> str:
        """Save access point or radio settings through an access point, e.g. {"wlanradio": {"wifi0_bcm": {...}}}.
        Raises unless the router answers with a null status, like the web UI."""
        response = self.post(f"/sysbus/NeMo/Intf/{access_point}:setWLANConfig", {"parameters": {"mibs": mibs}})
        answer = json.loads(response)
        if answer.get("status") is not None or answer.get("errors"):
            reasons = "; ".join(str(error.get("description")) for error in answer.get("errors") or [])
            raise ValueError(f"The router didn't accept the settings for {access_point}" + (f": {reasons}" if reasons else "."))
        return response

    def _copy_to_6ghz(self, settings: dict) -> None:
        """Give the 6 GHz network of a router without 6 GHz Wi-Fi of its own the 5 GHz name, password and visibility.
        WLAN-Box 3 extenders use it."""
        entries = json.loads(self.ssid()).get("status") or {}
        name = next((name for name, entry in entries.items() if str(entry.get("Band")) == "6" and "guest" not in name.lower()), None)
        if name is None:
            return
        enable = entries[name].get("PersistentEnable")
        data = {
            "parameters": {
                "Enable": enable,
                "PersistentEnable": enable,
                "SSID": settings["SSID"],
                "SSIDAdvertisementEnabled": settings["SSIDAdvertisementEnabled"],
                "PassPhrase": settings["Security"]["KeyPassPhrase"],
            }
        }
        # The web UI ignores errors here too.
        with contextlib.suppress(requests.HTTPError):
            self.post(f"/sysbus/SSW/DataElements/Network/SSID/{name}:set", data)

    def steering(self) -> str:
        """Get whether band steering is on ("Enable")."""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering:get", data)

    @disruptive
    def set_steering_enabled(self, enable: bool) -> str:
        """Turn band steering on or off, like the WLAN steering switch in the web UI.

        With band steering on, the router moves wireless devices to the band, or WLAN-Box, that suits them best, e.g.
        by signal strength and load. Devices may lose their connection for a moment when they're moved. It only works
        if the 2.4 and 5 GHz networks have the same name and password. set_device_steering() leaves out single devices.

        Args:
            enable (bool): True to turn band steering on, False to turn it off.

        Returns:
            str: response content

        Raises:
            ValueError: when turning it on while the 2.4 and 5 GHz networks have different names or passwords, like
                the web UI. set_network() gives them the same.

        """
        if enable:
            bands = {access_point.get("Band"): access_point for access_point in self._access_points()[0].values()}
            low, high = bands.get("2.4GHz"), bands.get("5GHz")
            if low and high and (low.get("SSID") != high.get("SSID") or _password(low) != _password(high)):
                raise ValueError(
                    "Band steering only works if the 2.4 and 5 GHz networks have the same name and password. "
                    "Give them the same with set_network() first."
                )
        data = {"parameters": {"Enable": enable}}
        return self.post("/sysbus/SSW/Steering:set", data)

    def ssid(self) -> str:
        """Get Wi-Fi SSID"""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/DataElements/Network/SSID:get", data)

    def guest(self) -> str:
        """Get the guest Wi-Fi's settings, e.g. whether it's on ("Enable"), its addresses and its bandwidth limit.

        ActivationTimeout is when the guest Wi-Fi turns itself off (see set_guest_enabled()), as a Unix time, or 0 if
        it stays on. It stays after the guest Wi-Fi is turned off, also once that time has passed (seen on an Internet
        Box 4), so it means nothing while Enable is false. activation_timer() has the seconds left.
        """
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Guest:get", data)

    @disruptive
    def set_guest_enabled(self, enable: bool, hours: int = 0) -> str:
        """Turn the guest Wi-Fi on or off.

        Turning it on needs Wi-Fi to be on: the web UI only offers the guest Wi-Fi then. While Wi-Fi is off, the router
        accepts the guest Wi-Fi's switch, but turns all of Wi-Fi back on with it, which takes about 20 seconds (seen on
        an Internet Box 4). So this refuses: turn Wi-Fi on first with set_enabled(True).

        Turning it on also sets its timer, with 0 hours to none, so a timer that was running starts again
        (activation_timer() has the seconds left). Turning it off leaves the timer as it is: setting the timer turns the
        guest Wi-Fi on, also with 0 hours (seen on an Internet Box 4). An Internet Box 5 Pro (firmware 15.21.34) does that
        a moment after answering: turning the guest Wi-Fi off right after turning it on can leave it on. Wait until
        summary() shows it up first.

        Args:
            enable (bool): True to turn the guest network on, False to turn it off.
            hours (int): when turning it on, turn it off again automatically after this many hours.
                Default is 0: stay on until turned off.

        Returns:
            str: response content

        Raises:
            ValueError: if enable is True while Wi-Fi is off.

        """
        if enable and not self._settings().get("Enable"):
            raise ValueError("Wi-Fi is off, and the guest Wi-Fi can only be on with it. Turn on Wi-Fi first with set_enabled(True).")
        result = self.post("/sysbus/NMC/Guest:set", {"parameters": {"Enable": enable}})
        if enable:
            self.post("/sysbus/NMC/WlanTimer:setActivationTimer", {"parameters": {"InterfaceName": "guest", "Timeout": hours}})
        return result

    def radio(self, id: int | str) -> str:
        """Get Wi-Fi radio settings

        Args:
            id (int | str): the radio's band, "2.4GHz", "5GHz" or "6GHz", which finds it on any model. Or its number,
                as in the radio's name "wifi{id}_bcm" on an Internet Box 4, or its whole name, e.g. "rad5g0" on an
                Internet Box 5 Pro. The names are under "wlanradio" in lan.mibs(). Which band a numbered radio serves
                differs between routers: 0 is 5 GHz on an Internet Box 4, but 2.4 GHz on an Internet Box 2.
                OperatingFrequencyBand in the response shows it.

        Returns:
            str: response content


        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{self._find_radio(id)}:get", data)

    def spectrum_info(self, id: int | str) -> str:
        """Get spectrum information for a radio

        A radio that's off answers with an error (seen on an Internet Box 5 Pro).

        Args:
            id (int | str): the radio's band, e.g. "5GHz", number or name: see radio().

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{self._find_radio(id)}:getSpectrumInfo", data)

    @write
    def scan(self, id: int | str) -> str:
        """Scan for nearby networks with a radio. It changes no setting.

        A scan takes a while: an Internet Box 5 Pro took about 20 seconds on 2.4 GHz and 38 on 6 GHz, so this waits up
        to 2 minutes for the answer. Other requests to the radio may fail meanwhile, e.g. spectrum_info() with HTTP 500.

        The answer lists the networks the radio hears, each with its SSID (empty for a hidden network), BSSID, Channel,
        CentreChannel, Bandwidth in MHz, RSSI in dBm, security and Wi-Fi standards. VendorIEs is the raw data each
        access point adds about itself: WPS data in it can name a neighbour's device, its maker, model and serial number.
        The MCP server leaves it out.

        Args:
            id (int | str): the radio's band, e.g. "5GHz", number or name: see radio().

        Returns:
            str: response content, e.g. {"status": [{"SSID": "Neighbour", "BSSID": "...", "Channel": 1, ...}]}

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{self._find_radio(id)}:scan", data, timeout=SCAN_TIMEOUT)

    @write
    def power(self, id: int | str, power: int | Literal["auto"]) -> str:
        """Set a radio's transmit power.

            For Dual band/tri band models, setting 1 radio may set the others to the same level as well.

            The request also sets PersistentEnable, the radio's on switch, to true: use it only on radios that are on
            (RadioStatus "Up" in radio()).

        Args:
            id (int | str): the radio's band, e.g. "5GHz", number or name: see radio().
            power (int | str): a percentage of full power that the radio supports: TransmitPowerSupported in radio(),
                e.g. 0, 25, 50, 75 or 100 on an Internet Box 4, or 5 to 100 in steps of 5 on an Internet Box 5 Pro.
                "auto", or -1, lets the router choose: TransmitPower in radio() then reads -1, as an Internet Box 2's
                did.

        Returns:
            str: response content

        Raises:
            ValueError: if the radio doesn't support the power level.

        """
        name = self._find_radio(id)
        level = -1 if power == "auto" else power
        supported = str((json.loads(self.radio(name)).get("status") or {}).get("TransmitPowerSupported") or "")
        allowed = tuple(int(p) for p in supported.split(",") if p.strip().lstrip("-").isdigit()) or (0, 25, 50, 75, 100, -1)
        if isinstance(level, bool) or level not in allowed:
            levels = ", ".join(str(p) for p in allowed if p >= 0)
            raise ValueError(f'The power of {name} must be "auto" or one of {levels}, got {power!r}')
        data = {"parameters": {"mibs": {"wlanradio": {name: {"PersistentEnable": True, "TransmitPower": level}}}}}
        return self.post("/sysbus/NeMo/Intf/lan:setWLANConfig", data)

    def latest_power(self, id: int | str) -> str:
        """Get latest Wi-Fi power for a radio

        A radio that's off answers with an error (seen on an Internet Box 5 Pro).

        Args:
            id (int | str): the radio's band, e.g. "5GHz", number or name: see radio().

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{self._find_radio(id)}:getLatestPower", data)

    def per_antenna_rssi(self, id: int | str) -> str:
        """Get per-antenna RSSI for a radio

        Args:
            id (int | str): the radio's band, e.g. "5GHz", number or name: see radio().

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{self._find_radio(id)}:getPerAntennaRssi", data)

    def station_stats(self, id: int | str) -> str:
        """The devices an access point has seen, and their traffic and signal since they last joined.

        The list includes devices that have left ("Active": false). A guest Wi-Fi's access point answers like the
        others, with "DeviceType": "Guest" for its devices, also while the guest Wi-Fi is off: then only devices that
        have left, if any (seen on an Internet Box 4).

        Args:
            id (int | str): access point number, as in its name "wl{id}" on an Internet Box 4, or its whole name, e.g.
                "wlguest2" for a guest Wi-Fi, or "vap5g0priv" on an Internet Box 5 Pro. The names are under "wlanvap"
                in lan.mibs() (the home Wi-Fi's) and in guest_mibs() (the guest Wi-Fi's). Which band an access point
                serves differs between routers: in lan.mibs(), "base" lists its radio (LLIntf) and "wlanradio" the
                radio's OperatingFrequencyBand.

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{_access_point(id)}:getStationStats", data)

    def association_counts(self, id: int | str) -> str:
        """Count how often devices joined and left an access point.

        Success and Fail count the devices' attempts to join that worked and failed, and Disconnect the devices that
        left. By their names, FailSecurity counts attempts that failed the security check, e.g. with a wrong password,
        and FastReconnects devices that came back soon after leaving. FailSecurity stayed at 0 while Fail grew, and a
        guest Wi-Fi's access point answers too, also while the guest Wi-Fi is off (seen on an Internet Box 4).

        Args:
            id (int | str): access point number, as in its name "wl{id}", or its whole name, e.g. "wlguest2" for a
                guest Wi-Fi: see station_stats().

        Returns:
            str: response content, e.g. {"status": {"Success": 23, "Fail": 4, "FailSecurity": 0, "Disconnect": 22,
                "FastReconnects": 4, "ResetCounters": false}}

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{_access_point(id)}/AssociationCount:get", data)

    def guest_mibs(self) -> str:
        """Get guest network MIBs"""
        data = {"parameters": {}}
        return self.post("/sysbus/NeMo/Intf/guest:getMIBs", data)

    def steering_master_config(self) -> str:
        """Get the settings band steering shares with WLAN-Boxes, e.g. whether they follow the router's Wi-Fi switch
        and schedule ("SyncEnableField")."""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering/MasterConfig:get", data)

    @write
    def set_wlan_box_sync(self, enable: bool) -> str:
        """Choose whether WLAN-Boxes turn their Wi-Fi on and off with the router's, like the web UI's setting to
        synchronise the WLAN status between the Internet-Box and the WLAN-Boxes.

        Off lets you turn off the router's Wi-Fi, e.g. when it's in a cellar, while the WLAN-Boxes keep theirs on:
        set_enabled() and the Wi-Fi schedule then only control the router's Wi-Fi. Without WLAN-Boxes it changes
        nothing.

        Args:
            enable (bool): True (the default setting) to synchronise, False to let the WLAN-Boxes' Wi-Fi stay on.

        Returns:
            str: response content

        """
        data = {"parameters": {"SyncEnableField": 1 if enable else 0}}
        return self.post("/sysbus/SSW/Steering/MasterConfig:set", data)

    def steering_operating_standards(self) -> str:
        """Get the Wi-Fi standards each band offers, e.g. "Enabled5GHz": "a,n,ac,ax,be" (be is Wi-Fi 7)."""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering/MasterConfig/OperatingStandards:get", data)

    @disruptive
    def set_standard(self, band: Literal["2.4GHz", "5GHz", "6GHz"], standard: Literal[4, 5, 6, 7]) -> str:
        """Set the newest Wi-Fi standard a band offers, like the WLAN standard setting in the web UI's Wi-Fi settings.
        The Internet Box 3 and 4's web UI only offers these choices with a WLAN-Box 4 or 5, and otherwise a Wi-Fi 6
        switch.

        Older devices can always connect. Newer ones then use the newest standard the band offers: e.g. 6 turns off
        Wi-Fi 7. Devices on the band may lose their connection for a moment. WLAN-Boxes get the same setting.

        Args:
            band (str): "2.4GHz", "5GHz", or "6GHz" (on the Internet Box 4, only WLAN-Boxes have 6 GHz).
            standard (int): 7 for Wi-Fi 7, 6 for Wi-Fi 6, 4 on 2.4 GHz for Wi-Fi 4 and older, or 5 on 5 GHz for Wi-Fi 5
                and older. 6 GHz offers 7 and 6 only.

        Returns:
            str: the standards each band offers now, as from steering_operating_standards()

        Raises:
            ValueError: if the web UI doesn't offer the standard on this band.

        """
        if band not in _STANDARDS:
            raise ValueError(f'band must be "2.4GHz", "5GHz" or "6GHz", got {band!r}')
        if isinstance(standard, bool) or standard not in _STANDARDS[band]:
            raise ValueError(f"The {band} standard must be one of {', '.join(map(str, _STANDARDS[band]))}, got {standard!r}")
        current = (json.loads(self.steering_operating_standards()).get("status") or {}).get(_STANDARD_FIELDS[band]) or ""
        old, new = [s for s in current.split(",") if s], _STANDARDS[band][standard].split(",")
        # Each standard on its own, like the web UI on the Internet Box 3 and 4. On other models it uses OperatingStandards:set.
        changes = [("/sysbus/SSW/Steering/MasterConfig/OperatingStandards:enable", s) for s in new if s not in old]
        changes += [("/sysbus/SSW/Steering/MasterConfig/OperatingStandards:disable", s) for s in old if s not in new]
        for url, name in changes:
            self.post(url, {"parameters": {"opStd": name, "band": band}})
        return self.steering_operating_standards()

    def steering_log(self) -> str:
        """Get Wi-Fi steering log attempts"""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering/SteerLog/Attempt:get", data)

    def steering_radio(self) -> str:
        """Get Wi-Fi steering radio configuration"""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering/Radio:get", data)

    def steering_exception_list(self) -> str:
        """Get the devices band steering treats differently, as set with set_device_steering() or in the web UI."""
        data = {"parameters": {}}
        return self.post("/sysbus/SSW/Steering/ExceptionList/Station:get", data)

    @write
    def set_device_steering(self, mac: str, steer: bool = True, access_point: str | None = None) -> str:
        """Choose how band steering treats a device, like the web UI's band steering settings per device.

        Args:
            mac (str): MAC address of a wireless device.
            steer (bool): False leaves the device out of band steering: it stays on the band it picks. True (default)
                lets band steering move it, as it does every other device.
            access_point (str | None): with steer, keep the device on this access point while it's in reach, like the
                web UI's preferred access point: "router" for the Internet-Box, or a WLAN-Box's MAC address. Default:
                band steering chooses.

        Returns:
            str: response content, or the exception list from steering_exception_list() if there was nothing to change

        """
        mac = normalize_mac(mac)
        if not steer and access_point is not None:
            raise ValueError("access_point only applies to devices that band steering moves (steer=True).")
        if steer and access_point is None:
            # Like every other device: no exception.
            current = self.steering_exception_list()
            stations = json.loads(current).get("status") or {}
            stations = list(stations.values()) if isinstance(stations, dict) else stations
            if not any(str(station.get("MAC")).upper() == mac for station in stations):
                return current
            return self.post("/sysbus/SSW/Steering/ExceptionList:deleteException", {"parameters": {"MAC": mac, "mask": 6}})
        parameters: dict = {"MAC": mac, "mask": 6, "target": "NoSteer"}
        if access_point is not None:
            target = "Root" if access_point.strip().lower() == "router" else normalize_mac(access_point)
            parameters |= {"target": target, "type": "Force", "forceMode": "TargetAvailable"}
        return self.post("/sysbus/SSW/Steering/ExceptionList:createException", {"parameters": parameters})

    def activation_timer(self) -> str:
        """Get the seconds left until the guest Wi-Fi turns itself off, or 0 if it stays on.

        set_guest_enabled(True, hours) sets the timer. It keeps counting down after the guest Wi-Fi is turned off, so it
        means nothing while the guest Wi-Fi is off (Enable in guest()). Once it has run out, the router refuses to
        answer, with HTTP 500 and "Time left is not valid (<0)" (seen on an Internet Box 4, a day after a timer had run
        out), until the timer is set again, e.g. by turning the guest Wi-Fi on. Meanwhile the web UI shows no timer.

        Returns:
            str: response content, e.g. {"status": 3594}

        """
        data = {"parameters": {"InterfaceName": "guest"}}
        return self.post("/sysbus/NMC/WlanTimer:getActivationTimer", data)


def _guest_seconds_left(wifi: Wifi) -> int:
    """The seconds until the guest Wi-Fi turns itself off, from wifi.activation_timer(), or 0 without a timer.

    Like the web UI, a timer that has run out, which the router refuses to read, is no timer. The timer also counts down
    while the guest Wi-Fi is off, so check Enable in wifi.guest() too.
    """
    try:
        seconds = json.loads(wifi.activation_timer()).get("status")
    except requests.HTTPError as error:
        try:
            ran_out = any(problem.get("error") == _TIMER_RAN_OUT for problem in error.response.json()["errors"])
        except (AttributeError, KeyError, TypeError, ValueError):
            ran_out = False
        if ran_out:
            return 0
        raise
    return seconds if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0 else 0
