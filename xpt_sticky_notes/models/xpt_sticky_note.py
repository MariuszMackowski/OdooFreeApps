from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class XptStickyNote(models.Model):
    """Polymorphic sticky note attachable to any Odoo record via res_model + res_id."""

    _name = "xpt.sticky.note"
    _description = "Sticky Note"
    _order = "create_date desc"
    _rec_name = "body"

    res_model = fields.Char(string="Related Model", required=True, index=True)
    res_id = fields.Integer(string="Related ID", required=True, index=True)
    body = fields.Text(string="Note", required=True)
    color = fields.Selection(
        selection=[
            ("yellow", "Yellow"),
            ("green", "Green"),
            ("red", "Red"),
            ("blue", "Blue"),
            ("orange", "Orange"),
        ],
        string="Color",
        required=True,
        default="yellow",
    )
    author_id = fields.Many2one(
        "res.users",
        string="Author",
        required=True,
        default=lambda self: self.env.user,
        ondelete="cascade",
    )

    def write(self, vals):
        """Prevent reassigning author_id after creation (superuser-exempt)."""
        if "author_id" in vals and not self.env.su:
            raise ValidationError(_("Note author cannot be changed."))
        return super().write(vals)
