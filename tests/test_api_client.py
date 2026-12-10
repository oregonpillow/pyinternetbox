"""Tests for SessionManager and APIClient."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests

from internetbox_client.utils.APIClient import (
    DEFAULT_TIMEOUT,
    SCAN_TIMEOUT,
    TRANSFER_TIMEOUT,
    _NO_AUTH_HEADERS,
    APIClient,
    LoginBlockedError,
    LoginRefusedError,
    SessionManager,
    _Context,
    _plain_http_url,
    connection_refused,
    normalize_hostname,
    resolve_timeout,
)

# ── Hostname normalisation / SSL verification ─────────────────────────


class TestNormalizeHostname:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("192.168.0.254", "https://192.168.0.254"),
            ("192.168.0.254:8443", "https://192.168.0.254:8443"),
            ("http://192.168.0.254", "https://192.168.0.254"),
            ("http://192.168.0.254:80", "https://192.168.0.254"),
            ("http://192.168.0.254:8080", "https://192.168.0.254:8080"),
            ("HTTPS://Box.Local/", "https://box.local"),
            ("https://box.local/some/path?x=1", "https://box.local"),
            ("  internetbox.swisscom.ch  ", "https://internetbox.swisscom.ch"),
            ("[fe80::1]", "https://[fe80::1]"),
        ],
    )
    def test_normalize(self, raw: str, expected: str) -> None:
        assert normalize_hostname(raw) == expected

    @pytest.mark.parametrize("raw", ["ftp://box.local", "https://", ""])
    def test_invalid(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_hostname(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("http://192.168.1.1", "http://192.168.1.1"),
            ("HTTP://192.168.1.1:80/", "http://192.168.1.1"),
            ("http://192.168.1.1:8080", "http://192.168.1.1:8080"),
            ("https://192.168.1.1", None),
            ("192.168.1.1", None),
        ],
    )
    def test_plain_http_address(self, raw: str, expected: str | None) -> None:
        assert _plain_http_url(raw) == expected


def _refused_error() -> requests.ConnectionError:
    """The error requests raises when nothing listens on the port, as on HTTPS's on an Internet Box 2."""
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    try:
        requests.get(f"http://127.0.0.1:{port}/", timeout=5)
    except requests.ConnectionError as error:
        return error
    raise AssertionError(f"port {port} answered")


class TestConnectionRefused:
    def test_refused(self) -> None:
        assert connection_refused(_refused_error())

    @pytest.mark.parametrize(
        "error", [requests.ConnectionError(), requests.ConnectionError("reset"), requests.exceptions.ConnectTimeout("timed out")]
    )
    def test_other_errors(self, error: requests.ConnectionError) -> None:
        assert not connection_refused(error)


class TestPlainHttp:
    """An http:// hostname uses HTTPS if the router serves it, as an Internet Box 4 and 5 Pro do, else plain HTTP, all
    an Internet Box 2 serves."""

    @staticmethod
    def _sm(
        hostname: str, answer: Callable[[requests.PreparedRequest], requests.Response | Exception], ssl_verify: bool | None = False
    ) -> SessionManager:
        """A session whose requests get answer(request): a response, or an exception to raise."""
        sm = SessionManager(hostname=hostname, password="secret", ssl_verify=ssl_verify)

        def send(request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
            result = answer(request)
            if isinstance(result, Exception):
                raise result
            result.raw = MagicMock()  # the probe closes its answer
            return result

        sm.session.send = MagicMock(side_effect=send)
        return sm

    @staticmethod
    def _sent(sm: SessionManager) -> list[str]:
        return [call.args[0].url for call in sm.session.send.call_args_list]

    @staticmethod
    def _internet_box_2(request: requests.PreparedRequest) -> requests.Response | Exception:
        if request.url.startswith("https://"):
            return _refused_error()
        if request.url.endswith("/ws"):
            return _login_response("ctx-1")
        return _response(200, b'{"status": "ok"}')

    def test_a_router_without_https_is_used_over_http(self, caplog: pytest.LogCaptureFixture) -> None:
        sm = self._sm("http://192.0.2.1", self._internet_box_2)
        assert sm.post("/sysbus/DNS:get") == '{"status": "ok"}'
        assert sm.get("/sysbus/NMC/Guest") == '{"status": "ok"}'
        # The password is only sent once HTTPS was refused.
        assert self._sent(sm) == [
            "https://192.0.2.1/",
            "http://192.0.2.1/",
            "http://192.0.2.1/ws",
            "http://192.0.2.1/sysbus/DNS:get",
            "http://192.0.2.1/sysbus/NMC/Guest",
        ]
        assert (sm.base_url, sm.auth_url) == ("http://192.0.2.1", "http://192.0.2.1/ws")
        assert "doesn't serve HTTPS" in caplog.text

    def test_file_transfers_too(self) -> None:
        sm = self._sm("http://192.0.2.1:8080", self._internet_box_2)
        sm.download("/backup")
        sm.upload("/restore", "restore", "internetbox.cfg", b"QUJD\n")
        assert self._sent(sm)[-2:] == ["http://192.0.2.1:8080/backup?context=ctx-1", "http://192.0.2.1:8080/restore"]

    def test_logging_in_first(self) -> None:
        """The exporter logs in before its first request."""
        sm = self._sm("http://192.0.2.1", self._internet_box_2)
        sm._ensure_authenticated()
        assert self._sent(sm) == ["https://192.0.2.1/", "http://192.0.2.1/", "http://192.0.2.1/ws"]

    def test_a_router_with_https_keeps_it(self) -> None:
        """An Internet Box 4 or 5 Pro given as http://, e.g. from a browser's address bar."""
        sm = self._sm("http://192.0.2.1", lambda request: _response(200))
        sm.post("/sysbus/DNS:get", auth_required=False)
        sm.post("/sysbus/NMC:get", auth_required=False)
        assert self._sent(sm) == ["https://192.0.2.1/", "https://192.0.2.1/sysbus/DNS:get", "https://192.0.2.1/sysbus/NMC:get"]
        assert sm.base_url == "https://192.0.2.1"

    def test_no_certificate_warning_over_http(self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
        """Plain HTTP has no certificate to check."""
        monkeypatch.delenv("IB_SSL_VERIFY", raising=False)
        sm = self._sm("http://192.0.2.1", self._internet_box_2, ssl_verify=None)
        sm.post("/sysbus/DNS:get")
        assert "certificate verification disabled" not in caplog.text

    def test_certificate_warning_once_https_is_used(self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("IB_SSL_VERIFY", raising=False)
        sm = self._sm("http://192.0.2.1", lambda request: _response(200), ssl_verify=None)
        assert "certificate verification disabled" not in caplog.text
        sm.post("/sysbus/DNS:get", auth_required=False)
        sm.post("/sysbus/NMC:get", auth_required=False)
        assert caplog.text.count("certificate verification disabled") == 1
        assert sm.session.verify is False

    def test_the_probe_reads_only_the_headers(self) -> None:
        sm = self._sm("http://192.0.2.1", lambda request: _response(200))
        sm.post("/sysbus/DNS:get", auth_required=False)
        probe = sm.session.send.call_args_list[0].kwargs
        assert (probe["stream"], probe["allow_redirects"]) == (True, False)

    def test_a_certificate_error_keeps_https(self) -> None:
        answers = iter([requests.exceptions.SSLError("certificate verify failed"), _response(200), _response(200)])
        sm = self._sm("http://192.0.2.1", lambda request: next(answers))
        sm.post("/sysbus/DNS:get", auth_required=False)
        sm.post("/sysbus/DNS:get", auth_required=False)
        assert self._sent(sm) == ["https://192.0.2.1/", "https://192.0.2.1/sysbus/DNS:get", "https://192.0.2.1/sysbus/DNS:get"]

    def test_a_router_that_does_not_answer_is_asked_again(self) -> None:
        answers = iter([requests.exceptions.ConnectTimeout("timed out"), _response(200), _response(200)])
        sm = self._sm("http://192.0.2.1", lambda request: next(answers))
        with pytest.raises(requests.exceptions.ConnectTimeout):
            sm.post("/sysbus/DNS:get", auth_required=False)
        sm.post("/sysbus/DNS:get", auth_required=False)
        assert self._sent(sm) == ["https://192.0.2.1/", "https://192.0.2.1/", "https://192.0.2.1/sysbus/DNS:get"]

    def test_refused_on_both_raises_and_asks_again(self) -> None:
        refused = _refused_error()
        sm = self._sm("http://192.0.2.1", lambda request: refused)
        for _ in range(2):
            with pytest.raises(requests.ConnectionError):
                sm.post("/sysbus/DNS:get")
        assert self._sent(sm) == ["https://192.0.2.1/", "http://192.0.2.1/"] * 2
        assert sm.base_url == "https://192.0.2.1"

    @pytest.mark.parametrize("hostname", ["192.0.2.1", "https://192.0.2.1"])
    def test_other_hostnames_never_use_http(self, hostname: str) -> None:
        refused = _refused_error()
        sm = self._sm(hostname, lambda request: refused)
        with pytest.raises(requests.ConnectionError):
            sm.post("/sysbus/DNS:get", auth_required=False)
        assert self._sent(sm) == ["https://192.0.2.1/sysbus/DNS:get"]

    def test_threads_ask_once(self) -> None:
        probing, finish_probe = threading.Event(), threading.Event()

        def slow_probe(request: requests.PreparedRequest) -> requests.Response:
            if request.url == "https://192.0.2.1/":
                probing.set()
                finish_probe.wait(5)
            return _response(200)

        sm = self._sm("http://192.0.2.1", slow_probe)
        first = threading.Thread(target=sm.post, args=("/sysbus/DNS:get",), kwargs={"auth_required": False})
        first.start()
        probing.wait(5)
        second = threading.Thread(target=sm.post, args=("/sysbus/NMC:get",), kwargs={"auth_required": False})
        second.start()
        time.sleep(0.1)  # the second thread waits for the first one's probe
        finish_probe.set()
        first.join(5)
        second.join(5)
        assert self._sent(sm).count("https://192.0.2.1/") == 1


class TestSslVerify:
    @pytest.fixture(autouse=True)
    def _no_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("IB_SSL_VERIFY", raising=False)

    def test_hostname_verifies(self) -> None:
        assert SessionManager(hostname="https://internetbox.swisscom.ch").session.verify is True

    @pytest.mark.parametrize("host", ["192.168.0.254", "http://192.168.0.254:80", "[fe80::1]"])
    def test_ip_auto_insecure(self, host: str) -> None:
        assert SessionManager(hostname=host).session.verify is False

    @pytest.mark.parametrize(("ssl_verify", "warned"), [(None, True), (False, False)])
    def test_ip_warns_unless_told(self, caplog: pytest.LogCaptureFixture, ssl_verify: bool | None, warned: bool) -> None:
        SessionManager(hostname="192.168.0.254", ssl_verify=ssl_verify)
        assert ("certificate verification disabled" in caplog.text) is warned

    def test_explicit_overrides_ip(self) -> None:
        assert SessionManager(hostname="192.168.0.254", ssl_verify=True).session.verify is True

    def test_explicit_insecure(self) -> None:
        assert SessionManager(hostname="internetbox.swisscom.ch", ssl_verify=False).session.verify is False

    def test_env_overrides_ip(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("IB_SSL_VERIFY", "true")
        assert SessionManager(hostname="192.168.0.254").session.verify is True


class TestResolveTimeout:
    @pytest.fixture(autouse=True)
    def _no_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("IB_TIMEOUT", raising=False)

    def test_none_keeps_the_default(self) -> None:
        assert resolve_timeout(None) is None

    @pytest.mark.parametrize(("timeout", "expected"), [(60, (5, 60)), (2.5, (5, 2.5)), ((3, 90), (3, 90)), ([3, 90], (3, 90))])
    def test_a_number_is_the_wait_for_an_answer(self, timeout: object, expected: tuple) -> None:
        assert resolve_timeout(timeout) == expected

    def test_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("IB_TIMEOUT", "45")
        assert resolve_timeout(None) == (5, 45)
        assert resolve_timeout(10) == (5, 10)

    def test_env_not_a_number(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("IB_TIMEOUT", "soon")
        with pytest.raises(ValueError, match="IB_TIMEOUT must be a number of seconds, got 'soon'"):
            resolve_timeout(None)

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), (5, 0), (0, 30), "30", (5,)])
    def test_invalid(self, timeout: object) -> None:
        with pytest.raises((ValueError, TypeError)):
            resolve_timeout(timeout)


# ── SessionManager ────────────────────────────────────────────────────


class TestSessionManagerInit:
    """Test SessionManager construction (login flow)."""

    def _make_login_response(self, context_id: str = "ctx-123") -> MagicMock:
        resp = MagicMock(spec=requests.Response)
        resp.status_code = 200
        resp.json.return_value = {"data": {"contextID": context_id}}
        resp.raise_for_status = MagicMock()
        resp.cookies = requests.cookies.RequestsCookieJar()
        return resp

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def test_successful_login(self, mock_session_cls: MagicMock) -> None:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        mock_session.post.return_value = self._make_login_response("ctx-abc")

        sm = SessionManager(hostname="https://box.local", password="secret", username="admin")
        sm._ensure_authenticated()

        assert sm.context_id == "ctx-abc"
        assert sm.base_url == "https://box.local"
        mock_session.post.assert_called_once()
        call_kwargs = mock_session.post.call_args
        assert call_kwargs.kwargs["url"] == "https://box.local/ws"
        login_data = call_kwargs.kwargs["json"]
        assert login_data["parameters"]["password"] == "secret"

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def test_login_failure_raises(self, mock_session_cls: MagicMock) -> None:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        mock_session.post.return_value.raise_for_status.side_effect = requests.exceptions.HTTPError("401")

        sm = SessionManager(password="wrong")
        with pytest.raises(requests.exceptions.HTTPError):
            sm._ensure_authenticated()


class TestSessionManagerClose:
    """Test SessionManager.close() logout flow."""

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def _build_sm(self, mock_session_cls: MagicMock) -> tuple[SessionManager, MagicMock]:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        resp = MagicMock()
        resp.json.return_value = {"data": {"contextID": "ctx-1"}}
        mock_session.post.return_value = resp
        sm = SessionManager(password="p")
        sm._ensure_authenticated()
        mock_session.reset_mock()
        return sm, mock_session

    def test_close_sends_logout(self) -> None:
        sm, mock_session = self._build_sm()
        sm.close()

        mock_session.post.assert_called_once()
        logout_data = mock_session.post.call_args.kwargs["json"]
        assert logout_data["method"] == "releaseContext"
        assert sm.context_id is None
        mock_session.close.assert_called_once()

    def test_close_noop_when_no_context(self) -> None:
        sm, mock_session = self._build_sm()
        sm._context = None
        sm.close()
        mock_session.post.assert_not_called()


class TestSessionManagerContextManager:
    @patch("internetbox_client.utils.APIClient.requests.Session")
    def test_enter_returns_self(self, mock_session_cls: MagicMock) -> None:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        resp = MagicMock()
        resp.json.return_value = {"data": {"contextID": "ctx-1"}}
        mock_session.post.return_value = resp

        sm = SessionManager(password="p")
        assert sm.__enter__() is sm

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def test_exit_calls_close(self, mock_session_cls: MagicMock) -> None:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        resp = MagicMock()
        resp.json.return_value = {"data": {"contextID": "ctx-1"}}
        mock_session.post.return_value = resp

        sm = SessionManager(password="p")
        sm.__exit__(None, None, None)
        assert sm.context_id is None


class TestSessionManagerRequests:
    """Test get/post delegation."""

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def _build_sm(self, mock_session_cls: MagicMock) -> tuple[SessionManager, MagicMock]:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        resp = MagicMock()
        resp.json.return_value = {"data": {"contextID": "ctx-1"}}
        mock_session.post.return_value = resp
        sm = SessionManager(password="p")
        sm._ensure_authenticated()
        mock_session.reset_mock()
        return sm, mock_session

    def test_get_authenticated(self) -> None:
        sm, mock_session = self._build_sm()
        mock_session.get.return_value = MagicMock(text="ok")
        result = sm.get("/foo")
        assert result == "ok"
        call_kwargs = mock_session.get.call_args
        assert call_kwargs.kwargs["headers"] == {"Authorization": "X-Sah ctx-1"}

    def test_get_unauthenticated(self) -> None:
        sm, mock_session = self._build_sm()
        mock_session.get.return_value = MagicMock(text="ok")
        sm.get("/foo", auth_required=False)
        call_kwargs = mock_session.get.call_args
        assert call_kwargs.kwargs["headers"] == _NO_AUTH_HEADERS

    def test_post_with_data(self) -> None:
        sm, mock_session = self._build_sm()
        mock_session.post.return_value = MagicMock(text='{"status":"ok"}')
        result = sm.post("/ws", data={"key": "val"})
        assert result == '{"status":"ok"}'
        call_kwargs = mock_session.post.call_args
        assert call_kwargs.kwargs["json"] == {"key": "val"}

    def test_requests_use_timeout(self) -> None:
        sm, mock_session = self._build_sm()
        sm.get("/foo")
        sm.post("/bar")
        assert mock_session.get.call_args.kwargs["timeout"] == DEFAULT_TIMEOUT
        assert mock_session.post.call_args.kwargs["timeout"] == DEFAULT_TIMEOUT

    def test_post_takes_a_timeout_for_one_request(self) -> None:
        sm, mock_session = self._build_sm()
        sm.post("/scan", timeout=SCAN_TIMEOUT)
        assert mock_session.post.call_args.kwargs["timeout"] == SCAN_TIMEOUT
        sm.post("/bar")
        assert mock_session.post.call_args.kwargs["timeout"] == DEFAULT_TIMEOUT

    @patch("internetbox_client.utils.APIClient.requests.Session")
    def test_login_uses_custom_timeout(self, mock_session_cls: MagicMock) -> None:
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        mock_session.post.return_value.json.return_value = {"data": {"contextID": "ctx-1"}}
        sm = SessionManager(password="p", timeout=2)
        sm._ensure_authenticated()
        assert mock_session.post.call_args.kwargs["timeout"] == 2


class TestSessionManagerFileTransfer:
    """download() and upload() send the requests the web UI sends, checked on the request requests actually builds."""

    @pytest.fixture()
    def sm(self) -> SessionManager:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        sm._context = _Context("ctx-1", {"6d7167c4/sessid": "s1"})  # logged in
        response = requests.Response()
        response.status_code, response._content, response.encoding = 200, b"QUJD\n", "ascii"
        sm.session.send = MagicMock(return_value=response)
        return sm

    def test_download_passes_the_context_in_the_url(self, sm: SessionManager) -> None:
        assert sm.download("/backup") == "QUJD\n"
        request = sm.session.send.call_args.args[0]
        assert (request.method, request.url) == ("GET", "https://192.0.2.1/backup?context=ctx-1")
        assert (request.headers["Authorization"], request.headers["Cookie"]) == ("X-Sah ctx-1", "6d7167c4/sessid=s1")
        assert sm.session.send.call_args.kwargs["timeout"] == TRANSFER_TIMEOUT

    def test_upload_is_a_form_with_the_context_first(self, sm: SessionManager) -> None:
        sm.upload("/restore", "restore", "internetbox.cfg", b"QUJD\n")
        request = sm.session.send.call_args.args[0]
        assert (request.method, request.url) == ("POST", "https://192.0.2.1/restore")
        assert request.headers["Content-Type"].startswith("multipart/form-data; boundary=")
        assert (request.headers["Authorization"], request.headers["Cookie"]) == ("X-Sah ctx-1", "6d7167c4/sessid=s1")
        context = request.body.index(b'Content-Disposition: form-data; name="context"\r\n\r\nctx-1\r\n')
        file = request.body.index(
            b'Content-Disposition: form-data; name="restore"; filename="internetbox.cfg"\r\n'
            b"Content-Type: application/octet-stream\r\n\r\nQUJD\n\r\n"
        )
        assert context < file
        assert sm.session.send.call_args.kwargs["timeout"] == TRANSFER_TIMEOUT

    def test_logs_in_first(self, sm: SessionManager) -> None:
        sm._context = None
        with patch.object(sm, "_ensure_authenticated", return_value=_Context("ctx-1", {})) as login:
            sm.download("/backup")
            sm.upload("/restore", "restore", "internetbox.cfg", b"QUJD\n")
        assert login.call_count == 2

    @pytest.mark.parametrize("transfer", [lambda sm: sm.download("/backup"), lambda sm: sm.upload("/restore", "restore", "a.cfg", b"")])
    def test_http_errors_raise(self, sm: SessionManager, transfer) -> None:
        sm.session.send.return_value.status_code = 500
        with pytest.raises(requests.HTTPError):
            transfer(sm)


def _response(status: int, body: bytes = b"{}") -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.encoding = status, body, "utf-8"
    return response


_LOGOUT = _response(200, b'{"status": 0}')
_REFUSED = _response(401, b'{"status": null, "errors": [{"error": 13, "description": "Permission denied", "info": "DNS"}]}')


def _login_response(context_id: str) -> requests.Response:
    return _response(200, f'{{"data": {{"contextID": "{context_id}"}}}}'.encode())


class TestSessionManagerLoginAgain:
    """The router answers HTTP 401 once a session has ended, e.g. after SessionTimeout without requests."""

    @pytest.fixture()
    def sm(self) -> SessionManager:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        sm._context = _Context("ctx-1", {})  # logged in
        sm.session.send = MagicMock()
        return sm

    @staticmethod
    def _sent(sm: SessionManager) -> list[tuple[str, str]]:
        """The requests sent: their URL, and their Authorization header or, for logins and logouts, the method."""
        sent = []
        for call in sm.session.send.call_args_list:
            request = call.args[0]
            label = json.loads(request.body)["method"] if request.url.endswith("/ws") else request.headers.get("Authorization")
            sent.append((request.url, label))
        return sent

    def test_logs_in_again_and_resends(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _login_response("ctx-2"), _response(200, b'{"status": "ok"}')]
        assert sm.post("/sysbus/DNS:get", {"parameters": {}}) == '{"status": "ok"}'
        assert self._sent(sm) == [
            ("https://192.0.2.1/sysbus/DNS:get", "X-Sah ctx-1"),
            ("https://192.0.2.1/ws", "releaseContext"),
            ("https://192.0.2.1/ws", "createContext"),
            ("https://192.0.2.1/sysbus/DNS:get", "X-Sah ctx-2"),
        ]
        assert sm.context_id == "ctx-2"

    def test_get_logs_in_again(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _login_response("ctx-2"), _response(200, b"ok")]
        assert sm.get("/sysbus/NeMo/Intf/wl0/WPS") == "ok"
        assert self._sent(sm)[-1] == ("https://192.0.2.1/sysbus/NeMo/Intf/wl0/WPS", "X-Sah ctx-2")

    def test_an_endpoint_that_refuses_every_session_raises(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _login_response("ctx-2"), _REFUSED]
        with pytest.raises(requests.HTTPError, match="401"):
            sm.post("/sysbus/WebuiupgradeService:getReleaseNotes")
        assert sm.session.send.call_count == 4  # logged in again once, not more

    def test_logs_in_even_if_the_logout_fails(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, requests.ConnectionError("reset"), _login_response("ctx-2"), _response(200)]
        sm.post("/sysbus/DNS:get")
        assert sm.context_id == "ctx-2"

    def test_a_failed_login_raises(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _response(401)]
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        assert sm.session.send.call_count == 3

    def test_requests_without_login_are_not_resent(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED]
        with pytest.raises(requests.HTTPError):
            sm.post("/sysbus/NMC/Wifi:get", auth_required=False)
        assert sm.session.send.call_count == 1

    def test_uses_the_session_another_thread_logged_in_with(self, sm: SessionManager) -> None:
        def send(request: requests.PreparedRequest, **kwargs) -> requests.Response:
            if sm.session.send.call_count == 1:  # another thread logs in while this request is refused
                sm._context = _Context("ctx-2", {})
                return _REFUSED
            return _response(200)

        sm.session.send.side_effect = send
        sm.post("/sysbus/DNS:get")
        assert self._sent(sm) == [("https://192.0.2.1/sysbus/DNS:get", "X-Sah ctx-1"), ("https://192.0.2.1/sysbus/DNS:get", "X-Sah ctx-2")]

    def test_download_resends_with_the_new_context(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _login_response("ctx-2"), _response(200, b"QUJD\n")]
        assert sm.download("/backup") == "QUJD\n"
        assert self._sent(sm)[-1][0] == "https://192.0.2.1/backup?context=ctx-2"

    def test_upload_resends_with_the_new_context(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, _login_response("ctx-2"), _response(200)]
        sm.upload("/restore", "restore", "internetbox.cfg", b"QUJD\n")
        assert b'name="context"\r\n\r\nctx-2\r\n' in sm.session.send.call_args.args[0].body

    def test_threads_log_in_once(self) -> None:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        logging_in, finish_login = threading.Event(), threading.Event()

        def slow_login() -> _Context:
            logging_in.set()
            finish_login.wait(5)
            sm._context = _Context("ctx-1", {})
            return sm._context

        with patch.object(sm, "_login", side_effect=slow_login) as login:
            first = threading.Thread(target=sm._ensure_authenticated)
            first.start()
            logging_in.wait(5)
            second = threading.Thread(target=sm._ensure_authenticated)
            second.start()
            time.sleep(0.1)  # the second thread waits for the first one's login
            finish_login.set()
            first.join(5)
            second.join(5)
        assert login.call_count == 1


class _FakeRouter(requests.adapters.BaseAdapter):
    """Answers like an Internet Box 4: a login sets a session cookie, and a request is only accepted with the context ID
    and cookie of the current session. Refusals delete the cookie, as the router's do."""

    COOKIE = "6d7167c4/sessid"
    DELETE = f"{COOKIE}=; expires=Thu, 01-Jan-1970 00:00:01 GMT; path=/; SameSite=Strict"

    def __init__(self) -> None:
        super().__init__()
        self.logins = 0
        self.session: tuple[str, str] | None = None  # (context ID, cookie)
        self.on_refusal: Callable[[], None] | None = None  # runs once, before a refused request is answered

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        if request.url.endswith("/ws"):
            if json.loads(request.body)["method"] == "createContext":
                self.logins += 1
                self.session = (f"ctx-{self.logins}", f"s{self.logins}")
                body = {"data": {"contextID": self.session[0]}}
                return self._answer(request, 200, body, f"{self.COOKIE}={self.session[1]}; path=/; SameSite=Strict")
            self.session = None
            return self._answer(request, 200, {"status": 0}, self.DELETE)
        if self.session and request.headers.get("Authorization") == f"X-Sah {self.session[0]}":
            if request.headers.get("Cookie") == f"{self.COOKIE}={self.session[1]}":
                return self._answer(request, 200, {"status": "ok"})
        if self.on_refusal:
            refusal, self.on_refusal = self.on_refusal, None
            refusal()
        return self._answer(request, 401, {"status": None, "errors": [{"error": 13, "description": "Permission denied"}]}, self.DELETE)

    def close(self) -> None:
        pass

    @staticmethod
    def _answer(request: requests.PreparedRequest, status: int, body: object, cookie: str | None = None) -> requests.Response:
        response = _response(status, json.dumps(body).encode())
        response.request, response.url = request, request.url
        headers = http.client.HTTPMessage()
        if cookie:
            headers["Set-Cookie"] = cookie
        response.raw = SimpleNamespace(_original_response=SimpleNamespace(msg=headers))  # where requests reads cookies
        requests.cookies.extract_cookies_to_jar(response.cookies, request, response.raw)  # as HTTPAdapter does
        return response


class TestSessionCookie:
    """Each request sends the context ID and cookie of its own session, never only one of them."""

    @pytest.fixture()
    def router(self) -> _FakeRouter:
        return _FakeRouter()

    @pytest.fixture()
    def sm(self, router: _FakeRouter) -> SessionManager:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        sm.session.mount("https://", router)
        return sm

    def test_requests_send_the_session_cookie(self, sm: SessionManager, router: _FakeRouter) -> None:
        assert sm.post("/sysbus/NMC/Guest:get") == '{"status": "ok"}'
        assert sm.get("/sysbus/NMC/Guest") == '{"status": "ok"}'
        assert router.logins == 1
        assert len(sm.session.cookies) == 0  # kept with the context ID instead

    def test_a_late_refusal_keeps_the_new_session(self, sm: SessionManager, router: _FakeRouter) -> None:
        """Two requests at once after the session ended: the second one's refusal arrives after the first one has logged
        in again. It deletes the cookie, which must not end the new session (seen with the MCP server)."""
        sm.post("/sysbus/NMC/Guest:get")
        ended = sm._context
        router.session = None  # the session times out
        router.on_refusal = lambda: sm._login_again(ended)  # the other request, in another thread
        assert sm.post("/sysbus/NMC/WlanTimer:getActivationTimer") == '{"status": "ok"}'
        assert sm.post("/sysbus/NMC/Guest:get") == '{"status": "ok"}'
        assert router.logins == 2

    def test_logs_in_again_after_a_timeout(self, sm: SessionManager, router: _FakeRouter) -> None:
        sm.post("/sysbus/NMC/Guest:get")
        router.session = None
        assert sm.post("/sysbus/NMC/Guest:get") == '{"status": "ok"}'
        assert (router.logins, sm.context_id) == (2, "ctx-2")

    def test_logout_sends_the_session(self, sm: SessionManager, router: _FakeRouter) -> None:
        sm.post("/sysbus/NMC/Guest:get")
        sm.close()
        assert (router.session, sm.context_id) == (None, None)


class TestLoginRefused:
    """A wrong password is sent once: after 5 in a row, the router blocks logins for a while."""

    WRONG_PASSWORD = _response(401, b'{"status": 1, "data": {}}')  # as seen on an Internet Box 4

    @staticmethod
    def _blocked(status: int, wait: object = 15) -> requests.Response:
        body = {"status": None, "errors": [{"error": 13, "description": "Permission denied", "info": "", "waittime": wait}]}
        return _response(status, json.dumps(body).encode())

    @pytest.fixture()
    def sm(self) -> SessionManager:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        sm.session.send = MagicMock()
        return sm

    def test_a_wrong_password_is_sent_once(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [self.WRONG_PASSWORD]
        with pytest.raises(LoginRefusedError) as first:
            sm.post("/sysbus/DNS:get")
        with pytest.raises(LoginRefusedError) as second:
            sm.get("/sysbus/NMC/Wifi")
        assert sm.session.send.call_count == 1
        assert first.value.response.status_code == second.value.response.status_code == 401
        assert isinstance(second.value, requests.HTTPError)
        assert "the password or the user name is wrong" in str(second.value)

    def test_a_password_refused_when_logging_in_again_is_not_sent_again(self, sm: SessionManager) -> None:
        sm._context = _Context("ctx-1", {})
        sm.session.send.side_effect = [_REFUSED, _LOGOUT, self.WRONG_PASSWORD]
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        assert sm.session.send.call_count == 3

    def test_a_new_session_manager_tries_again(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [self.WRONG_PASSWORD]
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        other = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        other.session.send = MagicMock(side_effect=[_login_response("ctx-2"), _response(200, b"ok")])
        assert other.post("/sysbus/DNS:get") == "ok"

    @pytest.mark.parametrize("status", [200, 401, 403, 429, 500])
    def test_blocked_logins_say_how_long(self, sm: SessionManager, status: int) -> None:
        sm.session.send.side_effect = [self._blocked(status)]
        with pytest.raises(LoginBlockedError) as raised:
            sm.post("/sysbus/DNS:get")
        assert raised.value.wait == 15
        assert raised.value.response.status_code == status
        assert str(raised.value) == "Too many wrong passwords: the router blocks logins for 15 s. Try again after that."

    @pytest.mark.parametrize(("wait", "seconds"), [(15, 15), (14.2, 15), ("30", 30), (0, 0)])
    def test_the_wait(self, sm: SessionManager, wait: object, seconds: int) -> None:
        sm.session.send.side_effect = [self._blocked(401, wait)]
        with pytest.raises(LoginBlockedError) as raised:
            sm.post("/sysbus/DNS:get")
        assert raised.value.wait == seconds

    @pytest.mark.parametrize("wait", ["²", "１５", float("nan"), float("inf"), float("-inf")])
    def test_a_wait_that_isnt_a_number_is_a_refusal(self, sm: SessionManager, wait: object) -> None:
        """str.isdigit() accepts "²" and full-width digits, and json() accepts NaN and Infinity. Never seen from a router."""
        sm.session.send.side_effect = [self._blocked(401, wait)]
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        with pytest.raises(LoginRefusedError):
            sm.post("/sysbus/DNS:get")
        assert sm.session.send.call_count == 1

    def test_after_a_block_the_password_is_sent_again(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [self._blocked(401), _login_response("ctx-1"), _response(200, b"ok")]
        with pytest.raises(LoginBlockedError):
            sm.post("/sysbus/DNS:get")
        assert sm.post("/sysbus/DNS:get") == "ok"

    def test_other_errors_are_not_remembered(self, sm: SessionManager) -> None:
        sm.session.send.side_effect = [_response(500), _login_response("ctx-1"), _response(200, b"ok")]
        with pytest.raises(requests.HTTPError) as raised:
            sm.post("/sysbus/DNS:get")
        assert not isinstance(raised.value, LoginRefusedError | LoginBlockedError)
        assert sm.post("/sysbus/DNS:get") == "ok"


class TestRouterErrors:
    """The router explains most refusals in an "errors" list, e.g. which parameters it didn't accept."""

    @pytest.fixture()
    def sm(self) -> SessionManager:
        sm = SessionManager(hostname="192.0.2.1", ssl_verify=False)
        sm._context = _Context("ctx-1", {})
        sm.session.send = MagicMock()
        return sm

    def test_reasons_are_in_the_message(self, sm: SessionManager) -> None:
        body = (
            b'{"status": null, "errors": [{"error": 1114117, "description": "Invalid port-range", "info": "InternalPort, ExternalPort"}]}'
        )
        sm.session.send.return_value = _response(500, body)
        with pytest.raises(requests.HTTPError) as raised:
            sm.post("/sysbus/Firewall:setPortForwarding")
        assert str(raised.value).startswith("500 Server Error")
        assert str(raised.value).endswith("\nRouter says: Invalid port-range (InternalPort, ExternalPort)")
        assert raised.value.response.status_code == 500

    def test_several_reasons(self, sm: SessionManager) -> None:
        body = b'{"errors": [{"description": "Invalid value", "info": "SSID"}, {"description": "Missing", "info": "mibs"}]}'
        sm.session.send.return_value = _response(500, body)
        with pytest.raises(requests.HTTPError, match=r"Router says: Invalid value \(SSID\); Missing \(mibs\)$"):
            sm.post("/sysbus/NeMo/Intf/wl0:setWLANConfig")

    @pytest.mark.parametrize("body", [b"<html>Internal error</html>", b'{"status": null}', b'{"errors": []}', b"[]"])
    def test_without_reasons(self, sm: SessionManager, body: bytes) -> None:
        sm.session.send.return_value = _response(500, body)
        with pytest.raises(requests.HTTPError) as raised:
            sm.post("/sysbus/Firewall:setPortForwarding")
        assert "Router says" not in str(raised.value)


# ── APIClient ─────────────────────────────────────────────────────────


class TestAPIClient:
    def test_delegates_to_session_manager(self, mock_session_manager: MagicMock) -> None:
        with patch.object(APIClient, "__init__", lambda self, **_: None):
            client = object.__new__(APIClient)
        client._sm = mock_session_manager
        client._owns_session = False

        client.get("/ep")
        mock_session_manager.get.assert_called_once_with("/ep", True)

        client.post("/ws", data={"a": 1})
        mock_session_manager.post.assert_called_once_with("/ws", {"a": 1}, True)
        client.post("/scan", data={"a": 1}, timeout=SCAN_TIMEOUT)
        mock_session_manager.post.assert_called_with("/scan", {"a": 1}, True, timeout=SCAN_TIMEOUT)

        client.download("/backup")
        mock_session_manager.download.assert_called_once_with("/backup")

        client.upload("/restore", "restore", "internetbox.cfg", b"QUJD")
        mock_session_manager.upload.assert_called_once_with("/restore", "restore", "internetbox.cfg", b"QUJD")

    def test_base_url_property(self, mock_session_manager: MagicMock) -> None:
        with patch.object(APIClient, "__init__", lambda self, **_: None):
            client = object.__new__(APIClient)
        client._sm = mock_session_manager
        assert client.base_url == "https://internetbox.swisscom.ch"

    def test_close_session_owned(self, mock_session_manager: MagicMock) -> None:
        with patch.object(APIClient, "__init__", lambda self, **_: None):
            client = object.__new__(APIClient)
        client._sm = mock_session_manager
        client._owns_session = True
        client.close_session()
        mock_session_manager.close.assert_called_once()

    def test_close_session_not_owned(self, mock_session_manager: MagicMock) -> None:
        with patch.object(APIClient, "__init__", lambda self, **_: None):
            client = object.__new__(APIClient)
        client._sm = mock_session_manager
        client._owns_session = False
        client.close_session()
        mock_session_manager.close.assert_not_called()
