from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    """Adds GUS BIR1 API settings and partner re-check interval to Settings."""

    _inherit = "res.config.settings"

    xpt_pl_partners_gus_api_key = fields.Char(
        string="GUS API Key",
        config_parameter="xpt_pl_partners.gus_api_key",
        password=True,
    )
    xpt_pl_partners_gus_sandbox_mode = fields.Boolean(
        string="Sandbox Mode",
        config_parameter="xpt_pl_partners.gus_sandbox_mode",
    )
    xpt_pl_partners_ceidg_api_key = fields.Char(
        string="CEIDG API Token",
        config_parameter="xpt_pl_partners.ceidg_api_key",
        password=True,
    )
    xpt_pl_partners_recheck_interval = fields.Selection(
        selection=[
            ("none", "Disabled"),
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
        ],
        string="Partner Re-check Interval",
        default="weekly",
    )

    def get_values(self):
        """Read cron interval_type and map to selection value."""
        res = super().get_values()
        cron = self.env.ref(
            "xpt_pl_partners.cron_recheck_partners", raise_if_not_found=False
        )
        if cron:
            if not cron.active:
                res["xpt_pl_partners_recheck_interval"] = "none"
            else:
                mapping = {"days": "daily", "weeks": "weekly", "months": "monthly"}
                res["xpt_pl_partners_recheck_interval"] = mapping.get(
                    cron.interval_type, "weekly"
                )
        return res

    def set_values(self):
        """Persist interval selection by writing directly to the cron record."""
        super().set_values()
        cron = self.env.ref(
            "xpt_pl_partners.cron_recheck_partners", raise_if_not_found=False
        )
        if not cron:
            return
        interval = self.xpt_pl_partners_recheck_interval
        if interval == "none":
            cron.write({"active": False})
            return
        mapping = {
            "daily": {"interval_number": 1, "interval_type": "days"},
            "weekly": {"interval_number": 1, "interval_type": "weeks"},
            "monthly": {"interval_number": 1, "interval_type": "months"},
        }
        if interval in mapping:
            cron.write({"active": True, **mapping[interval]})
