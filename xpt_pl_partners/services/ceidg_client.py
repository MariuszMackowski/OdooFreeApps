"""CEIDG public registry client (API v3)."""

import logging

import requests

from . import http_error_msg

_logger = logging.getLogger(__name__)

_BASE_URL = "https://dane.biznes.gov.pl/api/ceidg/v3"
_TIMEOUT = 15

_STATUS_MAP = {
    "AKTYWNY": "active",
    "ZAWIESZONY": "suspended",
    "WYKRESLONY": "closed",
}


class CEIDGError(Exception):
    """Raised for network or HTTP errors from the CEIDG API."""


class CEIDGClient:
    """REST client for the Polish CEIDG public business registry (API v3)."""

    def __init__(self, api_key: str = ""):
        """Initialise with a Bearer API token from api.biznes.gov.pl."""
        self._api_key = api_key

    def lookup_nip(self, nip: str) -> dict:
        """Fetch sole proprietor data from CEIDG by NIP.

        Args:
            nip: 10-digit NIP string (no spaces, no country prefix).

        Returns a dict with keys:
            - ``name``:    str (trade name, or first + last if no trade name)
            - ``street``:  str (ulica + budynek [+ /lokal])
            - ``city``:    str
            - ``zip``:     str
            - ``regon``:   str
            - ``nip``:     str
            - ``status``:  ``"active"`` | ``"suspended"`` | ``"closed"`` | ``"not_found"`` | ``"unknown"``

        Raises CEIDGError on network/HTTP failure.
        Returns ``status="not_found"`` when NIP is absent from CEIDG (HTTP 204 or empty result).
        """
        url = f"{_BASE_URL}/firma"
        headers = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            resp = requests.get(url, params={"nip": nip}, headers=headers, timeout=_TIMEOUT)
        except requests.exceptions.Timeout:
            raise CEIDGError("CEIDG API timed out.")
        except requests.exceptions.RequestException as exc:
            raise CEIDGError(f"CEIDG API unreachable: {exc}")

        _logger.debug("CEIDG response: status=%s body=%r", resp.status_code, resp.text[:500])

        if resp.status_code == 204:
            return _not_found()

        if resp.status_code == 404:
            raise CEIDGError(
                "CEIDG API returned HTTP 404. "
                "Check your API token in Settings → Technical → PL Partners."
            )

        if resp.status_code != 200:
            raise CEIDGError(http_error_msg("CEIDG", resp.status_code))

        try:
            data = resp.json()
        except Exception as exc:
            raise CEIDGError(f"CEIDG API returned invalid JSON: {exc}")

        firmy = data.get("firma") or []
        if not firmy:
            return _not_found()

        entry = firmy[0]
        addr = entry.get("adresDzialalnosci") or {}
        owner = entry.get("wlasciciel") or {}

        name = entry.get("nazwa") or (
            f"{owner.get('imie', '')} {owner.get('nazwisko', '')}".strip()
        )

        street_base = f"{addr.get('ulica', '')} {addr.get('budynek', '')}".strip()
        unit = addr.get("lokal", "")
        street = f"{street_base} /{unit}" if unit else street_base

        raw_status = entry.get("status", "")
        status = _STATUS_MAP.get(raw_status)
        if status is None:
            _logger.warning("CEIDG: unrecognised status %r for NIP %s", raw_status, nip)
            status = "unknown"

        return {
            "name": name,
            "street": street,
            "city": addr.get("miasto", ""),
            "zip": addr.get("kod", ""),
            "regon": owner.get("regon", ""),
            "nip": owner.get("nip", nip),
            "status": status,
        }


def _not_found() -> dict:
    """Return a canonical not-found result."""
    return {
        "name": "",
        "street": "",
        "city": "",
        "zip": "",
        "regon": "",
        "nip": "",
        "status": "not_found",
    }
