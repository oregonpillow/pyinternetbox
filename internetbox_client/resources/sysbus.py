import json

from internetbox_client.utils.APIClient import APIClient


class Sysbus(APIClient):
    """Low-level sysbus services (GPIO, time, MIBs, NeMo)."""

    def gpio(self) -> str:
        """Get all GPIOs."""
        data = {"parameters": {}}
        return self.post("/sysbus/GPIOs/GPIO:get", data, auth_required=False)

    def time(self) -> str:
        """Get system time."""
        data = {"parameters": {}}
        return self.post("/sysbus/Time:getTime", data)

    def time_status(self) -> str:
        """Whether the clock is synchronized with its time servers (NTP).

        "status" is "Synchronized" once the router has set its clock from a time server (seen on an Internet Box 4). An
        Internet Box 5 Pro without an internet connection answered "Disabled".

        Returns:
            str: response content, e.g. {"status": null, "data": {"status": "Synchronized"}}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/Time:getStatus", data)

    def mibs(self, flag: str = "(dslline || sfp || eth || gpon) && wan") -> str:
        """Get all MIBs

        Args:
            flag (str): expression to filter MIBs, separated by "||" for multiple tags and "&&" for AND operator.

        Example:
            (dslline || sfp || eth || gpon) && wan

        Returns:
            str: response content

        """
        data = {"parameters": {"mibs": "", "flag": flag, "traverse": "all"}}
        return self.post("/sysbus/NeMo/Intf/data:getMIBs", data, auth_required=False)

    def veip(self) -> str:
        """Get VEIP information."""
        data = {"parameters": {}}
        return self.post("/sysbus/NeMo/Intf/veip0:get", data, auth_required=False)

    def veip_mibs(self) -> str:
        """Get VEIP MIBs."""
        data = {"parameters": {}}
        return self.post("/sysbus/NeMo/Intf/veip0:getMIBs", data, auth_required=False)

    def net_dev_stats(self, interface: str = "veip0") -> str:
        """Get cumulative traffic counters (bytes, packets, errors) for a network interface.

        Args:
            interface (str): NeMo interface name. "veip0" is the XGS-PON WAN interface (all internet traffic),
                "bridge" is the LAN bridge.

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post(f"/sysbus/NeMo/Intf/{interface}:getNetDevStats", data)

    def _net_devices(self, interface: str = "data") -> list[str]:
        """The network devices below interface, from the top down, e.g. ["vlan_data", "eth0"] below "data", the internet
        connection, on an Internet Box 2 connected by Ethernet: the lowest, eth0, is its WAN port."""
        data = {"parameters": {"flag": "netdev", "traverse": "down"}}
        return json.loads(self.post(f"/sysbus/NeMo/Intf/{interface}:getIntfs", data)).get("status") or []

    def netmaster(self) -> str:
        """Get NetMaster status."""
        data = {"parameters": {}}
        return self.post("/sysbus/NetMaster:get", data)

    def multipath_tcp(self) -> str:
        """Get MultipathTCP status."""
        data = {"parameters": {}}
        return self.post("/sysbus/MultipathTCP:get", data)

    def nemo_has_flag(self) -> str:
        """Check NeMo data interface flags."""
        data = {"parameters": {}}
        return self.post("/sysbus/NeMo/Intf/data:hasFlag", data)
