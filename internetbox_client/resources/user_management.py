from internetbox_client.utils.APIClient import APIClient


class UserManagement(APIClient):
    """Logins to the router: the user log and the login counts."""

    def user_log(self) -> str:
        """Get user management log"""
        data = {"parameters": {}}
        return self.post("/sysbus/UserManagement:getUserLog", data)

    def login_counters(self) -> str:
        """Count the logins to the router that worked and failed.

        LoginSuccessCounter counts every login, this library's included: one per session, e.g. one when the exporter
        starts. LoginFailureCounter counts logins with a wrong password. AdminWebuiSuccessCounter stayed at 0 (seen on
        an Internet Box 4).

        Returns:
            str: response content, e.g. {"status": {"LoginSuccessCounter": 146, "LoginFailureCounter": 0,
                "AdminWebuiSuccessCounter": 0}}

        """
        data = {"parameters": {}}
        return self.post("/sysbus/UserManagement:getLoginCounters", data)
