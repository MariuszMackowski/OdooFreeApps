"""Tests for services/ceidg_client.py — no Odoo required."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_module_path = Path(__file__).parent.parent / "services" / "ceidg_client.py"
_spec = importlib.util.spec_from_file_location("ceidg_client", _module_path)
_ceidg_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ceidg_module)

CEIDGClient = _ceidg_module.CEIDGClient
CEIDGError = _ceidg_module.CEIDGError


def _make_response(json_data=None, status_code=200, raise_json=False):
    """Build a minimal requests.Response-like mock."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = ""
    if raise_json:
        resp.json.side_effect = ValueError("bad json")
    else:
        resp.json.return_value = json_data or {}
    return resp


_ACTIVE_RESPONSE = {
    "firma": [
        {
            "nazwa": "JAN KOWALSKI USŁUGI BUDOWLANE",
            "wlasciciel": {
                "imie": "Jan",
                "nazwisko": "Kowalski",
                "nip": "5261040828",
                "regon": "123456789",
            },
            "status": "AKTYWNY",
            "adresDzialalnosci": {
                "ulica": "Główna",
                "budynek": "1",
                "lokal": "2",
                "miasto": "Warszawa",
                "kod": "00-001",
            },
        }
    ]
}

_SUSPENDED_RESPONSE = {
    "firma": [
        {
            "nazwa": "",
            "wlasciciel": {
                "imie": "Anna",
                "nazwisko": "Nowak",
                "nip": "5261040828",
                "regon": "987654321",
            },
            "status": "ZAWIESZONY",
            "adresDzialalnosci": {
                "ulica": "Lipowa",
                "budynek": "5",
                "lokal": "",
                "miasto": "Kraków",
                "kod": "30-001",
            },
        }
    ]
}

_CLOSED_RESPONSE = {
    "firma": [
        {
            "nazwa": "PIOTR WIŚNIEWSKI HANDEL",
            "wlasciciel": {
                "imie": "Piotr",
                "nazwisko": "Wiśniewski",
                "nip": "5261040828",
                "regon": "111222333",
            },
            "status": "WYKRESLONY",
            "adresDzialalnosci": {
                "ulica": "Krótka",
                "budynek": "3",
                "lokal": "",
                "miasto": "Gdańsk",
                "kod": "80-001",
            },
        }
    ]
}


class TestLookupNipActive:
    def test_status_is_active(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["status"] == "active"

    def test_name_uses_nazwa_field(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["name"] == "JAN KOWALSKI USŁUGI BUDOWLANE"

    def test_street_includes_unit(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["street"] == "Główna 1 /2"

    def test_city_returned(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["city"] == "Warszawa"

    def test_zip_returned(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["zip"] == "00-001"

    def test_regon_returned(self):
        with patch("requests.get", return_value=_make_response(_ACTIVE_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["regon"] == "123456789"


class TestLookupNipSuspended:
    def test_status_is_suspended(self):
        with patch("requests.get", return_value=_make_response(_SUSPENDED_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["status"] == "suspended"

    def test_name_falls_back_to_first_last_when_nazwa_empty(self):
        with patch("requests.get", return_value=_make_response(_SUSPENDED_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["name"] == "Anna Nowak"

    def test_street_no_unit(self):
        with patch("requests.get", return_value=_make_response(_SUSPENDED_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["street"] == "Lipowa 5"


class TestLookupNipClosed:
    def test_status_is_closed(self):
        with patch("requests.get", return_value=_make_response(_CLOSED_RESPONSE)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["status"] == "closed"


class TestLookupNipUnknownStatus:
    def test_unknown_status_returns_unknown(self):
        response_with_unknown = {
            "firma": [
                {
                    "nazwa": "JAN KOWALSKI",
                    "wlasciciel": {"imie": "Jan", "nazwisko": "Kowalski", "nip": "5261040828", "regon": "123456789"},
                    "status": "OCZEKUJE_NA_ROZPOCZECIE_DZIALANOSCI",
                    "adresDzialalnosci": {"ulica": "Główna", "budynek": "1", "miasto": "Warszawa", "kod": "00-001"},
                }
            ]
        }
        with patch("requests.get", return_value=_make_response(response_with_unknown)):
            result = CEIDGClient().lookup_nip("5261040828")
        assert result["status"] == "unknown"


class TestLookupNipNotFound:
    def test_http_204_returns_not_found(self):
        resp = MagicMock()
        resp.status_code = 204
        resp.text = ""
        with patch("requests.get", return_value=resp):
            result = CEIDGClient().lookup_nip("0000000000")
        assert result["status"] == "not_found"

    def test_empty_firma_array_returns_not_found(self):
        with patch("requests.get", return_value=_make_response({"firma": []})):
            result = CEIDGClient().lookup_nip("0000000000")
        assert result["status"] == "not_found"

    def test_missing_firma_key_returns_not_found(self):
        with patch("requests.get", return_value=_make_response({})):
            result = CEIDGClient().lookup_nip("0000000000")
        assert result["status"] == "not_found"


class TestLookupNipErrors:
    def test_http_404_raises_ceidg_error(self):
        with patch("requests.get", return_value=_make_response(status_code=404)):
            with pytest.raises(CEIDGError, match="404"):
                CEIDGClient().lookup_nip("5261040828")

    def test_http_500_raises_ceidg_error(self):
        with patch("requests.get", return_value=_make_response(status_code=500)):
            with pytest.raises(CEIDGError, match="HTTP 500"):
                CEIDGClient().lookup_nip("5261040828")

    def test_timeout_raises_ceidg_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.Timeout()):
            with pytest.raises(CEIDGError, match="timed out"):
                CEIDGClient().lookup_nip("5261040828")

    def test_connection_error_raises_ceidg_error(self):
        import requests as req_module
        with patch("requests.get", side_effect=req_module.exceptions.ConnectionError("refused")):
            with pytest.raises(CEIDGError, match="unreachable"):
                CEIDGClient().lookup_nip("5261040828")

    def test_invalid_json_raises_ceidg_error(self):
        with patch("requests.get", return_value=_make_response(raise_json=True)):
            with pytest.raises(CEIDGError, match="invalid JSON"):
                CEIDGClient().lookup_nip("5261040828")
