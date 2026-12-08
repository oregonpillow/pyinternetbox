import json
from typing import Literal

from internetbox_client.utils.APIClient import APIClient
from internetbox_client.utils.helpers import normalize_mac
from internetbox_client.utils.labels import write

# The address pools with fixed IP addresses: the home network's and the guest Wi-Fi's. The internetbox4's third pool,
# fmr5gmgt, seems to be for the 5G box's management network.
_POOLS = ("default", "guest")


def _pool(pool: str) -> str:
    if pool not in _POOLS:
        raise ValueError(f"pool must be one of {list(_POOLS)}, got {pool!r}")
    return pool


def _reserved(leases: str) -> set[str]:
    """The MAC addresses, in upper case, with a reservation in static_leases()'s answer. The router lists them in lower case."""
    return {lease["MACAddress"].upper() for lease in json.loads(leases).get("status") or [] if (lease or {}).get("MACAddress")}


class DHCP(APIClient):
    """DHCPv4 and DHCPv6 server settings and leases."""

    def static_leases(self, pool: Literal["default", "guest"] = "default") -> str:
        """Get the fixed IP addresses reserved for devices (static DHCP leases).

        Args:
            pool (str): "default" for the home network, "guest" for the guest Wi-Fi. Default is "default".

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/DHCPv4/Server/Pool/{_pool(pool)}:getStaticLeases", data)

    @write
    def add_static_lease(self, mac: str, ip: str, pool: Literal["default", "guest"] = "default") -> str:
        """Reserve an IP address for a device (static DHCP lease).

        The device gets the address the next time it renews its lease, e.g. when it reconnects. In the guest pool, the
        router refuses an address outside its network (10.128.0.0/16) and the router's own. A reservation for a device
        the router doesn't know yet adds the device to the device list (devices.get()). The router refuses another
        address for a device that has a reservation ("Lease is already static") and keeps the one it has: use
        change_static_lease() to change it. It also refuses an address another device's lease holds ("IP address
        already reserved for other lease"), even one that neither static_leases() nor devices.get() shows: leases()
        shows it.

        Args:
            mac (str): device MAC address, e.g. "AA:BB:CC:DD:EE:FF".
            ip (str): IPv4 address in the pool's network, e.g. "192.168.1.20", or "10.128.0.20" for the guest Wi-Fi
                (see server_pool()).
            pool (str): "default" for the home network, "guest" for the guest Wi-Fi. Default is "default".

        Returns:
            str: response content

        """
        data = {"parameters": {"MACAddress": normalize_mac(mac), "IPAddress": ip}}
        return self.post(f"/sysbus/DHCPv4/Server/Pool/{_pool(pool)}:addStaticLease", data)

    @write
    def change_static_lease(self, mac: str, ip: str, pool: Literal["default", "guest"] = "default") -> str:
        """Change the IP address reserved for a device (static DHCP lease).

        The router changes the reservation in place. The web UI deletes it and adds a new one instead. The device gets
        the address the next time it renews its lease, e.g. when it reconnects. An address another device's lease holds
        may be refused, as with add_static_lease() (seen once, as "Invalid parameter value").

        Args:
            mac (str): device MAC address, e.g. "AA:BB:CC:DD:EE:FF".
            ip (str): the new IPv4 address, in the pool's network (see add_static_lease()).
            pool (str): "default" for the home network, "guest" for the guest Wi-Fi. Default is "default".

        Returns:
            str: response content

        Raises:
            ValueError: if the device has no reservation in the pool: use add_static_lease() for it.

        """
        mac, pool = normalize_mac(mac), _pool(pool)
        if mac not in _reserved(self.static_leases(pool)):
            raise ValueError(f"{mac} has no reserved IP address in the {pool!r} pool. Reserve one with add_static_lease().")
        data = {"parameters": {"MACAddress": mac, "IPAddress": ip}}
        return self.post(f"/sysbus/DHCPv4/Server/Pool/{pool}:setStaticLease", data)

    @write
    def delete_static_lease(self, mac: str, pool: Literal["default", "guest"] = "default") -> str:
        """Remove a device's IP address reservation (static DHCP lease).

        The device's lease can stay on the address (see leases()). Until it runs out or the router restarts, the router
        refuses the address to other devices: the leases don't outlast a restart (PersistentLeases is false on an
        Internet Box 4).

        Args:
            mac (str): device MAC address.
            pool (str): "default" for the home network, "guest" for the guest Wi-Fi. Default is "default".

        Returns:
            str: response content

        """
        data = {"parameters": {"MACAddress": normalize_mac(mac)}}
        return self.post(f"/sysbus/DHCPv4/Server/Pool/{_pool(pool)}:deleteStaticLease", data)

    def leases(self, pool: Literal["default", "guest"] = "default") -> str:
        """Get the addresses the router's DHCP server has given out (DHCP leases), with or without a reservation.

        Each lease has its IPAddress, MACAddress, whether the device has a fixed IP address (Reserved) and is connected
        (Active), LeaseTime and LeaseTimeRemaining in seconds, which is negative once the lease has run out. A lease
        holds its address for its device, also one that neither static_leases() nor devices.get() shows, e.g. after a
        reservation was deleted. server_pool()'s LeaseNumberOfEntries counts the leases.

        Args:
            pool (str): "default" for the home network, "guest" for the guest Wi-Fi. Default is "default".

        Returns:
            str: response content, by client ID, e.g. {"status": {"default": {"01:aa:bb:cc:dd:ee:ff": {"IPAddress":
                "192.168.1.20", ...}}}}. The key inside status is "default" for both pools (seen on an Internet Box 4).

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/DHCPv4/Server/Pool/{_pool(pool)}:getLeases", data)

    def server_pool(self) -> str:
        """Get DHCPv4 server pool"""
        data = {"parameters": {}}
        return self.post("/sysbus/DHCPv4/Server:getDHCPServerPool", data)

    def stats(self) -> str:
        """Count the DHCP messages the router has handled since it last started.

        Devices ask for an address with Discover and Request, and the router offers one (Offer) and confirms it (ACK)
        or refuses it (NAK). Release counts addresses devices gave back, Decline addresses they found in use, Inform
        devices asking for their settings only. CorruptPackets counts messages the router couldn't read, TxFailure
        answers it couldn't send. SecondServerDetected says whether the router has noticed another DHCP server on the
        home network, e.g. a second router, which gives out addresses of its own. DoraCyclesAverageDuration_normal_ms
        and _short_ms are the average time devices took to get an address, in milliseconds.

        Returns:
            str: response content, e.g. {"status": {"State": "Running", "Discover": 38, "Offer": 35, "Request": 110,
                "ACK": 110, "NAK": 0, "SecondServerDetected": false, ...}}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/DHCPv4/Server/Stats:get", data)

    def ipv6_prefix_information(self) -> str:
        """Get the home network's IPv6 prefix, and the prefix the router delegates to routers behind it (DHCPv6 prefix
        delegation), as in the web UI's system information.

        PDPrefix and PDNetMask are the delegated prefix and its length. PDPrefix was empty with prefix delegation off
        (DHCPIAPDEnable in lan.ipv6_configuration()), seen on an Internet Box 5 Pro with firmware 15.21.34.

        Returns:
            str: response content, e.g. {"status": {"2001:db8:1a3e:8c00::": {"Prefix": "2001:db8:1a3e:8c00::",
                "PrefixLength": 64, "Enable": true, "PDPrefix": "", "PDNetMask": 60, ...}}}

        """
        data = {"parameters": {"pool": "lan"}}
        return self.post("/sysbus/DHCPv6/Server:getPrefixInformation", data)

    def ipv6_prefix_leases(self) -> str:
        """Get the IPv6 prefixes the router has delegated to routers behind it (DHCPv6 prefix delegation), e.g. to a
        second router.

        The list was empty with prefix delegation off (DHCPIAPDEnable in lan.ipv6_configuration()), seen on an Internet
        Box 5 Pro with firmware 15.21.34. The Internet Box 4 doesn't have it (firmware 15.21.36).

        Returns:
            str: response content, e.g. {"status": []}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/DHCPv6/Server:getPDPrefixLeases", data)

    def ipv6_server_status(self) -> str:
        """Get whether the router's DHCPv6 server, which gives devices their IPv6 settings, runs: "Enabled" or "Disabled"."""
        data = {"parameters": {}}
        return self.post("/sysbus/DHCPv6/Server:getDHCPv6ServerStatus", data)
