"""Tests for the top-level InternetBoxClient facade."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


class TestInternetBoxClient:
    @pytest.fixture(autouse=True)
    def _no_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("IB_TIMEOUT", raising=False)

    @patch("internetbox_client.client.SessionManager")
    def test_creates_session_and_resources(self, mock_sm_cls: MagicMock) -> None:
        mock_sm = MagicMock()
        mock_sm_cls.return_value = mock_sm

        from internetbox_client import InternetBoxClient

        client = InternetBoxClient(password="test")

        mock_sm_cls.assert_called_once_with(password="test")
        # Spot-check a few resource attributes
        assert hasattr(client, "devices")
        assert hasattr(client, "wifi")
        assert hasattr(client, "vpn")
        assert hasattr(client, "speedtest")

    @patch("internetbox_client.client.SessionManager")
    def test_context_manager(self, mock_sm_cls: MagicMock) -> None:
        mock_sm = MagicMock()
        mock_sm_cls.return_value = mock_sm

        from internetbox_client import InternetBoxClient

        with InternetBoxClient(password="test") as client:
            assert client is not None
        mock_sm.close.assert_called_once()

    @patch("internetbox_client.client.SessionManager")
    def test_close(self, mock_sm_cls: MagicMock) -> None:
        mock_sm = MagicMock()
        mock_sm_cls.return_value = mock_sm

        from internetbox_client import InternetBoxClient

        client = InternetBoxClient(password="test")
        client.close()
        mock_sm.close.assert_called_once()

    @pytest.mark.parametrize(("timeout", "expected"), [(60, (5, 60)), ((3, 90), (3, 90))])
    @patch("internetbox_client.client.SessionManager")
    def test_timeout(self, mock_sm_cls: MagicMock, timeout: object, expected: tuple) -> None:
        from internetbox_client import InternetBoxClient

        InternetBoxClient(password="test", timeout=timeout)
        mock_sm_cls.assert_called_once_with(password="test", timeout=expected)

    @patch("internetbox_client.client.SessionManager")
    def test_timeout_from_env(self, mock_sm_cls: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("IB_TIMEOUT", "90")
        from internetbox_client import InternetBoxClient

        InternetBoxClient(password="test")
        mock_sm_cls.assert_called_once_with(password="test", timeout=(5, 90))

    @patch("internetbox_client.client.SessionManager")
    def test_application_name(self, mock_sm_cls: MagicMock) -> None:
        """A session of its own, so that it doesn't end the web interface's, nor end with it."""
        from internetbox_client import InternetBoxClient

        InternetBoxClient(password="test", application_name="pyinternetbox-watch")
        mock_sm_cls.assert_called_once_with(password="test", application_name="pyinternetbox-watch")
