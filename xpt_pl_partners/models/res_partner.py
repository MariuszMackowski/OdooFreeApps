import re

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..services.gus_client import GUSClient, GUSError
from ..services.whitelist_client import WhitelistClient, WhitelistError
from ..services.vies_client import VIESClient, VIESError
from ..services.ceidg_client import CEIDGClient, CEIDGError

_NIP_WEIGHTS = [6, 5, 7, 2, 3, 4, 5, 6, 7]

_EU_COUNTRY_CODES = frozenset({
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI",
    "FR", "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT",
    "NL", "PL", "PT", "RO", "SE", "SI", "SK",
})


def _chunks(recordset, size):
    """Yield slices of a recordset in groups of *size*."""
    for i in range(0, len(recordset), size):
        yield recordset[i : i + size]


def _extract_nip_safe(raw_vat: str) -> str | None:
    """Extract and validate a NIP from a raw VAT string without raising.

    Returns the 10-digit NIP string, or None if the value is missing,
    wrong length, or fails the NIP checksum.
    """
    nip = re.sub(r"[^0-9]", "", re.sub(r"^PL", "", (raw_vat or "").upper()))
    if len(nip) != 10:
        return None
    total = sum(int(nip[i]) * _NIP_WEIGHTS[i] for i in range(9))
    if total % 11 != int(nip[9]):
        return None
    return nip


class ResPartner(models.Model):
    """Extension of res.partner with Polish business verification tools."""

    _inherit = "res.partner"

    # --- GUS fields ---
    xpedyt_regon = fields.Char(string="REGON")
    xpedyt_krs = fields.Char(string="KRS")
    xpedyt_gus_status = fields.Selection(
        selection=[
            ("unchecked", "Not checked"),
            ("found", "Found"),
        ],
        string="GUS Status",
        default="unchecked",
        readonly=True,
    )
    xpedyt_gus_check_date = fields.Date(string="GUS Last Check", readonly=True)

    # --- CEIDG fields ---
    xpedyt_ceidg_status = fields.Selection(
        selection=[
            ("unchecked", "Not checked"),
            ("active", "Active"),
            ("suspended", "Suspended"),
            ("closed", "Closed"),
            ("not_found", "Not found"),
            ("error", "Error"),
        ],
        string="CEIDG Status",
        default="unchecked",
        readonly=True,
    )
    xpedyt_ceidg_check_date = fields.Date(string="CEIDG Last Check", readonly=True)

    # --- MF Biała Lista fields ---
    xpedyt_whitelist_status = fields.Selection(
        selection=[
            ("unchecked", "Not checked"),
            ("active", "Active"),
            ("inactive", "Inactive"),
            ("not_found", "Not found"),
            ("error", "Error"),
        ],
        string="VAT Whitelist Status",
        default="unchecked",
        readonly=True,
    )
    xpedyt_whitelist_check_date = fields.Date(
        string="Whitelist Last Check", readonly=True
    )
    xpedyt_whitelist_accounts = fields.Text(
        string="Whitelist Bank Accounts",
        readonly=True,
        help="Bank accounts registered with the MF VAT whitelist (one per line).",
    )

    # --- VIES fields ---
    xpedyt_vies_status = fields.Selection(
        selection=[
            ("unchecked", "Not checked"),
            ("valid", "Valid"),
            ("invalid", "Invalid"),
            ("error", "Error"),
        ],
        string="VIES Status",
        default="unchecked",
        readonly=True,
    )
    xpedyt_vies_check_date = fields.Date(string="VIES Last Check", readonly=True)

    # --- Helper for view visibility ---
    xpedyt_is_eu_country = fields.Boolean(
        string="Is EU Country",
        compute="_compute_is_eu_country",
        store=False,
    )

    @api.depends("country_id")
    def _compute_is_eu_country(self):
        """Set True when the partner's country is an EU member state."""
        for rec in self:
            code = rec.country_id.code or ""
            rec.xpedyt_is_eu_country = code.upper() in _EU_COUNTRY_CODES

    # ------------------------------------------------------------------
    # GUS BIR1 action
    # ------------------------------------------------------------------

    def action_fetch_gus_data(self):
        """Fetch company data from GUS BIR1 for the current partner.

        Reads the vat field (NIP), queries GUS BIR1, and populates name,
        address, country, REGON, KRS, and GUS check date.
        Raises UserError on validation or API failure.
        """
        self.ensure_one()
        today = fields.Date.today()

        if not self.vat:
            raise UserError(_("Please enter a VAT/NIP number first."))

        nip = self._clean_nip(self.vat)
        client = self._get_gus_client()

        try:
            data = client.lookup_nip(nip)
        except GUSError as exc:
            raise UserError(str(exc)) from exc

        poland = self.env.ref("base.pl", raise_if_not_found=False)
        values = {
            "name": data["name"],
            "street": data["street"],
            "city": data["city"],
            "zip": data["zip"],
            "xpedyt_regon": data["regon"],
            "xpedyt_gus_status": "found",
            "xpedyt_gus_check_date": today,
            "vat": data["vat"],
        }
        if data.get("krs"):
            values["xpedyt_krs"] = data["krs"]
        if poland:
            values["country_id"] = poland.id

        self.write(values)

        self._post_verification_chatter(
            _("GUS data fetched"),
            [
                _("Name: %s") % data["name"],
                _("REGON: %s") % data["regon"],
                _("Checked: %s") % today,
            ],
        )

        self.env.user._bus_send("simple_notification", {
            "type": "success",
            "title": _("GUS Data Fetched"),
            "message": _("Company data has been updated successfully."),
        })
        return False

    # ------------------------------------------------------------------
    # CEIDG action
    # ------------------------------------------------------------------

    def action_fetch_ceidg_data(self):
        """Fetch sole proprietor data from CEIDG by NIP.

        Populates name, address, REGON, and CEIDG status. Works for JDG
        entries that GUS BIR1 does not cover well.
        Raises UserError on missing NIP or API failure.
        """
        self.ensure_one()

        if not self.vat:
            raise UserError(_("Please enter a VAT/NIP number first."))

        nip = self._clean_nip(self.vat)
        today = fields.Date.today()
        client = self._get_ceidg_client()

        try:
            data = client.lookup_nip(nip)
        except CEIDGError as exc:
            raise UserError(str(exc)) from exc

        if data["status"] == "not_found":
            self.write({
                "xpedyt_ceidg_status": "not_found",
                "xpedyt_ceidg_check_date": today,
            })
            self._post_verification_chatter(
                _("CEIDG lookup — Not found"),
                [_("Checked: %s") % today],
            )
            self.env.user._bus_send("simple_notification", {
                "type": "warning",
                "title": _("Not found in CEIDG"),
                "message": _("This NIP was not found in the CEIDG registry."),
            })
            return False

        poland = self.env.ref("base.pl", raise_if_not_found=False)
        known_statuses = ("active", "suspended", "closed")
        ceidg_status = data["status"] if data["status"] in known_statuses else "error"
        values = {
            "name": data["name"],
            "street": data["street"],
            "city": data["city"],
            "zip": data["zip"],
            "xpedyt_regon": data["regon"],
            "xpedyt_ceidg_status": ceidg_status,
            "xpedyt_ceidg_check_date": today,
        }
        if data["nip"]:
            values["vat"] = f"PL{data['nip']}"
        if poland:
            values["country_id"] = poland.id

        self.write(values)

        status_labels = {
            "active": _("Active"),
            "suspended": _("Suspended"),
            "closed": _("Closed"),
        }
        self._post_verification_chatter(
            _("CEIDG data fetched"),
            [
                _("Name: %s") % data["name"],
                _("Status: %s") % status_labels.get(ceidg_status, ceidg_status),
                _("REGON: %s") % data["regon"],
                _("Checked: %s") % today,
            ],
        )

        notif_type = "success" if ceidg_status == "active" else "warning"
        self.env.user._bus_send("simple_notification", {
            "type": notif_type,
            "title": _("CEIDG Data Fetched"),
            "message": _("Status: %s") % status_labels.get(ceidg_status, ceidg_status),
        })
        return False

    # ------------------------------------------------------------------
    # MF Biała Lista action
    # ------------------------------------------------------------------

    def action_check_whitelist(self):
        """Check if the partner's NIP is on the MF VAT Whitelist.

        Stores result fields and bank accounts. Returns a notification
        with active/inactive status and a warning for any Odoo bank
        accounts not found on the whitelist.
        Raises UserError on missing NIP or API failure.
        """
        self.ensure_one()

        if not self.vat:
            raise UserError(_("Please enter a VAT/NIP number first."))

        nip = self._clean_nip(self.vat)
        today = fields.Date.today()
        date_str = today.strftime("%Y-%m-%d")

        client = WhitelistClient()
        try:
            result = client.check_nip(nip, date_str)
        except WhitelistError as exc:
            self.write({
                "xpedyt_whitelist_status": "error",
                "xpedyt_whitelist_check_date": today,
            })
            raise UserError(str(exc)) from exc

        status = result["status"]
        whitelist_accounts = result["accounts"]

        self.write({
            "xpedyt_whitelist_status": status,
            "xpedyt_whitelist_check_date": today,
            "xpedyt_whitelist_accounts": "\n".join(whitelist_accounts),
        })

        if status == "active":
            chatter_title = _("VAT Whitelist checked — Active")
            chatter_lines = [_("Bank accounts: %d registered") % len(whitelist_accounts)]
        elif status == "not_found":
            chatter_title = _("VAT Whitelist checked — Not found")
            chatter_lines = []
        else:
            chatter_title = _("VAT Whitelist checked — %s") % status.title()
            chatter_lines = []

        unlisted = self._find_unlisted_bank_accounts(whitelist_accounts)
        if unlisted:
            chatter_lines.append(
                _("WARNING: The following bank accounts in Odoo are NOT on the whitelist:")
            )
            chatter_lines.extend(unlisted)

        chatter_lines.append(_("Checked: %s") % today)
        self._post_verification_chatter(chatter_title, chatter_lines)

        if status == "active":
            notif_type = "success"
            notif_title = _("Active VAT taxpayer")
            notif_msg = _("%d bank account(s) registered on the whitelist.") % len(whitelist_accounts)
        else:
            notif_type = "danger"
            notif_title = _("Not found / Inactive VAT taxpayer")
            notif_msg = _("This NIP was not found or is not an active VAT taxpayer.")

        unlisted = self._find_unlisted_bank_accounts(whitelist_accounts)
        if unlisted:
            notif_type = "danger"
            notif_msg += "\n" + _("WARNING: %d account(s) in Odoo are NOT on the whitelist.") % len(unlisted)

        self.env.user._bus_send("simple_notification", {
            "type": notif_type,
            "title": notif_title,
            "message": notif_msg,
            "sticky": bool(unlisted),
        })
        return False

    def _find_unlisted_bank_accounts(self, whitelist_accounts: list) -> list:
        """Return partner bank account numbers not present on the whitelist.

        Comparison normalises both sides by stripping spaces and the ``PL``
        country prefix from Polish IBANs (MF returns 26-digit numbers without
        the country prefix).
        """
        if not whitelist_accounts or not self.bank_ids:
            return []

        # Normalise whitelist entries: remove spaces → 26-digit strings
        normalised_whitelist = {acc.replace(" ", "") for acc in whitelist_accounts}

        unlisted = []
        for bank in self.bank_ids:
            acc = (bank.acc_number or "").replace(" ", "")
            # Strip 'PL' country prefix if present (Polish IBAN)
            if acc.upper().startswith("PL"):
                acc_compare = acc[2:]
            else:
                acc_compare = acc
            if acc_compare not in normalised_whitelist:
                unlisted.append(bank.acc_number or acc)

        return unlisted

    # ------------------------------------------------------------------
    # VIES action
    # ------------------------------------------------------------------

    def action_check_vies(self):
        """Validate the partner's VAT number via the EU VIES REST API.

        Strips the country code prefix from the VAT field before calling.
        Stores result and check date. Returns a notification.
        Raises UserError on missing VAT/country or API failure.
        """
        self.ensure_one()

        if not self.vat:
            raise UserError(_("Please enter a VAT number first."))
        if not self.country_id:
            raise UserError(_("Please set the partner country first."))

        country_code = (self.country_id.code or "").upper()
        vat_raw = self.vat.strip().upper()

        # Strip country prefix to get the pure VAT number
        if vat_raw.startswith(country_code):
            vat_number = vat_raw[len(country_code):]
        else:
            vat_number = vat_raw

        today = fields.Date.today()
        client = VIESClient()
        try:
            result = client.check_vat(country_code, vat_number)
        except VIESError as exc:
            self.write({
                "xpedyt_vies_status": "error",
                "xpedyt_vies_check_date": today,
            })
            raise UserError(str(exc)) from exc

        status = "valid" if result["is_valid"] else "invalid"

        self.write({
            "xpedyt_vies_status": status,
            "xpedyt_vies_check_date": today,
        })

        status_label = _("Valid") if result["is_valid"] else _("Invalid")
        chatter_lines = []
        if result.get("name"):
            chatter_lines.append(_("Name: %s") % result["name"])
        chatter_lines.append(_("Checked: %s") % today)
        self._post_verification_chatter(_("VIES checked — %s") % status_label, chatter_lines)

        self.env.user._bus_send("simple_notification", {
            "type": "success" if result["is_valid"] else "danger",
            "title": _("VIES: %s") % status_label,
            "message": _("VAT number %s is %s in VIES.") % (self.vat, status_label.lower()),
        })
        return False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _clean_nip(self, raw_vat: str) -> str:
        """Strip country prefix and non-digit characters from a VAT/NIP string.

        Validates that the result is exactly 10 digits and passes the NIP
        checksum. Returns the cleaned 10-digit NIP string.
        Raises UserError if invalid.
        """
        nip = re.sub(r"[^0-9]", "", re.sub(r"^PL", "", raw_vat.upper()))
        if len(nip) != 10:
            raise UserError(_("NIP must be exactly 10 digits."))
        total = sum(int(nip[i]) * _NIP_WEIGHTS[i] for i in range(9))
        if total % 11 != int(nip[9]):
            raise UserError(_("NIP checksum is invalid."))
        return nip

    def _get_ceidg_client(self) -> CEIDGClient:
        """Instantiate CEIDGClient from ir.config_parameter settings."""
        ICP = self.env["ir.config_parameter"].sudo()
        api_key = ICP.get_param("xpt_pl_partners.ceidg_api_key", default="")
        if not api_key:
            raise UserError(
                _(
                    "CEIDG API token is not configured. "
                    "Go to Settings → Technical → PL Partners."
                )
            )
        return CEIDGClient(api_key=api_key)

    def _get_gus_client(self) -> GUSClient:
        """Instantiate GUSClient from ir.config_parameter settings."""
        ICP = self.env["ir.config_parameter"].sudo()
        api_key = ICP.get_param("xpt_pl_partners.gus_api_key", default="")
        sandbox = ICP.get_param("xpt_pl_partners.gus_sandbox_mode", default="False") == "True"

        if not api_key and not sandbox:
            raise UserError(
                _(
                    "GUS API key is not configured. "
                    "Go to Settings → Technical → PL Partners."
                )
            )
        return GUSClient(api_key=api_key, sandbox=sandbox)

    # ------------------------------------------------------------------
    # Cron re-verification
    # ------------------------------------------------------------------

    def _cron_recheck_partners(self):
        """Re-check Whitelist and VIES for all relevant partners.

        Called by ir.cron on a configurable schedule. Logs to chatter
        only when a status change is detected.
        """
        today = fields.Date.today()

        pl_country = self.env.ref("base.pl", raise_if_not_found=False)
        pl_country_id = pl_country.id if pl_country else 0

        whitelist_partners = self.search([
            ("is_company", "=", True),
            ("vat", "!=", False),
            "|",
            ("country_id", "=", pl_country_id),
            ("vat", "=ilike", "PL%"),
        ])
        for chunk in _chunks(whitelist_partners, 50):
            for partner in chunk:
                if (partner.xpedyt_whitelist_status == "error"
                        and partner.xpedyt_whitelist_check_date == today):
                    continue
                partner._cron_check_whitelist(today)

        eu_codes = list(_EU_COUNTRY_CODES)
        vies_partners = self.search([
            ("is_company", "=", True),
            ("vat", "!=", False),
            ("country_id.code", "in", eu_codes),
            ("xpedyt_vies_status", "!=", "unchecked"),
        ])
        for chunk in _chunks(vies_partners, 50):
            for partner in chunk:
                if (partner.xpedyt_vies_status == "error"
                        and partner.xpedyt_vies_check_date == today):
                    continue
                partner._cron_check_vies(today)

    def _cron_check_whitelist(self, today):
        """Re-check Whitelist for one partner. Log chatter only on status change."""
        self.ensure_one()
        nip = _extract_nip_safe(self.vat)
        if nip is None:
            return

        old_status = self.xpedyt_whitelist_status
        client = WhitelistClient()
        try:
            result = client.check_nip(nip, today.strftime("%Y-%m-%d"))
        except WhitelistError as exc:
            self.write({"xpedyt_whitelist_status": "error", "xpedyt_whitelist_check_date": today})
            if old_status != "error":
                self._post_verification_chatter(
                    _("VAT Whitelist auto-check failed"),
                    [_("Error: %s") % exc, _("Checked: %s") % today],
                )
            return

        new_status = result["status"]
        self.write({
            "xpedyt_whitelist_status": new_status,
            "xpedyt_whitelist_check_date": today,
            "xpedyt_whitelist_accounts": "\n".join(result["accounts"]),
        })
        if new_status != old_status:
            self._post_verification_chatter(
                _("[Auto-check] VAT Whitelist: %s → %s") % (old_status, new_status),
                [_("Checked: %s") % today],
            )

    def _cron_check_vies(self, today):
        """Re-check VIES for one partner. Log chatter only on status change."""
        self.ensure_one()
        country_code = (self.country_id.code or "").upper()
        if country_code not in _EU_COUNTRY_CODES:
            return

        vat_raw = (self.vat or "").strip().upper()
        vat_number = vat_raw[len(country_code):] if vat_raw.startswith(country_code) else vat_raw

        old_status = self.xpedyt_vies_status
        client = VIESClient()
        try:
            result = client.check_vat(country_code, vat_number)
        except VIESError as exc:
            self.write({"xpedyt_vies_status": "error", "xpedyt_vies_check_date": today})
            if old_status != "error":
                self._post_verification_chatter(
                    _("VIES auto-check failed"),
                    [_("Error: %s") % exc, _("Checked: %s") % today],
                )
            return

        new_status = "valid" if result["is_valid"] else "invalid"
        self.write({"xpedyt_vies_status": new_status, "xpedyt_vies_check_date": today})
        if new_status != old_status:
            self._post_verification_chatter(
                _("[Auto-check] VIES: %s → %s") % (old_status, new_status),
                [_("Checked: %s") % today],
            )

    def _post_verification_chatter(self, title: str, lines: list[str]):
        """Post a formatted internal note to the partner chatter.

        Only logs — does not send email or notify followers.
        """
        self.ensure_one()
        body = Markup("<b>{}</b>").format(escape(title))
        if lines:
            body += Markup("<br/>") + Markup("<br/>").join(escape(line) for line in lines)
        self.message_post(body=body, message_type="comment", subtype_xmlid="mail.mt_note")
