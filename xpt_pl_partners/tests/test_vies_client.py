"""Tests for services/vies_client.py — no Odoo required."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_module_path = Path(__file__).parent.parent / "services" / "vies_client.py"
_spec = importlib.util.spec_from_file_location("vies_client", _module_path)
_vies_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_vies_module)

VIESClient = _vies_module.VIESClient
VIESError = _vies_module.VIESError


def _make_response(json_data=None, status_code=200, raise_json=False):
    """Build a minimal requests.Response-like mock."""
    resp = MagicMock()
    resp.status_code = status_code
    if raise_json:
        resp.json.side_effect = ValueError("bad json")
    else:
        resp.json.return_value = json_data or {}
    return resp


class TestCheckVatHappyPath:
    def test_valid_vat_returns_true(self):
        payload = {"isValid": True, "name": "ACME SP. Z O.O.", "address": "ul. Testowa 1"}
        with patch("requests.get", return_value=_make_response(payload)):
            result = VIESClient().check_vat("PL", "5261040828")
        assert result["is_valid"] is True
        assert result["name"] == "ACME SP. Z O.O."
        assert result["address"] == "ul. Testowa 1"

    def test_invalid_vat_returns_false(self):
        payload = {"isValid": False, "name": None, "address": None}
        with patch("requests.get", return_value=_make_response(payload)):
            result = VIESClient().check_vat("PL", "0000000000")
        assert result["is_valid"] is False
        assert result["name"] == ""
        assert result["address"] == ""

    def test_missing_name_returns_empty_string(self):
        with patch("requests.get", return_value=_make_response({"isValid": True})):
            result = VIESClient().check_vat("DE", "123456789")
        assert result["name"] == ""


class TestCheckVatErrors:
    def test_http_error_raises_vies_error(self):
        with patch("requests.get", return_value=_make_response(status_code=503)):
            with pytest.raises(VIESError, match="HTTP 503"):
                VIESClient().check_vat("PL", "5261040828")

    def test_timeout_raises_vies_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.Timeout()):
            with pytest.raises(VIESError, match="timed out"):
                VIESClient().check_vat("PL", "5261040828")

    def test_connection_error_raises_vies_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.ConnectionError("refused")):
            with pytest.raises(VIESError, match="unreachable"):
                VIESClient().check_vat("PL", "5261040828")

    def test_invalid_json_raises_vies_error(self):
        with patch("requests.get", return_value=_make_response(raise_json=True)):
            with pytest.raises(VIESError, match="invalid JSON"):
                VIESClient().check_vat("PL", "5261040828")
