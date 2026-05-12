"""Tests for services/whitelist_client.py — no Odoo required."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_module_path = Path(__file__).parent.parent / "services" / "whitelist_client.py"
_spec = importlib.util.spec_from_file_location("whitelist_client", _module_path)
_wl_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_wl_module)

WhitelistClient = _wl_module.WhitelistClient
WhitelistError = _wl_module.WhitelistError


def _make_response(json_data=None, status_code=200, raise_json=False):
    """Build a minimal requests.Response-like mock."""
    resp = MagicMock()
    resp.status_code = status_code
    if raise_json:
        resp.json.side_effect = ValueError("bad json")
    else:
        resp.json.return_value = json_data or {}
    return resp


_ACTIVE_RESPONSE = {
    "result": {
        "subject": {
            "statusVat": "Czynny",
            "accountNumbers": ["12345678901234567890123456", "09876543210987654321098765"],
        }
    }
}

_INACTIVE_RESPONSE = {
    "result": {
        "subject": {
            "statusVat": "Zwolniony",
            "accountNumbers": [],
        }
    }
}


class TestCheckNipActive:
    def test_status_is_active(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["status"] == "active"

    def test_accounts_returned(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["accounts"] == ["12345678901234567890123456", "09876543210987654321098765"]

    def test_raw_status_preserved(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["raw_status"] == "Czynny"


class TestCheckNipInactive:
    def test_status_is_inactive(self):
        with patch("requests.get", return_value=_make_response(_INACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["status"] == "inactive"

    def test_raw_status_preserved(self):
        with patch("requests.get", return_value=_make_response(_INACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["raw_status"] == "Zwolniony"

    def test_empty_accounts_list(self):
        with patch("requests.get", return_value=_make_response(_INACTIVE_RESPONSE)):
            result = WhitelistClient().check_nip("5261040828", "2026-05-09")
        assert result["accounts"] == []


class TestCheckNipNotFound:
    def test_http_404_returns_not_found(self):
        with patch("requests.get", return_value=_make_response(status_code=404)):
            result = WhitelistClient().check_nip("0000000000", "2026-05-09")
        assert result == {"status": "not_found", "accounts": [], "raw_status": ""}

    def test_null_subject_returns_not_found(self):
        payload = {"result": {"subject": None}}
        with patch("requests.get", return_value=_make_response(payload)):
            result = WhitelistClient().check_nip("0000000000", "2026-05-09")
        assert result["status"] == "not_found"

    def test_missing_result_key_returns_not_found(self):
        with patch("requests.get", return_value=_make_response({})):
            result = WhitelistClient().check_nip("0000000000", "2026-05-09")
        assert result["status"] == "not_found"


class TestCheckNipErrors:
    def test_http_500_raises_whitelist_error(self):
        with patch("requests.get", return_value=_make_response(status_code=500)):
            with pytest.raises(WhitelistError, match="HTTP 500"):
                WhitelistClient().check_nip("5261040828", "2026-05-09")

    def test_timeout_raises_whitelist_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.Timeout()):
            with pytest.raises(WhitelistError, match="timed out"):
                WhitelistClient().check_nip("5261040828", "2026-05-09")

    def test_connection_error_raises_whitelist_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.ConnectionError("refused")):
            with pytest.raises(WhitelistError, match="unreachable"):
                WhitelistClient().check_nip("5261040828", "2026-05-09")

    def test_invalid_json_raises_whitelist_error(self):
        with patch("requests.get", return_value=_make_response(raise_json=True)):
            with pytest.raises(WhitelistError, match="invalid JSON"):
                WhitelistClient().check_nip("5261040828", "2026-05-09")
