from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.translate import _


class ResCompany(models.Model):
    _inherit = "res.company"

    xpt_inactivity_warning_days = fields.Integer(
        string="Warning Threshold (days)",
        default=30,
    )
    xpt_inactivity_critical_days = fields.Integer(
        string="Critical Threshold (days)",
        default=60,
    )
    xpt_inactivity_batch_size = fields.Integer(
        string="Recompute Batch Size",
        default=500,
    )
    xpt_inactivity_email_enabled = fields.Boolean(
        string="Enable Email Report",
        default=False,
    )
    xpt_inactivity_email_salesperson = fields.Boolean(
        string="Send to Assigned Salesperson",
        default=True,
    )
    xpt_inactivity_email_recipients = fields.Many2many(
        comodel_name="res.partner",
        relation="xpt_inactivity_company_recipients_rel",
        string="Additional Email Recipients",
        domain=[("email", "!=", False)],
    )

    @api.constrains("xpt_inactivity_warning_days", "xpt_inactivity_critical_days")
    def _check_xpt_inactivity_thresholds(self):
        """Warning threshold must be strictly less than critical threshold."""
        for company in self:
            if company.xpt_inactivity_warning_days >= company.xpt_inactivity_critical_days:
                raise ValidationError(
                    _("Warning threshold must be less than the critical threshold.")
                )

    def write(self, vals):
        """Recompute all partner inactivity levels when thresholds change."""
        result = super().write(vals)
        if vals.keys() & {"xpt_inactivity_warning_days", "xpt_inactivity_critical_days"}:
            batch_size = self.env.company.xpt_inactivity_batch_size or 500
            self.env["res.partner"]._xpt_recompute_inactivity_in_batches(batch_size)
        return result
