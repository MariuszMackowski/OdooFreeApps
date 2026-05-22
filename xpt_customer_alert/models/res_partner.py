from datetime import date

import odoo.tools.config as odoo_config
from odoo import api, fields, models
from odoo.tools.translate import _


class ResPartner(models.Model):
    _inherit = "res.partner"

    xpt_last_sale_date = fields.Date(
        string="Last Sale Date",
        compute="_compute_xpt_inactivity",
        store=True,
    )
    xpt_inactivity_level = fields.Integer(
        string="Inactivity Level",
        compute="_compute_xpt_inactivity",
        store=True,
    )
    xpt_inactivity_status = fields.Selection(
        selection=[
            ("active", "Active"),
            ("warning", "Warning"),
            ("critical", "Critical"),
        ],
        string="Inactivity Status",
        compute="_compute_xpt_inactivity_status",
    )
    xpt_inactivity_banner = fields.Char(
        string="Inactivity Banner",
        compute="_compute_xpt_inactivity_banner",
    )

    @api.depends("sale_order_ids.state", "sale_order_ids.date_order")
    def _compute_xpt_inactivity(self):
        """Compute last confirmed sale date and numeric inactivity level."""
        company = self.env.company
        warning_days = company.xpt_inactivity_warning_days
        critical_days = company.xpt_inactivity_critical_days
        today = date.today()
        for partner in self:
            confirmed = partner.sale_order_ids.filtered(
                lambda o: o.state in ("sale", "done")
            )
            if not confirmed:
                partner.xpt_last_sale_date = False
                partner.xpt_inactivity_level = 0
                continue
            last_dt = max(confirmed.mapped("date_order"))
            last_date = last_dt.date() if hasattr(last_dt, "date") else last_dt
            partner.xpt_last_sale_date = last_date
            days_inactive = (today - last_date).days
            if days_inactive > critical_days:
                partner.xpt_inactivity_level = 2
            elif days_inactive > warning_days:
                partner.xpt_inactivity_level = 1
            else:
                partner.xpt_inactivity_level = 0

    @api.depends("xpt_inactivity_level", "xpt_last_sale_date")
    def _compute_xpt_inactivity_banner(self):
        """Compute a single-line banner message for the partner form view."""
        for partner in self:
            if partner.xpt_inactivity_level == 0 or not partner.xpt_last_sale_date:
                partner.xpt_inactivity_banner = False
                continue
            formatted = partner.xpt_last_sale_date.strftime("%b %-d, %Y")
            if partner.xpt_inactivity_level == 1:
                partner.xpt_inactivity_banner = _(
                    "This customer is becoming inactive — last sale on %s."
                ) % formatted
            else:
                partner.xpt_inactivity_banner = _(
                    "This customer is inactive — last sale on %s."
                ) % formatted

    @api.depends("xpt_inactivity_level")
    def _compute_xpt_inactivity_status(self):
        """Map numeric inactivity level to selection value for badge display."""
        mapping = {0: "active", 1: "warning", 2: "critical"}
        for partner in self:
            partner.xpt_inactivity_status = mapping.get(
                partner.xpt_inactivity_level, "active"
            )

    def _xpt_recompute_inactivity_in_batches(self, batch_size=500):
        """Recompute inactivity fields for all customers in batches.

        Commits after each batch (skipped in test mode) to avoid holding one
        large transaction. Called from res.company.write() and the daily cron.
        """
        domain = [("customer_rank", ">", 0)]
        offset = 0
        while True:
            partners = self.search(domain, limit=batch_size, offset=offset)
            if not partners:
                break
            partners._compute_xpt_inactivity()
            if not odoo_config["test_enable"]:
                self.env.cr.commit()
            offset += batch_size

    def _xpt_run_inactivity_cron(self):
        """Daily cron: recompute partner inactivity levels, then send email reports."""
        company = self.env.company
        batch_size = company.xpt_inactivity_batch_size or 500
        domain = [("customer_rank", ">", 0)]
        offset = 0
        while True:
            partners = self.search(domain, limit=batch_size, offset=offset)
            if not partners:
                break
            partners._compute_xpt_inactivity()
            # Commit after each batch in production to avoid long-running transactions.
            # Skipped in test mode to preserve test isolation.
            if not odoo_config['test_enable']:
                self.env.cr.commit()
            offset += batch_size

        if not company.xpt_inactivity_email_enabled:
            return

        inactive = self.search([
            ("customer_rank", ">", 0),
            ("xpt_inactivity_level", "in", [1, 2]),
        ])
        if not inactive:
            return

        today = date.today()
        warning_days = company.xpt_inactivity_warning_days
        critical_days = company.xpt_inactivity_critical_days

        partner_data_map = {
            p.id: {
                "name": p.name,
                "last_sale_date": str(p.xpt_last_sale_date) if p.xpt_last_sale_date else "",
                "days_inactive": (today - p.xpt_last_sale_date).days if p.xpt_last_sale_date else 0,
                "level": p.xpt_inactivity_level,
            }
            for p in inactive
        }
        partners_data = sorted(
            partner_data_map.values(),
            key=lambda x: (-x["level"], -x["days_inactive"]),
        )

        fixed_recipients = company.xpt_inactivity_email_recipients
        if fixed_recipients:
            emails = ",".join(r.email for r in fixed_recipients if r.email)
            if emails:
                self._xpt_send_inactivity_email(
                    emails, list(partners_data), today, warning_days, critical_days
                )

        if company.xpt_inactivity_email_salesperson:
            salesperson_map = {}
            for partner in inactive:
                sp = partner.user_id
                if sp and sp.email:
                    salesperson_map.setdefault(sp, [])
                    salesperson_map[sp].append(partner_data_map[partner.id])
            for salesperson, sp_data in salesperson_map.items():
                self._xpt_send_inactivity_email(
                    salesperson.email, sp_data, today, warning_days, critical_days
                )

    def _xpt_send_inactivity_email(
        self, email_to, partners_data, report_date, warning_days, critical_days
    ):
        """Render the QWeb template and dispatch a mail.mail record."""
        body = self.env["ir.qweb"]._render(
            "xpt_customer_alert.mail_template_inactivity_report",
            {
                "partners_data": partners_data,
                "report_date": report_date,
                "warning_days": warning_days,
                "critical_days": critical_days,
            },
        )
        self.env["mail.mail"].create({
            "subject": _("Customer Inactivity Report – %s") % report_date,
            "email_to": email_to,
            "body_html": body,
            "auto_delete": True,
        }).send()
