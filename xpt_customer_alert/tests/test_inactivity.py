from datetime import date, timedelta

from odoo import Command
from odoo.tests.common import TransactionCase


class TestInactivitySettings(TransactionCase):
    """Tests for company-level inactivity settings."""

    def test_default_settings(self):
        """Company has correct default inactivity thresholds."""
        company = self.env.company
        self.assertEqual(company.xpt_inactivity_warning_days, 30)
        self.assertEqual(company.xpt_inactivity_critical_days, 60)
        self.assertEqual(company.xpt_inactivity_batch_size, 500)
        self.assertFalse(company.xpt_inactivity_email_enabled)
        self.assertTrue(company.xpt_inactivity_email_salesperson)

    def test_threshold_validation(self):
        """Warning days must be strictly less than critical days."""
        from odoo.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.env.company.write({
                "xpt_inactivity_warning_days": 60,
                "xpt_inactivity_critical_days": 30,
            })

    def test_equal_thresholds_rejected(self):
        """Equal warning and critical days are also rejected."""
        from odoo.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.env.company.write({
                "xpt_inactivity_warning_days": 30,
                "xpt_inactivity_critical_days": 30,
            })


class TestInactivityCompute(TransactionCase):
    """Tests for partner inactivity level computation."""

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.write({
            "xpt_inactivity_warning_days": 30,
            "xpt_inactivity_critical_days": 60,
        })
        self.partner = self.env["res.partner"].create({
            "name": "Inactivity Test Customer",
            "customer_rank": 1,
        })
        self.product = self.env["product.product"].create({
            "name": "Test Product",
            "type": "consu",
        })

    def _confirm_order(self, partner, days_ago):
        """Create and confirm a sale order dated `days_ago` days in the past."""
        order_date = date.today() - timedelta(days=days_ago)
        order = self.env["sale.order"].create({
            "partner_id": partner.id,
            "date_order": order_date,
        })
        self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": self.product.id,
            "product_uom_qty": 1,
            "price_unit": 100,
        })
        order.action_confirm()
        return order

    def test_active_partner_no_orders(self):
        """Partner with customer_rank > 0 but no orders stays at level 0."""
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 0)
        self.assertEqual(self.partner.xpt_inactivity_status, "active")

    def test_active_partner_recent_order(self):
        """Partner with order 10 days ago is active (below warning threshold)."""
        self._confirm_order(self.partner, days_ago=10)
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 0)
        self.assertEqual(self.partner.xpt_inactivity_status, "active")

    def test_warning_partner(self):
        """Partner with order 45 days ago is at warning level."""
        self._confirm_order(self.partner, days_ago=45)
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 1)
        self.assertEqual(self.partner.xpt_inactivity_status, "warning")

    def test_critical_partner(self):
        """Partner with order 90 days ago is at critical level."""
        self._confirm_order(self.partner, days_ago=90)
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 2)
        self.assertEqual(self.partner.xpt_inactivity_status, "critical")

    def test_last_sale_date_uses_most_recent_order(self):
        """last_sale_date reflects the most recent confirmed order."""
        self._confirm_order(self.partner, days_ago=90)
        self._confirm_order(self.partner, days_ago=10)
        self.partner.invalidate_recordset()
        expected = date.today() - timedelta(days=10)
        self.assertEqual(self.partner.xpt_last_sale_date, expected)
        self.assertEqual(self.partner.xpt_inactivity_level, 0)

    def test_draft_orders_ignored(self):
        """Draft sale orders do not count toward last_sale_date."""
        self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "date_order": date.today() - timedelta(days=5),
        })
        self.partner.invalidate_recordset()
        self.assertFalse(self.partner.xpt_last_sale_date)
        self.assertEqual(self.partner.xpt_inactivity_level, 0)

    def test_threshold_change_triggers_recompute(self):
        """Changing thresholds immediately recomputes partner inactivity levels."""
        self._confirm_order(self.partner, days_ago=45)
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 1)  # warning at 30d threshold

        # Raise warning threshold to 50 — partner should drop back to active
        self.company.write({
            "xpt_inactivity_warning_days": 50,
            "xpt_inactivity_critical_days": 80,
        })
        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.xpt_inactivity_level, 0)


class TestInactivityEdgeCases(TransactionCase):
    """Edge case and boundary tests for partner inactivity computation."""

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.write({
            "xpt_inactivity_warning_days": 30,
            "xpt_inactivity_critical_days": 60,
        })
        self.product = self.env["product.product"].create({
            "name": "Edge Case Product",
            "type": "consu",
        })

    def _make_partner(self, name, customer_rank=1):
        """Create a res.partner with the given name and customer_rank."""
        return self.env["res.partner"].create({
            "name": name,
            "customer_rank": customer_rank,
        })

    def _confirm_order(self, partner, days_ago):
        """Create and confirm a sale order dated `days_ago` days in the past."""
        order_date = date.today() - timedelta(days=days_ago)
        order = self.env["sale.order"].create({
            "partner_id": partner.id,
            "date_order": order_date,
        })
        self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": self.product.id,
            "product_uom_qty": 1,
            "price_unit": 100,
        })
        order.action_confirm()
        return order

    def test_boundary_exactly_at_warning_threshold(self):
        """Partner with order exactly warning_days ago is still ACTIVE (uses strict >)."""
        partner = self._make_partner("Exactly At Warning")
        warning_days = self.company.xpt_inactivity_warning_days
        self._confirm_order(partner, days_ago=warning_days)
        partner.invalidate_recordset()
        self.assertEqual(partner.xpt_inactivity_level, 0)
        self.assertEqual(partner.xpt_inactivity_status, "active")

    def test_boundary_one_day_over_warning(self):
        """Partner with order warning_days + 1 days ago is at WARNING level."""
        partner = self._make_partner("One Over Warning")
        warning_days = self.company.xpt_inactivity_warning_days
        self._confirm_order(partner, days_ago=warning_days + 1)
        partner.invalidate_recordset()
        self.assertEqual(partner.xpt_inactivity_level, 1)
        self.assertEqual(partner.xpt_inactivity_status, "warning")

    def test_boundary_exactly_at_critical_threshold(self):
        """Partner with order exactly critical_days ago is still WARNING, not critical."""
        partner = self._make_partner("Exactly At Critical")
        critical_days = self.company.xpt_inactivity_critical_days
        self._confirm_order(partner, days_ago=critical_days)
        partner.invalidate_recordset()
        self.assertEqual(partner.xpt_inactivity_level, 1)
        self.assertEqual(partner.xpt_inactivity_status, "warning")

    def test_boundary_one_day_over_critical(self):
        """Partner with order critical_days + 1 days ago is at CRITICAL level."""
        partner = self._make_partner("One Over Critical")
        critical_days = self.company.xpt_inactivity_critical_days
        self._confirm_order(partner, days_ago=critical_days + 1)
        partner.invalidate_recordset()
        self.assertEqual(partner.xpt_inactivity_level, 2)
        self.assertEqual(partner.xpt_inactivity_status, "critical")

    def test_cancelled_order_not_counted(self):
        """A cancelled sale order does not contribute to last_sale_date."""
        partner = self._make_partner("Cancelled Order Partner")
        order = self._confirm_order(partner, days_ago=90)
        order.action_cancel()
        partner.invalidate_recordset()
        self.assertFalse(partner.xpt_last_sale_date)
        self.assertEqual(partner.xpt_inactivity_level, 0)

    def test_inactivity_status_selection_values(self):
        """xpt_inactivity_status returns 'active', 'warning', 'critical' for the three levels."""
        active_partner = self._make_partner("Status Active")
        self._confirm_order(active_partner, days_ago=10)
        active_partner.invalidate_recordset()
        self.assertEqual(active_partner.xpt_inactivity_status, "active")

        warning_partner = self._make_partner("Status Warning")
        self._confirm_order(warning_partner, days_ago=45)
        warning_partner.invalidate_recordset()
        self.assertEqual(warning_partner.xpt_inactivity_status, "warning")

        critical_partner = self._make_partner("Status Critical")
        self._confirm_order(critical_partner, days_ago=90)
        critical_partner.invalidate_recordset()
        self.assertEqual(critical_partner.xpt_inactivity_status, "critical")

    def test_non_customer_partner_excluded_from_batch_recompute(self):
        """Partners with customer_rank=0 are excluded from batch recompute domain."""
        # Create the partner as non-customer; confirm an order (which may
        # auto-increment customer_rank), then force it back to 0 so the
        # partner falls outside the batch recompute domain (customer_rank > 0).
        partner = self._make_partner("Non Customer", customer_rank=0)
        self._confirm_order(partner, days_ago=90)
        partner.write({"customer_rank": 0})
        # Directly set a non-zero level to confirm batch recompute does NOT reset it.
        partner.write({"xpt_inactivity_level": 2})
        self.env["res.partner"]._xpt_recompute_inactivity_in_batches(500)
        partner.invalidate_recordset()
        # The batch recompute skips this partner, so the manually-set level persists.
        self.assertEqual(partner.xpt_inactivity_level, 2)


class TestInactivityCron(TransactionCase):
    """Tests for the daily cron email dispatch logic."""

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.write({
            "xpt_inactivity_warning_days": 30,
            "xpt_inactivity_critical_days": 60,
            "xpt_inactivity_email_enabled": True,
            "xpt_inactivity_email_salesperson": False,
        })
        self.product = self.env["product.product"].create({
            "name": "Cron Test Product",
            "type": "consu",
        })
        self.salesperson = self.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Cron Salesperson",
            "login": "cron_salesperson@example.com",
            "email": "cron_salesperson@example.com",
            "groups_id": [Command.set([
                self.env.ref("base.group_user").id,
                self.env.ref("sales_team.group_sale_salesman").id,
            ])],
        })
        self.partner = self.env["res.partner"].create({
            "name": "Inactive Cron Customer",
            "customer_rank": 1,
            "user_id": self.salesperson.id,
            "email": "inactive@example.com",
        })

    def _confirm_order(self, partner, days_ago):
        order_date = date.today() - timedelta(days=days_ago)
        order = self.env["sale.order"].create({
            "partner_id": partner.id,
            "date_order": order_date,
        })
        self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": self.product.id,
            "product_uom_qty": 1,
            "price_unit": 100,
        })
        order.action_confirm()
        return order

    def test_cron_sends_no_email_when_disabled(self):
        """Cron sends no mail when email_enabled is False."""
        self.company.write({"xpt_inactivity_email_enabled": False})
        self._confirm_order(self.partner, days_ago=90)
        mail_count_before = self.env["mail.mail"].search_count([])
        self.env["res.partner"]._xpt_run_inactivity_cron()
        mail_count_after = self.env["mail.mail"].search_count([])
        self.assertEqual(mail_count_before, mail_count_after)

    def test_cron_sends_no_email_when_no_inactive_partners(self):
        """Cron sends no mail when all customers are active."""
        self._confirm_order(self.partner, days_ago=5)
        mail_count_before = self.env["mail.mail"].search_count([])
        self.env["res.partner"]._xpt_run_inactivity_cron()
        mail_count_after = self.env["mail.mail"].search_count([])
        self.assertEqual(mail_count_before, mail_count_after)

    def test_cron_sends_email_to_fixed_recipients(self):
        """Cron sends one email to each fixed recipient when partner is inactive."""
        fixed_recipient = self.env["res.partner"].create({
            "name": "Fixed Recipient",
            "email": "fixed@example.com",
        })
        self.company.write({
            "xpt_inactivity_email_recipients": [Command.set([fixed_recipient.id])],
        })
        self._confirm_order(self.partner, days_ago=90)
        self.partner.invalidate_recordset()

        mail_count_before = self.env["mail.mail"].search_count([])
        self.env["res.partner"]._xpt_run_inactivity_cron()
        mails = self.env["mail.mail"].search([
            ("email_to", "like", "fixed@example.com"),
        ])
        self.assertTrue(mails)

    def test_cron_sends_email_to_salesperson(self):
        """Cron sends email to salesperson when email_salesperson is True."""
        self.company.write({"xpt_inactivity_email_salesperson": True})
        self._confirm_order(self.partner, days_ago=90)
        self.partner.invalidate_recordset()

        self.env["res.partner"]._xpt_run_inactivity_cron()
        mails = self.env["mail.mail"].search([
            ("email_to", "like", self.salesperson.email),
        ])
        self.assertTrue(mails)
