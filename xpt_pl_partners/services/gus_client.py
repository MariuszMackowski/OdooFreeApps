"""GUS BIR1 SOAP client."""

import email as _email
import logging
import xml.etree.ElementTree as ET
import xml.sax.saxutils as saxutils

import requests

_logger = logging.getLogger(__name__)

ENDPOINT_PROD = "https://wyszukiwarkaregon.stat.gov.pl/wsBIR/UslugaBIRzewnPubl.svc"
ENDPOINT_SANDBOX = "https://wyszukiwarkaregontest.stat.gov.pl/wsBIR/UslugaBIRzewnPubl.svc"
SANDBOX_KEY = "abcde12345abcde12345"

_NS_SOAP = "http://www.w3.org/2003/05/soap-envelope"
_NS_BIR = "http://CIS/BIR/PUBL/2014/07"
_NS_DC = "http://CIS/BIR/PUBL/2014/07/DataContract"

_ACTION_ZALOGUJ = "http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/Zaloguj"
_ACTION_SZUKAJ = "http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/DaneSzukajPodmioty"
_ACTION_WYLOGUJ = "http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/Wyloguj"

# WS-Addressing Action and To headers are required by the GUS endpoint's AddressFilter.
_TMPL_ZALOGUJ = """\
<soap:Envelope
    xmlns:soap="http://www.w3.org/2003/05/soap-envelope"
    xmlns:a="http://www.w3.org/2005/08/addressing"
    xmlns:ns="http://CIS/BIR/PUBL/2014/07">
  <soap:Header>
    <a:Action soap:mustUnderstand="1">http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/Zaloguj</a:Action>
    <a:To>{endpoint}</a:To>
  </soap:Header>
  <soap:Body>
    <ns:Zaloguj>
      <ns:pKluczUzytkownika>{api_key}</ns:pKluczUzytkownika>
    </ns:Zaloguj>
  </soap:Body>
</soap:Envelope>"""

_TMPL_SZUKAJ = """\
<soap:Envelope
    xmlns:soap="http://www.w3.org/2003/05/soap-envelope"
    xmlns:a="http://www.w3.org/2005/08/addressing"
    xmlns:ns="http://CIS/BIR/PUBL/2014/07"
    xmlns:dc="http://CIS/BIR/PUBL/2014/07/DataContract">
  <soap:Header>
    <a:Action soap:mustUnderstand="1">http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/DaneSzukajPodmioty</a:Action>
    <a:To>{endpoint}</a:To>
    <ns:sid>{token}</ns:sid>
  </soap:Header>
  <soap:Body>
    <ns:DaneSzukajPodmioty>
      <ns:pParametryWyszukiwania>
        <dc:Nip>{nip}</dc:Nip>
      </ns:pParametryWyszukiwania>
    </ns:DaneSzukajPodmioty>
  </soap:Body>
</soap:Envelope>"""

_TMPL_WYLOGUJ = """\
<soap:Envelope
    xmlns:soap="http://www.w3.org/2003/05/soap-envelope"
    xmlns:a="http://www.w3.org/2005/08/addressing"
    xmlns:ns="http://CIS/BIR/PUBL/2014/07">
  <soap:Header>
    <a:Action soap:mustUnderstand="1">http://CIS/BIR/PUBL/2014/07/IUslugaBIRzewnPubl/Wyloguj</a:Action>
    <a:To>{endpoint}</a:To>
    <ns:sid>{token}</ns:sid>
  </soap:Header>
  <soap:Body>
    <ns:Wyloguj>
      <ns:pIdentyfikatorSesji>{token}</ns:pIdentyfikatorSesji>
    </ns:Wyloguj>
  </soap:Body>
</soap:Envelope>"""


class GUSError(Exception):
    """Raised for all GUS BIR1 API-level errors."""


class GUSClient:
    """Lightweight SOAP client for the GUS BIR1 external service."""

    def __init__(self, api_key: str, sandbox: bool = False):
        """Initialise with API credentials.

        When sandbox=True the sandbox key and sandbox endpoint are used.
        """
        self._api_key = SANDBOX_KEY if sandbox else api_key
        self._endpoint = ENDPOINT_SANDBOX if sandbox else ENDPOINT_PROD
        self._timeout = 15

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def lookup_nip(self, nip: str) -> dict:
        """Run the full GUS lookup flow for a 10-digit NIP string.

        Returns a dict with keys:
            name, street, city, zip, regon, krs, vat
        All keys are always present; regon/krs may be empty strings.
        Raises GUSError on any API or parsing failure.
        """
        token = self._zaloguj()
        try:
            inner_xml = self._szukaj(token, nip)
        finally:
            self._wyloguj(token)

        data = self._parse_result(inner_xml)
        if not data:
            raise GUSError(f"No company found in GUS for NIP {nip}.")

        return self._map_fields(data, nip)

    # ------------------------------------------------------------------
    # SOAP operations
    # ------------------------------------------------------------------

    def _zaloguj(self) -> str:
        """Call Zaloguj and return the session token string."""
        body = _TMPL_ZALOGUJ.format(api_key=saxutils.escape(self._api_key), endpoint=self._endpoint)
        response_bytes = self._post(_ACTION_ZALOGUJ, body)
        try:
            root = ET.fromstring(response_bytes)
        except ET.ParseError as exc:
            raise GUSError(f"GUS login response parse error: {exc}") from exc
        result = root.find(f".//{{{_NS_BIR}}}ZalogujResult")
        if result is None or not result.text:
            raise GUSError("GUS login failed. Check API key.")
        return result.text

    def _szukaj(self, token: str, nip: str) -> str:
        """Call DaneSzukajPodmioty and return the inner XML result string."""
        body = _TMPL_SZUKAJ.format(token=saxutils.escape(token), nip=nip, endpoint=self._endpoint)
        response_bytes = self._post(_ACTION_SZUKAJ, body)
        try:
            root = ET.fromstring(response_bytes)
        except ET.ParseError as exc:
            raise GUSError(f"GUS response parse error: {exc}") from exc
        result = root.find(f".//{{{_NS_BIR}}}DaneSzukajPodmiotyResult")
        if result is None:
            raise GUSError("Unexpected GUS response: DaneSzukajPodmiotyResult not found.")
        return result.text or ""

    def _wyloguj(self, token: str) -> None:
        """Call Wyloguj to close the session. Errors are logged but not raised."""
        try:
            body = _TMPL_WYLOGUJ.format(token=saxutils.escape(token), endpoint=self._endpoint)
            self._post(_ACTION_WYLOGUJ, body)
        except Exception as exc:
            _logger.warning("GUS Wyloguj failed (non-critical): %s", exc)

    # ------------------------------------------------------------------
    # HTTP layer
    # ------------------------------------------------------------------

    def _post(self, soap_action: str, body: str) -> bytes:
        """Send a raw SOAP HTTP POST. Returns the raw response bytes.

        Raises GUSError on HTTP errors, timeouts, or SOAP faults.
        """
        headers = {
            "Content-Type": "application/soap+xml; charset=utf-8",
            "SOAPAction": soap_action,
        }
        try:
            resp = requests.post(
                self._endpoint,
                data=body.encode("utf-8"),
                headers=headers,
                timeout=self._timeout,
            )
        except requests.exceptions.Timeout:
            raise GUSError("GUS API is unreachable: request timed out.")
        except requests.exceptions.RequestException as exc:
            raise GUSError(f"GUS API is unreachable: {exc}")

        # The sandbox (and some prod configs) wraps responses in MTOM multipart.
        soap_bytes = self._unwrap_mtom(resp)

        if resp.status_code != 200:
            self._raise_soap_fault(soap_bytes, resp.status_code)

        self._check_soap_fault(soap_bytes)
        return soap_bytes

    def _unwrap_mtom(self, resp) -> bytes:
        """Extract the SOAP XML part from an MTOM multipart response.

        Returns raw response bytes unchanged when the response is plain XML.
        """
        content_type = resp.headers.get("Content-Type", "")
        if "multipart" not in content_type:
            return resp.content
        raw = b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + resp.content
        msg = _email.message_from_bytes(raw)
        for part in msg.walk():
            ct = part.get_content_type()
            if "xml" in ct or "soap" in ct:
                payload = part.get_payload(decode=True)
                if payload:
                    return payload
        return resp.content

    def _check_soap_fault(self, response_bytes: bytes) -> None:
        """Detect and raise a GUSError if the response contains a SOAP Fault."""
        if b"<Fault>" not in response_bytes and b":Fault>" not in response_bytes:
            return
        try:
            root = ET.fromstring(response_bytes)
            fault_text = root.find(f".//{{{_NS_SOAP}}}Text")
            if fault_text is not None and fault_text.text:
                raise GUSError(f"GUS returned an error: {fault_text.text}")
            raise GUSError("GUS returned an unspecified SOAP Fault.")
        except ET.ParseError:
            raise GUSError("GUS returned an error (could not parse response).")

    def _raise_soap_fault(self, response_bytes: bytes, status_code: int) -> None:
        """Raise GUSError for a non-200 HTTP response."""
        try:
            self._check_soap_fault(response_bytes)
        except GUSError:
            raise
        raise GUSError(f"GUS API is unreachable: HTTP {status_code}.")

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    def _parse_result(self, xml_string: str) -> dict:
        """Parse the inner XML string from DaneSzukajPodmiotyResult.

        Returns a dict of raw GUS tag → value, or empty dict if no entity found.
        """
        if not xml_string or xml_string.strip() in ("", "<root/>", "<root />"):
            return {}
        try:
            root = ET.fromstring(xml_string)
        except ET.ParseError as exc:
            raise GUSError(f"GUS response parse error: {exc}")

        all_dane = root.findall("dane")
        if not all_dane:
            return {}
        if len(all_dane) > 1:
            _logger.warning(
                "GUS returned %d entities for this NIP; using the first one.", len(all_dane)
            )
        dane = all_dane[0]
        return {child.tag: (child.text or "").strip() for child in dane}

    def _map_fields(self, data: dict, nip: str) -> dict:
        """Map raw GUS data dict to Odoo partner field values."""
        street_parts = []
        if data.get("Ulica"):
            street_parts.append(data["Ulica"])
        if data.get("NrNieruchomosci"):
            street_parts.append(data["NrNieruchomosci"])
        if data.get("NrLokalu"):
            street_parts[-1] += "/" + data["NrLokalu"]
        street = " ".join(street_parts)

        name = data.get("Nazwa", "").strip()
        if not name:
            raise GUSError("GUS returned a record with no company name (Nazwa is empty).")

        return {
            "name": name,
            "street": street,
            "city": data.get("Miejscowosc", ""),
            "zip": data.get("KodPocztowy", ""),
            "regon": data.get("Regon", ""),
            "krs": data.get("Krs", ""),
            "vat": f"PL{nip}",
        }
