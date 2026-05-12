"""MF Biała Lista VAT REST client."""

import logging

import requests

from . import http_error_msg

_logger = logging.getLogger(__name__)

_BASE_URL = "https://wl-api.mf.gov.pl"
_TIMEOUT = 15


class WhitelistError(Exception):
    """Raised for network or HTTP errors from the MF Biała Lista API."""


class WhitelistClient:
    """REST client for the Polish Ministry of Finance VAT Whitelist API."""

    def check_nip(self, nip: str, date_str: str) -> dict:
        """Check if a NIP is on the VAT whitelist for the given date.

        Args:
            nip:      10-digit NIP string (no spaces, no country prefix).
            date_str: Date in ``YYYY-MM-DD`` format.

        Returns a dict with keys:
            - ``status``:      ``"active"`` | ``"inactive"`` | ``"not_found"``
            - ``accounts``:    list of bank account strings from the API
            - ``raw_status``:  raw ``statusVat`` value from the API (empty string
                               when subject is not found)

        Raises WhitelistError on network/HTTP failure.
        Does NOT raise on logical "not found" — returns status ``"not_found"`` instead.
        """
        url = f"{_BASE_URL}/api/search/nip/{nip}"
        try:
            resp = requests.get(url, params={"date": date_str}, timeout=_TIMEOUT)
        except requests.exceptions.Timeout:
            raise WhitelistError("MF Biała Lista API timed out.")
        except requests.exceptions.RequestException as exc:
            raise WhitelistError(f"MF Biała Lista API unreachable: {exc}")

        if resp.status_code == 404:
            return {"status": "not_found", "accounts": [], "raw_status": ""}
        if resp.status_code != 200:
            raise WhitelistError(http_error_msg("MF Biała Lista", resp.status_code))

        try:
            data = resp.json()
        except Exception as exc:
            raise WhitelistError(f"MF Biała Lista API returned invalid JSON: {exc}")

        subject = (data.get("result") or {}).get("subject")
        if not subject:
            return {"status": "not_found", "accounts": [], "raw_status": ""}

        raw_status = subject.get("statusVat", "")
        accounts = subject.get("accountNumbers") or []

        status = "active" if raw_status == "Czynny" else "inactive"
        return {"status": status, "accounts": list(accounts), "raw_status": raw_status}
