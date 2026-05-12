"""EU VIES VAT validation REST client."""

import logging

import requests

from . import http_error_msg

_logger = logging.getLogger(__name__)

_BASE_URL = "https://ec.europa.eu/taxation_customs/vies/rest-api"
_TIMEOUT = 15


class VIESError(Exception):
    """Raised for network or HTTP errors from the VIES API."""


class VIESClient:
    """REST client for the EU VIES VAT number validation service."""

    def check_vat(self, country_code: str, vat_number: str) -> dict:
        """Validate an EU VAT number via the VIES REST API.

        Args:
            country_code: Two-letter ISO country code (e.g. ``"PL"``).
            vat_number:   VAT number without the country prefix (e.g. ``"5261040828"``).

        Returns a dict with keys:
            - ``is_valid``:  bool
            - ``name``:      str (company name from VIES, may be empty)
            - ``address``:   str (address from VIES, may be empty)

        Raises VIESError on network/HTTP failure.
        """
        url = f"{_BASE_URL}/ms/{country_code}/vat/{vat_number}"
        try:
            resp = requests.get(url, timeout=_TIMEOUT)
        except requests.exceptions.Timeout:
            raise VIESError("VIES API timed out.")
        except requests.exceptions.RequestException as exc:
            raise VIESError(f"VIES API unreachable: {exc}")

        if resp.status_code != 200:
            raise VIESError(http_error_msg("VIES", resp.status_code))

        try:
            data = resp.json()
        except Exception as exc:
            raise VIESError(f"VIES API returned invalid JSON: {exc}")

        return {
            "is_valid": bool(data.get("isValid")),
            "name": data.get("name") or "",
            "address": data.get("address") or "",
        }
