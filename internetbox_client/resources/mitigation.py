from internetbox_client.utils.APIClient import APIClient


class Mitigation(APIClient):
    """Thermal mitigation status."""

    def status(self) -> str:
        """Get the thermal mitigation status: Status is "Mitigation" while it's on, as the router is too hot.

        The router's web interface shows its warning for "Mitigation" only. Otherwise an Internet Box 4 answered
        "Disabled", and an Internet Box 5 Pro "Monitoring", all the time, at 57 to 70 °C: neither means it's too hot.
        An Internet Box 2 doesn't have it (HTTP 404).

        Returns:
            str: response content, e.g. {"status": {"Status": "Disabled"}}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/Temperature/X_SWISSCOM-COM_Mitigation:get", data, auth_required=False)
