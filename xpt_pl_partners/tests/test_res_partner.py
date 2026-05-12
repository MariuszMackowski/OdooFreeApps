"""Integration tests for models/res_partner.py — requires Odoo."""
from unittest.mock import MagicMock, patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.xpt_pl_partners.services.gus_client import GUSError
from odoo.addons.xpt_pl_partners.services.whitelist_client import WhitelistError
from odoo.addons.xpt_pl_partners.services.vies_client import VIESError

_GUS_CLIENT = "odoo.addons.xpt_pl_partners.models.res_partner.GUSClient"
_WHITELIST_CLIENT = "odoo.addons.xpt_pl_partners.models.res_partner.WhitelistClient"
_VIES_CLIENT = "odoo.addons.xpt_pl_partners.models.res_partner.VIESClient"

_VALID_NIP = "5261040828"
_VALID_VAT = "PL5261040828"


class TestCleanNip(TransactionCase):
    """Tests for ResPartner._clean_nip."""

    def setUp(self):
        super().setUp()
        self.partner = self.env["res.partner"].create({"name": "Test Partner"})

    def test_plain_digits_valid(self):
        self.assertEqual(self.partner._clean_nip("5261040828"), "5261040828")

    def test_pl_prefix_with_dashes(self):
        self.assertEqual(self.partner._clean_nip("PL526-104-08-28"), "5261040828")

    def test_lowercase_pl_prefix(self):
        self.assertEqual(self.partner._clean_nip("pl5261040828"), "5261040828")

    def test_too_short_raises_user_error(self):
        with self.assertRaises(UserError):
            self.partner._clean_nip("526104082")  # 9 digits

    def test_too_long_raises_user_error(self):
        with self.assertRaises(UserError):
            self.partner._clean_nip("52610408280")  # 11 digits

    def test_bad_checksum_raises_user_error(self):
        with self.assertRaises(UserError):
            self.partner._clean_nip("5261040829")  # last digit wrong


class TestComputeIsEuCountry(TransactionCase):
    """Tests for ResPartner._compute_is_eu_country."""

    def _partner_with_country(self, xml_id):
        """Create a partner with the given country XML ID (or no country if None)."""
        country_id = self.env.ref(xml_id).id if xml_id else False
        return self.env["res.partner"].create({
            "name": "Test",
            "country_id": country_id,
        })

    def test_poland_is_eu(self):
        partner = self._partner_with_country("base.pl")
        self.assertTrue(partner.xpedyt_is_eu_country)

    def test_germany_is_eu(self):
        partner = self._partner_with_country("base.de")
        self.assertTrue(partner.xpedyt_is_eu_country)

    def test_usa_is_not_eu(self):
        partner = self._partner_with_country("base.us")
        self.assertFalse(partner.xpedyt_is_eu_country)

    def test_no_country_is_not_eu(self):
        partner = self._partner_with_country(None)
        self.assertFalse(partner.xpedyt_is_eu_country)


class TestGetGusClient(TransactionCase):
    """Tests for ResPartner._get_gus_client."""

    def setUp(self):
        super().setUp()
        self.partner = self.env["res.partner"].create({"name": "Test"})
        self.icp = self.env["ir.config_parameter"].sudo()

    def _set_params(self, api_key="", sandbox=False):
        """Set GUS config parameters for the test."""
        self.icp.set_param("xpt_pl_partners.gus_api_key", api_key)
        self.icp.set_param("xpt_pl_partners.gus_sandbox_mode", str(sandbox))

    def test_with_api_key_instantiates_correctly(self):
        self._set_params(api_key="real_key_xyz")
        with patch(_GUS_CLIENT) as MockGUS:
            MockGUS.return_value = MagicMock()
            self.partner._get_gus_client()
        MockGUS.assert_called_once_with(api_key="real_key_xyz", sandbox=False)

    def test_no_key_no_sandbox_raises_user_error(self):
        self._set_params(api_key="", sandbox=False)
        with self.assertRaises(UserError):
            self.partner._get_gus_client()

    def test_sandbox_true_no_key_does_not_raise(self):
        self._set_params(api_key="", sandbox=True)
        with patch(_GUS_CLIENT) as MockGUS:
            MockGUS.return_value = MagicMock()
            self.partner._get_gus_client()
        MockGUS.assert_called_once_with(api_key="", sandbox=True)


class TestActionFetchGusData(TransactionCase):
    """Tests for ResPartner.action_fetch_gus_data."""

    def setUp(self):
        super().setUp()
        poland = self.env.ref("base.pl")
        self.partner = self.env["res.partner"].create({
            "name": "Test Partner",
            "vat": _VALID_VAT,
            "country_id": poland.id,
        })
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("xpt_pl_partners.gus_api_key", "testkey")
        icp.set_param("xpt_pl_partners.gus_sandbox_mode", "False")

    def _gus_result(self, **overrides):
        """Build a default GUS lookup result dict."""
        base = {
            "name": "ACME SP. Z O.O.",
            "street": "ul. Testowa 10",
            "city": "Warszawa",
            "zip": "00-001",
            "regon": "123456785",
            "krs": "0000123456",
            "vat": "PL5261040828",
        }
        base.update(overrides)
        return base

    def test_no_vat_raises_user_error(self):
        self.partner.vat = False
        with self.assertRaises(UserError):
            self.partner.action_fetch_gus_data()

    def test_invalid_nip_raises_user_error(self):
        self.partner.vat = "PL1234567890"
        with self.assertRaises(UserError):
            self.partner.action_fetch_gus_data()

    def test_gus_error_raises_user_error(self):
        mock_client = MagicMock()
        mock_client.lookup_nip.side_effect = GUSError("API down")
        with patch(_GUS_CLIENT, return_value=mock_client):
            with self.assertRaisesRegex(UserError, "API down"):
                self.partner.action_fetch_gus_data()

    def test_happy_path_writes_all_fields(self):
        mock_client = MagicMock()
        mock_client.lookup_nip.return_value = self._gus_result()
        with patch(_GUS_CLIENT, return_value=mock_client):
            self.partner.action_fetch_gus_data()
        self.assertEqual(self.partner.name, "ACME SP. Z O.O.")
        self.assertEqual(self.partner.street, "ul. Testowa 10")
        self.assertEqual(self.partner.city, "Warszawa")
        self.assertEqual(self.partner.zip, "00-001")
        self.assertEqual(self.partner.xpedyt_regon, "123456785")
        self.assertEqual(self.partner.vat, "PL5261040828")
        self.assertEqual(self.partner.xpedyt_krs, "0000123456")
        self.assertTrue(self.partner.xpedyt_gus_check_date)

    def test_happy_path_sets_poland_as_country(self):
        self.partner.country_id = False
        mock_client = MagicMock()
        mock_client.lookup_nip.return_value = self._gus_result()
        with patch(_GUS_CLIENT, return_value=mock_client):
            self.partner.action_fetch_gus_data()
        self.assertEqual(self.partner.country_id, self.env.ref("base.pl"))

    def test_happy_path_returns_display_notification(self):
        mock_client = MagicMock()
        mock_client.lookup_nip.return_value = self._gus_result()
        with patch(_GUS_CLIENT, return_value=mock_client):
            result = self.partner.action_fetch_gus_data()
        self.assertEqual(result["type"], "ir.actions.client")
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(result["params"]["type"], "success")

    def test_empty_krs_not_written(self):
        self.partner.xpedyt_krs = "EXISTING_KRS"
        mock_client = MagicMock()
        mock_client.lookup_nip.return_value = self._gus_result(krs="")
        with patch(_GUS_CLIENT, return_value=mock_client):
            self.partner.action_fetch_gus_data()
        self.assertEqual(self.partner.xpedyt_krs, "EXISTING_KRS")


class TestFindUnlistedBankAccounts(TransactionCase):
    """Tests for ResPartner._find_unlisted_bank_accounts."""

    def setUp(self):
        """Create a test partner."""
        super().setUp()
        self.partner = self.env["res.partner"].create({"name": "Test Partner"})

    def _add_bank(self, acc_number):
        """Add a bank account to the test partner."""
        self.env["res.partner.bank"].create({
            "partner_id": self.partner.id,
            "acc_number": acc_number,
        })

    def test_empty_whitelist_short_circuits(self):
        result = self.partner._find_unlisted_bank_accounts([])
        self.assertEqual(result, [])

    def test_no_bank_ids_returns_empty(self):
        result = self.partner._find_unlisted_bank_accounts(["12345678901234567890123456"])
        self.assertEqual(result, [])

    def test_matching_plain_26_digit_account(self):
        self._add_bank("12345678901234567890123456")
        result = self.partner._find_unlisted_bank_accounts(["12345678901234567890123456"])
        self.assertEqual(result, [])

    def test_matching_account_with_pl_prefix(self):
        self._add_bank("PL12345678901234567890123456")
        result = self.partner._find_unlisted_bank_accounts(["12345678901234567890123456"])
        self.assertEqual(result, [])

    def test_account_with_spaces_stripped_and_matched(self):
        self._add_bank("12 3456 7890 1234 5678 9012 3456")
        result = self.partner._find_unlisted_bank_accounts(["12345678901234567890123456"])
        self.assertEqual(result, [])

    def test_unlisted_account_returned(self):
        self._add_bank("99999999999999999999999999")
        result = self.partner._find_unlisted_bank_accounts(["12345678901234567890123456"])
        self.assertIn("99999999999999999999999999", result)


class TestActionCheckWhitelist(TransactionCase):
    """Tests for ResPartner.action_check_whitelist."""

    def setUp(self):
        """Create a test partner with a valid Polish VAT number."""
        super().setUp()
        self.partner = self.env["res.partner"].create({
            "name": "Test Partner",
            "vat": _VALID_VAT,
        })

    def _wl_result(self, status="active", accounts=None, raw_status="Czynny"):
        """Build a default WhitelistClient result dict."""
        return {"status": status, "accounts": accounts or [], "raw_status": raw_status}

    def test_no_vat_raises_user_error(self):
        self.partner.vat = False
        with self.assertRaises(UserError):
            self.partner.action_check_whitelist()

    def test_whitelist_error_sets_error_status_and_raises(self):
        mock_client = MagicMock()
        mock_client.check_nip.side_effect = WhitelistError("API down")
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            with self.assertRaisesRegex(UserError, "API down"):
                self.partner.action_check_whitelist()
        self.assertEqual(self.partner.xpedyt_whitelist_status, "error")
        self.assertTrue(self.partner.xpedyt_whitelist_check_date)

    def test_active_writes_status_and_returns_success(self):
        mock_client = MagicMock()
        mock_client.check_nip.return_value = self._wl_result("active", ["12345678901234567890123456"])
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            result = self.partner.action_check_whitelist()
        self.assertEqual(self.partner.xpedyt_whitelist_status, "active")
        self.assertTrue(self.partner.xpedyt_whitelist_check_date)
        self.assertEqual(result["params"]["type"], "success")

    def test_not_found_returns_danger_notification(self):
        mock_client = MagicMock()
        mock_client.check_nip.return_value = self._wl_result("not_found", [], "")
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            result = self.partner.action_check_whitelist()
        self.assertEqual(self.partner.xpedyt_whitelist_status, "not_found")
        self.assertEqual(result["params"]["type"], "danger")

    def test_inactive_includes_raw_status_in_message(self):
        mock_client = MagicMock()
        mock_client.check_nip.return_value = self._wl_result("inactive", [], "Zwolniony")
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            result = self.partner.action_check_whitelist()
        self.assertIn("Zwolniony", result["params"]["message"])
        self.assertEqual(result["params"]["type"], "danger")

    def test_accounts_saved_newline_joined(self):
        accounts = ["11111111111111111111111111", "22222222222222222222222222"]
        mock_client = MagicMock()
        mock_client.check_nip.return_value = self._wl_result("active", accounts)
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            self.partner.action_check_whitelist()
        self.assertEqual(
            self.partner.xpedyt_whitelist_accounts,
            "11111111111111111111111111\n22222222222222222222222222",
        )

    def test_unlisted_bank_account_warning_in_message(self):
        self.env["res.partner.bank"].create({
            "partner_id": self.partner.id,
            "acc_number": "99999999999999999999999999",
        })
        mock_client = MagicMock()
        mock_client.check_nip.return_value = self._wl_result("active", ["12345678901234567890123456"])
        with patch(_WHITELIST_CLIENT, return_value=mock_client):
            result = self.partner.action_check_whitelist()
        self.assertIn("99999999999999999999999999", result["params"]["message"])


class TestActionCheckVies(TransactionCase):
    """Tests for ResPartner.action_check_vies."""

    def setUp(self):
        """Create a test partner with a valid Polish VAT and Poland as country."""
        super().setUp()
        poland = self.env.ref("base.pl")
        self.partner = self.env["res.partner"].create({
            "name": "Test Partner",
            "vat": _VALID_VAT,
            "country_id": poland.id,
        })

    def _vies_result(self, is_valid=True, name="ACME"):
        """Build a default VIESClient result dict."""
        return {"is_valid": is_valid, "name": name, "address": ""}

    def test_no_vat_raises_user_error(self):
        self.partner.vat = False
        with self.assertRaises(UserError):
            self.partner.action_check_vies()

    def test_no_country_raises_user_error(self):
        self.partner.country_id = False
        with self.assertRaises(UserError):
            self.partner.action_check_vies()

    def test_vies_error_sets_error_status_and_raises(self):
        mock_client = MagicMock()
        mock_client.check_vat.side_effect = VIESError("VIES down")
        with patch(_VIES_CLIENT, return_value=mock_client):
            with self.assertRaisesRegex(UserError, "VIES down"):
                self.partner.action_check_vies()
        self.assertEqual(self.partner.xpedyt_vies_status, "error")
        self.assertTrue(self.partner.xpedyt_vies_check_date)

    def test_pl_prefix_stripped_before_api_call(self):
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result()
        with patch(_VIES_CLIENT, return_value=mock_client):
            self.partner.action_check_vies()
        mock_client.check_vat.assert_called_once_with("PL", "5261040828")

    def test_vat_without_prefix_passed_as_is(self):
        self.partner.vat = "5261040828"
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result()
        with patch(_VIES_CLIENT, return_value=mock_client):
            self.partner.action_check_vies()
        mock_client.check_vat.assert_called_once_with("PL", "5261040828")

    def test_valid_sets_status_and_returns_success(self):
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result(is_valid=True)
        with patch(_VIES_CLIENT, return_value=mock_client):
            result = self.partner.action_check_vies()
        self.assertEqual(self.partner.xpedyt_vies_status, "valid")
        self.assertTrue(self.partner.xpedyt_vies_check_date)
        self.assertEqual(result["params"]["type"], "success")

    def test_invalid_sets_status_and_returns_danger(self):
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result(is_valid=False, name="")
        with patch(_VIES_CLIENT, return_value=mock_client):
            result = self.partner.action_check_vies()
        self.assertEqual(self.partner.xpedyt_vies_status, "invalid")
        self.assertTrue(self.partner.xpedyt_vies_check_date)
        self.assertEqual(result["params"]["type"], "danger")

    def test_name_in_result_appears_in_message(self):
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result(name="ACME SP. Z O.O.")
        with patch(_VIES_CLIENT, return_value=mock_client):
            result = self.partner.action_check_vies()
        self.assertIn("ACME SP. Z O.O.", result["params"]["message"])

    def test_de_prefix_stripped_before_api_call(self):
        germany = self.env.ref("base.de")
        self.partner.country_id = germany
        self.partner.vat = "DE123456789"
        mock_client = MagicMock()
        mock_client.check_vat.return_value = self._vies_result()
        with patch(_VIES_CLIENT, return_value=mock_client):
            self.partner.action_check_vies()
        mock_client.check_vat.assert_called_once_with("DE", "123456789")
