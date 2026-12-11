import json
import time

from internetbox_client.utils.APIClient import APIClient
from internetbox_client.utils.labels import write

# How long the router may still show the last log file's "Ready" after it answers: it then shows "Generating" (seen on an
# Internet Box 5 Pro, within a second). Polled every half second until then, every 2 seconds while it saves.
_START_TIME = 10
_START_POLL = 0.5
_SAVE_POLL = 2


class Debug(APIClient):
    """Access debug and diagnostic information."""

    def status(self) -> str:
        """Get the log file's status: "FileStatus" is "Ready" once save_log_file() has saved one, "Idle" before."""
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Debug/DebugFile:get", data)

    def wifi_driver_stats(self) -> str:
        """Get Wi-Fi driver statistics"""
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Debug:getWifiDriverStats", data)

    @write
    def save_log_file(self, wait: float = 0) -> str:
        """Save a log file on the router for technical support, like "Save the log data on the Internet-Box" in the
        web UI's troubleshooting page. Once it's saved, status() shows "FileStatus": "Ready". The router saves it after
        it answers: for a moment, status() still shows the last file's "Ready", then "Generating" until it's saved,
        which took 40 seconds on an Internet Box 5 Pro. An Internet Box 2 took several minutes. Give wait to wait for it.

        The file stays on the router: on regular firmware it can't be downloaded (the web UI's download link, /debug,
        only works on developer firmware; otherwise the router answers 503). It can't be deleted either: the router
        refuses DeleteFile for the admin account. Saving another log file replaces it.

        Args:
            wait (float): seconds to wait until the file is saved, e.g. 600. 0 returns once the router answers.

        Returns:
            str: response content

        Raises:
            TimeoutError: if the file isn't saved within wait seconds.

        """
        data = {"parameters": {"GenerateFile": True}}
        response = self.post("/sysbus/NMC/Debug/DebugFile:set", data)
        if wait > 0:
            self._wait_until_saved(wait)
        return response

    def _file_status(self) -> str | None:
        return (json.loads(self.status()).get("status") or {}).get("FileStatus")

    def _wait_until_saved(self, wait: float) -> None:
        """Wait until status() shows the new log file is saved: first until it no longer shows the last one's "Ready",
        then until it shows "Ready" again. A router that never leaves "Ready" has saved it already."""
        deadline = time.monotonic() + wait
        started_by = time.monotonic() + min(wait, _START_TIME)
        while (status := self._file_status()) == "Ready":
            if time.monotonic() >= started_by:
                return
            time.sleep(_START_POLL)
        while status != "Ready":
            if time.monotonic() >= deadline:
                raise TimeoutError(f"The router hadn't saved the log file after {wait:g} seconds: its FileStatus is still {status!r}.")
            time.sleep(_SAVE_POLL)
            status = self._file_status()

    @write
    def save_wifi_logs(self) -> str:
        """Save the current Wi-Fi debug information on the router, like the web UI's WLAN debugging option. Run it
        before save_log_file() to add it to the log file.

        Returns:
            str: response content

        """
        data = {"parameters": {}}
        return self.post("/sysbus/NMC/Debug:generateWiFiLogs", data)
