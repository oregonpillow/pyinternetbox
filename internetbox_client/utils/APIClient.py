from __future__ import annotations

import contextlib
import http.cookiejar
import ipaddress
import logging
import math
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Mapping
from urllib.parse import urljoin, urlsplit

import requests
import urllib3  # deptry: ignore[DEP003]

logger = logging.getLogger(__name__)

# (connect, read) seconds. The short connect timeout makes an unreachable host fail fast
# instead of hanging; the read timeout leaves room for slow router endpoints.
DEFAULT_TIMEOUT: tuple[float, float] = (5, 30)
# Configuration backups and restores take longer: the web UI waits up to 200 s for a backup.
TRANSFER_TIMEOUT: tuple[float, float] = (5, 200)
# Scanning for Wi-Fi networks: an Internet Box 5 Pro took 38 s on 6 GHz and 20 s on 2.4 GHz.
SCAN_TIMEOUT: tuple[float, float] = (5, 120)

_NO_AUTH_HEADERS = {
    "Authorization": "X-Sah null",
    "X-Context": "null",
    "Content-Type": "application/x-sah-ws-4-call+json",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}


def _split_hostname(hostname: str) -> tuple[str, str, int | None]:
    """The scheme, host and port of a user-supplied hostname, e.g. ("http", "192.168.1.1", None). Without a scheme:
    https. Port 80 of an http:// hostname is left out."""
    raw = hostname.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    port = parts.port

    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme {parts.scheme!r} in hostname {hostname!r}; use https:// or http://.")
    if not host:
        raise ValueError(f"Invalid hostname {hostname!r}.")
    return scheme, host, None if scheme == "http" and port == 80 else port


def normalize_hostname(hostname: str) -> str:
    """Return ``https://host[:port]`` for any user-supplied hostname.

    Adds a missing scheme, turns ``http://`` into ``https://`` and drops any
    path, query or trailing slash. For an ``http://`` hostname,
    :class:`SessionManager` switches to plain HTTP if the router doesn't
    serve HTTPS, e.g. an Internet Box 2.
    """
    _, host, port = _split_hostname(hostname)
    return f"https://{host}:{port}" if port else f"https://{host}"


def _plain_http_url(hostname: str) -> str | None:
    """``http://host[:port]`` for an ``http://`` hostname, else None."""
    scheme, host, port = _split_hostname(hostname)
    if scheme != "http":
        return None
    return f"http://{host}:{port}" if port else f"http://{host}"


def connection_refused(error: requests.ConnectionError) -> bool:
    """Whether the router refused the connection: nothing listens on the port, e.g. HTTPS's on an Internet Box 2."""
    cause = error.args[0] if error.args else None
    cause = getattr(cause, "reason", cause)
    while isinstance(cause, BaseException):
        if isinstance(cause, ConnectionRefusedError):
            return True
        cause = cause.__cause__ or cause.__context__
    return False


def _is_ip_address(base_url: str) -> bool:
    try:
        ipaddress.ip_address(urlsplit(base_url).hostname or "")
    except ValueError:
        return False
    return True


_UNVERIFIED_IP_ADDRESS = (
    "Connecting by IP address: SSL certificate verification disabled (the certificate is only valid for "
    "internetbox.swisscom.ch). Pass --insecure / -k (or set IB_SSL_VERIFY=false) to hide this warning."
)


def _resolve_ssl_verify(base_url: str, ssl_verify: bool | None) -> tuple[bool, bool]:
    """Decide whether to verify TLS certificates, and whether to warn that they aren't.

    Priority: explicit argument, then ``IB_SSL_VERIFY``, then auto-detect.
    The gateway's certificate is issued for ``internetbox.swisscom.ch``, so
    verification can never succeed when connecting by IP address: that's
    the only case that warns.
    """
    if ssl_verify is not None:
        return ssl_verify, False
    env = os.getenv("IB_SSL_VERIFY")
    if env is not None:
        return env.lower() != "false", False
    if _is_ip_address(base_url):
        return False, True
    return True, False


def resolve_timeout(timeout: float | tuple[float, float] | None) -> tuple[float, float] | None:
    """The (connect, read) timeout: *timeout*, else ``IB_TIMEOUT``, else None for the default.

    A number is the seconds to wait for each answer. Connecting keeps its short limit, so an unreachable router still
    fails fast. A (connect, read) pair sets both, as in requests.
    """
    if timeout is None:
        env = os.getenv("IB_TIMEOUT")
        if not env:
            return None
        try:
            timeout = float(env)
        except ValueError:
            raise ValueError(f"IB_TIMEOUT must be a number of seconds, got {env!r}") from None
    connect, read = timeout if isinstance(timeout, (tuple, list)) else (DEFAULT_TIMEOUT[0], timeout)
    if not all(isinstance(t, (int, float)) and math.isfinite(t) and t > 0 for t in (connect, read)):
        raise ValueError(f"timeout must be a positive number of seconds or a (connect, read) pair of them, got {timeout!r}")
    return (connect, read)


def _router_errors(response: requests.Response) -> str:
    """The reasons the router gave for refusing a request, e.g. "Invalid port-range (InternalPort, ExternalPort)"."""
    try:
        return "; ".join(f"{error.get('description')} ({error.get('info')})" for error in response.json()["errors"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return ""


def _checked(response: requests.Response) -> requests.Response:
    """The response, unless it's an HTTP error. The error's message ends with the reasons the router gave, if any."""
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        if reasons := _router_errors(response):
            raise requests.HTTPError(f"{exc}\nRouter says: {reasons}", response=response) from None
        raise
    return response


class _NoCookies(http.cookiejar.DefaultCookiePolicy):
    """Keeps the router's cookies out of the shared requests session: each request sends its session's cookie itself."""

    def set_ok(self, cookie: http.cookiejar.Cookie, request: Any) -> bool:
        return False


@dataclass(frozen=True)
class _Context:
    """A session on the router: its context ID and its cookie. The router refuses a request that doesn't have both, so
    they're replaced together."""

    id: str
    cookies: dict[str, str]

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"X-Sah {self.id}"}


class LoginRefusedError(requests.HTTPError):
    """The router refused the login: the password or the user name is wrong.

    The password isn't sent again after that, see :class:`SessionManager`.
    """

    def __init__(self, response: requests.Response | None = None) -> None:
        super().__init__(
            "The router refused the login: the password or the user name is wrong. They aren't sent again: after 5 wrong "
            "passwords in a row, the router blocks logins for a while.",
            response=response,
        )


class LoginBlockedError(requests.HTTPError):
    """The router blocks logins for a while, after too many wrong passwords in a row (5 on an Internet Box 4).

    Attributes:
        wait (int): seconds until the router accepts logins again.
    """

    def __init__(self, wait: int, response: requests.Response | None = None) -> None:
        self.wait = wait
        super().__init__(f"Too many wrong passwords: the router blocks logins for {wait} s. Try again after that.", response=response)


def _login_wait(response: requests.Response) -> int | None:
    """The seconds a login's answer says logins are blocked for, or None if they aren't.

    Like the web UI: a blocked login's answer has the wait as "waittime" in its first error, whatever its HTTP status.
    A wrong password's answer has no errors.
    """
    try:
        wait = response.json()["errors"][0]["waittime"]
    except (LookupError, TypeError, ValueError):
        return None
    # Only 0 to 9: str.isdigit() also accepts e.g. "²", which int() refuses. json() accepts NaN and Infinity.
    if isinstance(wait, str) and wait.strip().isascii() and wait.strip().isdigit():
        wait = int(wait)
    if isinstance(wait, bool) or not isinstance(wait, int | float) or (isinstance(wait, float) and not math.isfinite(wait)):
        return None
    return max(0, math.ceil(wait))


class SessionManager:
    """Manages a single authenticated session to the Internet Box.

    Handles authentication via the SoftAtHome web services API (``/ws``
    endpoint). A session is created by calling ``createContext`` on the
    ``sah.Device.Information`` service. The resulting context ID and
    session cookie are stored and sent with every subsequent request.
    When the router ends the session, e.g. after a while without requests,
    the next request logs in again. Threads sharing an instance log in once.

    A password the router refused isn't sent again: after 5 wrong passwords
    in a row, the router blocks logins for a while, and a process that runs
    for long would get there on its own, e.g. after the router's password was
    changed. Later requests raise :class:`LoginRefusedError` at once, without
    asking the router. A new instance tries again.

    Supports the context-manager protocol so sessions are automatically
    closed on exit.

    For an ``http://`` hostname, the first request finds out whether the
    router serves HTTPS, as an Internet Box 4 and 5 Pro do, and uses it if it
    does. If the router refuses HTTPS but answers HTTP, as an Internet Box 2
    does, ``base_url`` becomes the ``http://`` address: the password then
    crosses the home network unencrypted. Any other hostname uses HTTPS only.
    """

    def __init__(
        self,
        hostname: str = os.getenv("IB_HOSTNAME", "https://internetbox.swisscom.ch"),
        password: str = os.getenv("IB_PASSWORD", ""),
        username: str = os.getenv("IB_USERNAME", "admin"),
        application_name: str = "webui",
        ssl_verify: bool | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.base_url = normalize_hostname(hostname)
        # The plain HTTP address of an http:// hostname, until the first request has found out whether the router serves HTTPS.
        self._http_url = _plain_http_url(hostname)
        self._scheme_lock = threading.Lock()
        self.timeout = timeout
        ssl_verify, warn = _resolve_ssl_verify(self.base_url, ssl_verify)
        # For an http:// hostname, _choose_scheme() warns once the router turns out to serve HTTPS: plain HTTP has no certificate.
        self._warn_unverified = warn and self._http_url is not None
        if warn and self._http_url is None:
            logger.warning(_UNVERIFIED_IP_ADDRESS)
        self.application_name = application_name
        self._username = username
        self._password = password
        self.session = requests.Session()
        self.session.verify = ssl_verify
        if not ssl_verify:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        self.session.headers["Content-Type"] = "application/x-sah-ws-4-call+json"
        # Each request sends the context ID and cookie of the session it was sent with, never those the requests session
        # holds: the router's answer to a session that has ended deletes the cookie, and with threads it can arrive after
        # another thread has logged in again, which would then delete the new session's cookie.
        self.session.cookies.set_policy(_NoCookies())
        self._context: _Context | None = None
        # Held while logging in, so threads sharing the session log in once instead of replacing each other's session.
        self._login_lock = threading.Lock()
        self._refused: requests.Response | None = None  # the answer to a refused password, which isn't sent again

    @property
    def auth_url(self) -> str:
        return urljoin(self.base_url, "ws")

    def _choose_scheme(self) -> None:
        """For an http:// hostname, before the first request: keep HTTPS if the router serves it, else use plain HTTP.

        Only a refused HTTPS connection switches to HTTP, and only if the router then answers HTTP. A router that doesn't
        answer keeps HTTPS for now and is asked again on the next request. A certificate error means the router serves
        HTTPS, so it keeps HTTPS for good.
        """
        if self._http_url is None:
            return
        with self._scheme_lock:
            if (http_url := self._http_url) is None:
                return
            try:
                self._probe(self.base_url)
            except requests.exceptions.SSLError:
                pass  # The request that follows reports the certificate problem.
            except requests.ConnectionError as error:
                if not connection_refused(error):
                    raise
                try:
                    self._probe(http_url)
                except requests.ConnectionError:
                    raise error from None
                logger.warning(
                    "The router at %s doesn't serve HTTPS: using plain HTTP, so the password crosses the home network unencrypted.",
                    http_url,
                )
                self.base_url = http_url
            if self._warn_unverified and self.base_url.startswith("https://"):
                logger.warning(_UNVERIFIED_IP_ADDRESS)
            self._http_url = None

    def _probe(self, url: str) -> None:
        """Connect to url and read only the answer's status and headers, not e.g. the web UI's 400 KB page."""
        self.session.get(url, timeout=self.timeout, stream=True, allow_redirects=False).close()

    @property
    def context_id(self) -> str | None:
        """The session's context ID, or None before the first login and after logging out."""
        return self._context.id if self._context else None

    def _ensure_authenticated(self) -> _Context:
        """The session to send a request with. The first request that needs it logs in."""
        if (context := self._context) is not None:
            return context
        with self._login_lock:
            return self._context or self._login()

    def _login(self) -> _Context:
        """Log in, and keep the session's context ID and cookie.

        Raises:
            LoginBlockedError: if the router blocks logins for a while, after too many wrong passwords.
            LoginRefusedError: if the router refused the password, now or before.
            requests.HTTPError: if the router refuses the login for another reason.
        """
        if self._refused is not None:
            raise LoginRefusedError(response=self._refused)
        self._choose_scheme()

        login_data = {
            "service": "sah.Device.Information",
            "method": "createContext",
            "parameters": {"applicationName": self.application_name, "username": self._username, "password": self._password},
        }

        login_response = self.session.post(
            url=self.auth_url, json=login_data, headers={"Authorization": "X-Sah-Login"}, timeout=self.timeout
        )
        if (wait := _login_wait(login_response)) is not None:
            raise LoginBlockedError(wait, response=login_response)
        if login_response.status_code == 401:
            self._refused = login_response
            raise LoginRefusedError(response=login_response)
        login_response.raise_for_status()

        cookies = {cookie.name: cookie.value for cookie in login_response.cookies if cookie.value is not None}
        self._context = _Context(login_response.json()["data"]["contextID"], cookies)
        return self._context

    def _login_again(self, refused: _Context) -> _Context:
        """Replace the session the router refused with a new one, unless another thread has done so already."""
        with self._login_lock:
            current = self._context
            if current is not None and current is not refused:
                return current
            if current is not None:
                # The session may still be valid if only the endpoint refused it: end it rather than leave it open.
                with contextlib.suppress(requests.RequestException):
                    self._logout(current)
            return self._login()

    def _logout(self, context: _Context) -> None:
        logout_data = {
            "service": "sah.Device.Information",
            "method": "releaseContext",
            "parameters": {"applicationName": self.application_name},
        }

        try:
            self.session.post(
                url=self.auth_url,
                json=logout_data,
                headers={"Authorization": f"X-Sah-Logout {context.id}"},
                cookies=context.cookies,
                timeout=self.timeout,
            )
        finally:
            self._context = None

    def close(self) -> None:
        """Log out and close the underlying HTTP session.

        Sends a ``releaseContext`` RPC to invalidate the session token
        on the gateway, then closes the underlying ``requests.Session``.
        """
        if (context := self._context) is None:
            return

        try:
            self._logout(context)
        finally:
            self.session.close()

    def __enter__(self) -> SessionManager:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None) -> bool:
        self.close()
        return False

    def _send(self, send: Callable[[_Context], requests.Response]) -> requests.Response:
        """Send a request with the session, logging in first if there's none yet.

        The router answers HTTP 401 once the session has ended: after SessionTimeout without requests (600 s on an
        Internet Box 4, see HTTPService:get), a restart or a logout. The request is then sent once more with a new
        session. Some endpoints answer 401 to every session, so a second 401 is raised. A 401 means the router didn't run
        the request, so resending it is safe.

        Raises:
            LoginRefusedError: if the router refused the password, now or before.
            LoginBlockedError: if the router blocks logins for a while, after too many wrong passwords.
            requests.HTTPError: if the router refuses the request. The message ends with the reasons the router gave,
                if any, e.g. "Router says: Invalid port-range (InternalPort, ExternalPort)".
        """
        context = self._ensure_authenticated()
        response = send(context)
        if response.status_code == 401:
            logger.info("The router refused the session; logging in again.")
            response = send(self._login_again(context))
        return _checked(response)

    def get(self, endpoint: str | None = None, auth_required: bool = True) -> str:
        """Send an HTTP GET request to the gateway."""
        self._choose_scheme()
        url = urljoin(self.base_url, endpoint) if endpoint else self.base_url
        if not auth_required:
            return _checked(self.session.get(url=url, headers=_NO_AUTH_HEADERS, timeout=self.timeout)).text
        return self._send(
            lambda context: self.session.get(url=url, headers=context.headers, cookies=context.cookies, timeout=self.timeout)
        ).text

    def post(
        self,
        endpoint: str | None = None,
        data: Mapping[str, Any] | None = None,
        auth_required: bool = True,
        *,
        timeout: float | tuple[float, float] | None = None,
    ) -> str:
        """Send an HTTP POST request to the gateway. timeout replaces the session's for this request."""
        self._choose_scheme()
        url = urljoin(self.base_url, endpoint) if endpoint else self.base_url
        timeout = self.timeout if timeout is None else timeout
        if not auth_required:
            return _checked(self.session.post(url=url, json=data, headers=_NO_AUTH_HEADERS, timeout=timeout)).text
        return self._send(
            lambda context: self.session.post(url=url, json=data, headers=context.headers, cookies=context.cookies, timeout=timeout)
        ).text

    def download(self, endpoint: str) -> str:
        """Download a file the way the web UI does: a GET request with the session's context ID as a query parameter."""
        self._choose_scheme()
        url = urljoin(self.base_url, endpoint)
        return self._send(
            lambda context: self.session.get(
                url=url, params={"context": context.id}, headers=context.headers, cookies=context.cookies, timeout=TRANSFER_TIMEOUT
            )
        ).text

    def upload(self, endpoint: str, field: str, filename: str, content: bytes) -> str:
        """Upload a file the way the web UI's forms do: multipart/form-data, with the session's context ID first."""
        self._choose_scheme()
        url = urljoin(self.base_url, endpoint)
        return self._send(
            lambda context: self.session.post(
                url=url,
                data={"context": context.id},
                files={field: (filename, content, "application/octet-stream")},
                # Without the session's JSON content type, so requests sets the multipart one.
                headers={**context.headers, "Content-Type": None},
                cookies=context.cookies,
                timeout=TRANSFER_TIMEOUT,
            )
        ).text


class APIClient:
    """Base class for Internet Box API resource groups.

    Each resource class (e.g. ``Wifi``, ``Devices``) inherits from this
    class and gains ``get()`` / ``post()`` helpers that delegate to a
    shared :class:`SessionManager`.
    """

    def __init__(
        self,
        session_manager: SessionManager | None = None,
        *,
        hostname: str = "https://internetbox.swisscom.ch",
        password: str = "",
        username: str = "admin",
        application_name: str = "webui",
    ) -> None:
        if session_manager is not None:
            self._sm = session_manager
            self._owns_session = False
        else:
            self._sm = SessionManager(hostname=hostname, password=password, username=username, application_name=application_name)
            self._owns_session = True

    @property
    def base_url(self) -> str:
        return self._sm.base_url

    @property
    def session(self) -> requests.Session:
        return self._sm.session

    def close_session(self) -> None:
        if self._owns_session:
            self._sm.close()

    def get(self, endpoint: str | None = None, auth_required: bool = True) -> str:
        return self._sm.get(endpoint, auth_required)

    def post(
        self,
        endpoint: str | None = None,
        data: Mapping[str, Any] | None = None,
        auth_required: bool = True,
        *,
        timeout: float | tuple[float, float] | None = None,
    ) -> str:
        if timeout is None:
            return self._sm.post(endpoint, data, auth_required)
        return self._sm.post(endpoint, data, auth_required, timeout=timeout)

    def download(self, endpoint: str) -> str:
        return self._sm.download(endpoint)

    def upload(self, endpoint: str, field: str, filename: str, content: bytes) -> str:
        return self._sm.upload(endpoint, field, filename, content)
