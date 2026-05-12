"""Unit tests for services/gus_client.py.

Run with:  pytest addons/xpt_pl_partners/tests/test_gus_client.py -v
No Odoo instance required — all HTTP calls are mocked.
"""

import importlib.util
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Import gus_client.py directly to avoid triggering any Odoo imports.
_module_path = Path(__file__).parent.parent / "services" / "gus_client.py"
_spec = importlib.util.spec_from_file_location("gus_client", _module_path)
_gus_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gus_module)

GUSClient = _gus_module.GUSClient
GUSError = _gus_module.GUSError
SANDBOX_KEY = _gus_module.SANDBOX_KEY


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

def _make_response(text: str, status_code: int = 200) -> MagicMock:
    """Build a minimal requests.Response-like mock."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.content = text.encode("utf-8")
    return resp


def _zaloguj_response(token: str = "TESTSID123") -> str:
    return textwrap.dedent(f"""\
        <s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
          <s:Body>
            <ZalogujResponse xmlns="http://CIS/BIR/PUBL/2014/07">
              <ZalogujResult>{token}</ZalogujResult>
            </ZalogujResponse>
          </s:Body>
        </s:Envelope>""")


def _szukaj_response(inner_xml: str) -> str:
    import xml.sax.saxutils as saxutils
    escaped = saxutils.escape(inner_xml)
    return textwrap.dedent(f"""\
        <s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
          <s:Body>
            <DaneSzukajPodmiotyResponse xmlns="http://CIS/BIR/PUBL/2014/07">
              <DaneSzukajPodmiotyResult>{escaped}</DaneSzukajPodmiotyResult>
            </DaneSzukajPodmiotyResponse>
          </s:Body>
        </s:Envelope>""")


def _wyloguj_response() -> str:
    return textwrap.dedent("""\
        <s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
          <s:Body>
            <WylogujResponse xmlns="http://CIS/BIR/PUBL/2014/07">
              <WylogujResult>true</WylogujResult>
            </WylogujResponse>
          </s:Body>
        </s:Envelope>""")


_INNER_XML_COMPANY = textwrap.dedent("""\
    <root>
      <dane>
        <Regon>123456785</Regon>
        <Nip>5261040828</Nip>
        <Nazwa>ACME SP. Z O.O.</Nazwa>
        <Miejscowosc>Warszawa</Miejscowosc>
        <KodPocztowy>00-001</KodPocztowy>
        <Ulica>ul. Testowa</Ulica>
        <NrNieruchomosci>10</NrNieruchomosci>
        <NrLokalu>5</NrLokalu>
        <Krs>0000123456</Krs>
        <Typ>P</Typ>
      </dane>
    </root>""")

_INNER_XML_NO_FLAT = textwrap.dedent("""\
    <root>
      <dane>
        <Regon>123456785</Regon>
        <Nip>5261040828</Nip>
        <Nazwa>SOLO TRADER</Nazwa>
        <Miejscowosc>Kraków</Miejscowosc>
        <KodPocztowy>30-001</KodPocztowy>
        <Ulica>ul. Floriańska</Ulica>
        <NrNieruchomosci>3</NrNieruchomosci>
        <NrLokalu></NrLokalu>
        <Krs></Krs>
        <Typ>F</Typ>
      </dane>
    </root>""")

_INNER_XML_EMPTY = "<root/>"


# ---------------------------------------------------------------------------
# GUSClient.lookup_nip — happy path
# ---------------------------------------------------------------------------

class TestLookupNipHappyPath:
    def _make_client(self):
        return GUSClient(api_key="testkey123", sandbox=False)

    def test_returns_mapped_fields(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response(_szukaj_response(_INNER_XML_COMPANY)),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            client = self._make_client()
            result = client.lookup_nip("5261040828")

        assert result["name"] == "ACME SP. Z O.O."
        assert result["city"] == "Warszawa"
        assert result["zip"] == "00-001"
        assert result["regon"] == "123456785"
        assert result["krs"] == "0000123456"
        assert result["vat"] == "PL5261040828"

    def test_street_with_flat_number(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response(_szukaj_response(_INNER_XML_COMPANY)),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            result = self._make_client().lookup_nip("5261040828")

        assert result["street"] == "ul. Testowa 10/5"

    def test_street_without_flat_number(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response(_szukaj_response(_INNER_XML_NO_FLAT)),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            result = self._make_client().lookup_nip("5261040828")

        assert result["street"] == "ul. Floriańska 3"

    def test_krs_empty_when_not_present(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response(_szukaj_response(_INNER_XML_NO_FLAT)),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            result = self._make_client().lookup_nip("5261040828")

        assert result["krs"] == ""

    def test_wyloguj_called_even_on_szukaj_error(self):
        """Session must be closed even when DaneSzukajPodmioty fails."""
        szukaj_resp = _make_response("bad xml ###", 200)

        responses = [
            _make_response(_zaloguj_response()),
            szukaj_resp,
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses) as mock_post:
            client = self._make_client()
            with pytest.raises(GUSError):
                client.lookup_nip("5261040828")

        # Three calls: Zaloguj, DaneSzukajPodmioty, Wyloguj
        assert mock_post.call_count == 3


# ---------------------------------------------------------------------------
# GUSClient.lookup_nip — error cases
# ---------------------------------------------------------------------------

class TestLookupNipErrors:
    def _make_client(self):
        return GUSClient(api_key="testkey123", sandbox=False)

    def test_raises_when_no_entity_found(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response(_szukaj_response(_INNER_XML_EMPTY)),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            with pytest.raises(GUSError, match="No company found"):
                self._make_client().lookup_nip("5261040828")

    def test_raises_on_http_error(self):
        responses = [
            _make_response(_zaloguj_response()),
            _make_response("<error/>", status_code=500),
            _make_response(_wyloguj_response()),
        ]
        with patch("requests.post", side_effect=responses):
            with pytest.raises(GUSError, match="HTTP 500"):
                self._make_client().lookup_nip("5261040828")

    def test_raises_on_empty_zaloguj_token(self):
        empty_token_response = textwrap.dedent("""\
            <s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
              <s:Body>
                <ZalogujResponse xmlns="http://CIS/BIR/PUBL/2014/07">
                  <ZalogujResult></ZalogujResult>
                </ZalogujResponse>
              </s:Body>
            </s:Envelope>""")
        with patch("requests.post", return_value=_make_response(empty_token_response)):
            with pytest.raises(GUSError, match="GUS login failed"):
                self._make_client().lookup_nip("5261040828")

    def test_raises_on_soap_fault(self):
        fault = textwrap.dedent("""\
            <s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
              <s:Body>
                <s:Fault>
                  <s:Code><s:Value>s:Sender</s:Value></s:Code>
                  <s:Reason>
                    <s:Text xml:lang="">Invalid API key</s:Text>
                  </s:Reason>
                </s:Fault>
              </s:Body>
            </s:Envelope>""")
        with patch("requests.post", return_value=_make_response(fault)):
            with pytest.raises(GUSError, match="Invalid API key"):
                self._make_client().lookup_nip("5261040828")

    def test_raises_on_timeout(self):
        import requests as req_module
        with patch("requests.post", side_effect=req_module.exceptions.Timeout()):
            with pytest.raises(GUSError, match="timed out"):
                self._make_client().lookup_nip("5261040828")

    def test_raises_on_connection_error(self):
        import requests as req_module
        with patch("requests.post", side_effect=req_module.exceptions.ConnectionError("refused")):
            with pytest.raises(GUSError, match="unreachable"):
                self._make_client().lookup_nip("5261040828")


# ---------------------------------------------------------------------------
# Sandbox mode
# ---------------------------------------------------------------------------

class TestSandboxMode:
    def test_sandbox_uses_fixed_key(self):
        """When sandbox=True the hardcoded sandbox key must be used in the request body."""
        with patch("requests.post", return_value=_make_response(_zaloguj_response())) as mock_post:
            client = GUSClient(api_key="my_real_key", sandbox=True)
            try:
                client._zaloguj()
            except GUSError:
                pass
            call_body = mock_post.call_args[1]["data"].decode()
        assert SANDBOX_KEY in call_body
        assert "my_real_key" not in call_body

    def test_live_uses_provided_key(self):
        """When sandbox=False the provided api_key must be used."""
        with patch("requests.post", return_value=_make_response(_zaloguj_response())) as mock_post:
            client = GUSClient(api_key="live_api_key_xyz", sandbox=False)
            try:
                client._zaloguj()
            except GUSError:
                pass
            call_body = mock_post.call_args[1]["data"].decode()
        assert "live_api_key_xyz" in call_body


# ---------------------------------------------------------------------------
# _parse_result
# ---------------------------------------------------------------------------

class TestParseResult:
    def _client(self):
        return GUSClient(api_key="x", sandbox=False)

    def test_parses_all_fields(self):
        data = self._client()._parse_result(_INNER_XML_COMPANY)
        assert data["Nazwa"] == "ACME SP. Z O.O."
        assert data["Regon"] == "123456785"
        assert data["Krs"] == "0000123456"

    def test_returns_empty_dict_for_empty_root(self):
        assert self._client()._parse_result("<root/>") == {}

    def test_returns_empty_dict_for_blank_string(self):
        assert self._client()._parse_result("") == {}

    def test_raises_gus_error_on_invalid_xml(self):
        with pytest.raises(GUSError, match="parse error"):
            self._client()._parse_result("<<not xml>>")


# ---------------------------------------------------------------------------
# NIP validation helpers (tested via _clean_nip on a stub partner)
# ---------------------------------------------------------------------------

class TestNipValidation:
    """Tests for the NIP cleaning and checksum logic in res.partner.

    We import and test the private logic directly without Odoo by replicating
    the _clean_nip logic here, keeping the tests self-contained.
    """

    import re as _re

    _WEIGHTS = [6, 5, 7, 2, 3, 4, 5, 6, 7]

    @classmethod
    def _clean_nip(cls, raw: str):
        """Mirror of ResPartner._clean_nip for isolated testing."""
        import re
        nip = re.sub(r"[^0-9]", "", raw.upper().lstrip("PL"))
        if len(nip) != 10:
            raise ValueError("NIP must be exactly 10 digits.")
        total = sum(int(nip[i]) * cls._WEIGHTS[i] for i in range(9))
        if total % 11 != int(nip[9]):
            raise ValueError("NIP checksum is invalid.")
        return nip

    # Valid NIPs (real Polish NIPs with correct checksums)
    @pytest.mark.parametrize("raw,expected", [
        ("5261040828", "5261040828"),           # plain digits
        ("PL5261040828", "5261040828"),          # with PL prefix
        ("526-104-08-28", "5261040828"),         # with dashes
        ("pl5261040828", "5261040828"),          # lowercase pl
        ("  526 104 08 28  ", "5261040828"),     # with spaces (stripped)
        ("PL 526-104-08-28", "5261040828"),      # mixed
    ])
    def test_valid_nip(self, raw, expected):
        assert self._clean_nip(raw) == expected

    def test_raises_on_too_short(self):
        with pytest.raises(ValueError, match="10 digits"):
            self._clean_nip("123456789")  # 9 digits

    def test_raises_on_too_long(self):
        with pytest.raises(ValueError, match="10 digits"):
            self._clean_nip("12345678901")  # 11 digits

    def test_raises_on_empty(self):
        with pytest.raises(ValueError, match="10 digits"):
            self._clean_nip("")

    def test_raises_on_pl_prefix_only(self):
        with pytest.raises(ValueError, match="10 digits"):
            self._clean_nip("PL")

    def test_raises_on_bad_checksum(self):
        # Valid length but wrong last digit
        with pytest.raises(ValueError, match="checksum"):
            self._clean_nip("5261040829")  # last digit changed

    def test_raises_on_bad_checksum_remainder_10(self):
        # 1234567890: weighted sum = 230, 230 % 11 = 10 ≠ check digit 0 → invalid.
        with pytest.raises(ValueError, match="checksum"):
            self._clean_nip("1234567890")

    def test_strips_prefix_before_digit_check(self):
        # "PL" stripped → only digits remain
        with pytest.raises(ValueError, match="10 digits"):
            self._clean_nip("PL123")


# ---------------------------------------------------------------------------
# _map_fields
# ---------------------------------------------------------------------------

class TestMapFields:
    def _client(self):
        return GUSClient(api_key="x", sandbox=False)

    def test_street_building_and_flat(self):
        data = {"Ulica": "ul. Kwiatowa", "NrNieruchomosci": "7", "NrLokalu": "3",
                "Nazwa": "X", "Miejscowosc": "X", "KodPocztowy": "X",
                "Regon": "X", "Krs": ""}
        result = self._client()._map_fields(data, "5261040828")
        assert result["street"] == "ul. Kwiatowa 7/3"

    def test_street_building_only(self):
        data = {"Ulica": "ul. Kwiatowa", "NrNieruchomosci": "7", "NrLokalu": "",
                "Nazwa": "X", "Miejscowosc": "X", "KodPocztowy": "X",
                "Regon": "X", "Krs": ""}
        result = self._client()._map_fields(data, "5261040828")
        assert result["street"] == "ul. Kwiatowa 7"

    def test_street_no_ulica(self):
        data = {"Ulica": "", "NrNieruchomosci": "7", "NrLokalu": "",
                "Nazwa": "X", "Miejscowosc": "X", "KodPocztowy": "X",
                "Regon": "X", "Krs": ""}
        result = self._client()._map_fields(data, "5261040828")
        assert result["street"] == "7"

    def test_vat_always_has_pl_prefix(self):
        data = {"Ulica": "", "NrNieruchomosci": "", "NrLokalu": "",
                "Nazwa": "X", "Miejscowosc": "X", "KodPocztowy": "X",
                "Regon": "X", "Krs": ""}
        result = self._client()._map_fields(data, "5261040828")
        assert result["vat"] == "PL5261040828"
