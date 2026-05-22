from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class XptSnippet(models.Model):
    """Reusable text snippet, either global (user_id = False) or personal."""

    _name = "xpt.snippet"
    _description = "Text Snippet"
    _order = "sequence asc, name asc"

    name = fields.Char(string="Title", required=True)
    shortcut = fields.Char(
        string="Shortcut",
        help="Short keyword used to filter snippets when typing // in a text field.",
    )
    body = fields.Text(string="Content", required=True)
    user_id = fields.Many2one(
        "res.users",
        string="Owner",
        ondelete="cascade",
        default=lambda self: self.env.user,
        help="Leave empty to make this snippet available to all users.",
    )
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(string="Active", default=True)

    @api.constrains("user_id")
    def _check_global_snippet_access(self):
        """Prevent non-admin users from creating or promoting snippets to global."""
        if self.env.su or self.env.user.has_group("base.group_system"):
            return
        for rec in self:
            if not rec.user_id:
                raise ValidationError(_("Only administrators can create global snippets."))
