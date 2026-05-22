from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    xpt_inactivity_warning_days = fields.Integer(
        related="company_id.xpt_inactivity_warning_days",
        readonly=False,
    )
    xpt_inactivity_critical_days = fields.Integer(
        related="company_id.xpt_inactivity_critical_days",
        readonly=False,
    )
    xpt_inactivity_batch_size = fields.Integer(
        related="company_id.xpt_inactivity_batch_size",
        readonly=False,
    )
    xpt_inactivity_email_enabled = fields.Boolean(
        related="company_id.xpt_inactivity_email_enabled",
        readonly=False,
    )
    xpt_inactivity_email_salesperson = fields.Boolean(
        related="company_id.xpt_inactivity_email_salesperson",
        readonly=False,
    )
    xpt_inactivity_email_recipients = fields.Many2many(
        related="company_id.xpt_inactivity_email_recipients",
        readonly=False,
    )
