from internetbox_client.utils.APIClient import APIClient
from internetbox_client.utils.labels import write


class Voice(APIClient):
    """VoIP telephony status, trunks, handsets, and call lists."""

    def status(self) -> str:
        """Get voice status"""
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/VoiceActivation:get", data, auth_required=False)

    def trunks(self) -> str:
        """List the phone lines, under the SIP trunk's "trunk_lines".

        The web interface reads a line as working when its "enable" is "Enabled" and its "status" "Up". An Internet Box
        4 without phone service listed ten lines, LINE1 to LINE10, all with "enable" and "status" "Disabled".

        Returns:
            str: response content, e.g. {"status": [{"name": "SIP-Trunk", "signalingProtocol": "SIP", "trunk_lines":
                [{"name": "LINE1", "enable": "Enabled", "status": "Up", ...}, ...], ...}]}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:listTrunks", data, auth_required=False)

    def sip_extensions_status(self) -> str:
        """Get SIP extensions status"""
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:getSipExtensionsStatus", data)

    def groups(self) -> str:
        """List voice groups"""
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:listGroups", data)

    def handsets(self) -> str:
        """List connected handsets"""
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:listHandsets", data)

    def call_list(self) -> str:
        """Get the call list.

        The web interface shows a call as missed when its "callType" is "missed", otherwise as outgoing when its
        "callOrigin" is "local" and as incoming when it isn't. "viewed" is false until the call is marked as seen.

        Returns:
            str: response content, e.g. {"status": [{"callId": ..., "callType": "missed", "callOrigin": ..., "viewed":
                false, "remoteNumber": ..., "startTime": ..., "duration": ..., ...}, ...]}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:getCallList", data)

    @write
    def delete_call(self, call_id: str) -> str:
        """Delete a call from the call list.

        Args:
            call_id (str): the call's callId, as listed by call_list().

        Returns:
            str: response content

        Raises:
            requests.HTTPError: if no call has this ID. The router answers "Failed to clear the callList".

        """
        data = {"parameters": {"callId": call_id}}
        return self.post("/sysbus/VoiceService/VoiceApplication:clearCallList", data)

    @write
    def clear_call_list(self) -> str:
        """Delete all calls from the call list."""
        data = {"parameters": {}}
        return self.post("/sysbus/VoiceService/VoiceApplication:clearCallList", data)
