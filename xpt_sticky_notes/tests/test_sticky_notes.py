from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class StickyNoteTestMixin:
    """Shared helpers for sticky-note test classes."""

    def _create_user(self, login, group_xml_id="base.group_user"):
        """Create a minimal user belonging to the given group."""
        return self.env["res.users"].with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": login,
            "groups_id": [Command.set([self.env.ref(group_xml_id).id])],
        })


class TestStickyNoteBasic(StickyNoteTestMixin, TransactionCase):
    """Tests for xpt.sticky.note field defaults and basic creation."""

    def setUp(self):
        super().setUp()
        self.partner = self.env["res.partner"].create({"name": "Note Target"})

    def test_create_stores_all_fields(self):
        """A note stores res_model, res_id, body, color, and author_id correctly."""
        note = self.env["xpt.sticky.note"].create({
            "res_model": "res.partner",
            "res_id": self.partner.id,
            "body": "Call this customer.",
            "color": "green",
        })
        self.assertEqual(note.res_model, "res.partner")
        self.assertEqual(note.res_id, self.partner.id)
        self.assertEqual(note.body, "Call this customer.")
        self.assertEqual(note.color, "green")

    def test_author_defaults_to_current_user(self):
        """author_id is automatically set to the user who created the note."""
        note = self.env["xpt.sticky.note"].create({
            "res_model": "res.partner",
            "res_id": self.partner.id,
            "body": "Author default test.",
        })
        self.assertEqual(note.author_id, self.env.user)

    def test_color_defaults_to_yellow(self):
        """color defaults to 'yellow' when omitted at creation."""
        note = self.env["xpt.sticky.note"].create({
            "res_model": "res.partner",
            "res_id": self.partner.id,
            "body": "Color default test.",
        })
        self.assertEqual(note.color, "yellow")

    def test_all_valid_colors_accepted(self):
        """Notes can be created with each of the five available colors."""
        for color in ("yellow", "green", "red", "blue", "orange"):
            note = self.env["xpt.sticky.note"].create({
                "res_model": "res.partner",
                "res_id": self.partner.id,
                "body": f"Color: {color}",
                "color": color,
            })
            self.assertEqual(note.color, color)

    def test_multiple_notes_per_record(self):
        """Multiple notes can be attached to the same res_model / res_id pair."""
        notes = self.env["xpt.sticky.note"].create([
            {"res_model": "res.partner", "res_id": self.partner.id, "body": "First note."},
            {"res_model": "res.partner", "res_id": self.partner.id, "body": "Second note."},
            {"res_model": "res.partner", "res_id": self.partner.id, "body": "Third note."},
        ])
        found = self.env["xpt.sticky.note"].search([
            ("res_model", "=", "res.partner"),
            ("res_id", "=", self.partner.id),
        ])
        self.assertEqual(len(found), 3)
        self.assertEqual(set(notes.ids), set(found.ids))

    def test_notes_are_readable_by_any_internal_user(self):
        """Any internal user can read notes regardless of who authored them."""
        note = self.env["xpt.sticky.note"].create({
            "res_model": "res.partner",
            "res_id": self.partner.id,
            "body": "Shared note.",
        })
        reader = self._create_user("reader@example.com")
        found = self.env["xpt.sticky.note"].with_user(reader).browse(note.id)
        self.assertEqual(found.body, "Shared note.")


class TestStickyNoteSecurity(StickyNoteTestMixin, TransactionCase):
    """Tests for xpt.sticky.note record-level security rules."""

    def setUp(self):
        super().setUp()
        self.partner = self.env["res.partner"].create({"name": "Security Target"})
        self.user_a = self._create_user("user_a@example.com")
        self.user_b = self._create_user("user_b@example.com")

    def _create_note_as(self, user, body="Test note."):
        """Create a sticky note on behalf of the given user."""
        return self.env["xpt.sticky.note"].with_user(user).create({
            "res_model": "res.partner",
            "res_id": self.partner.id,
            "body": body,
        })

    def test_user_can_edit_own_note(self):
        """A user can update the body of their own sticky note."""
        note = self._create_note_as(self.user_a)
        self.env["xpt.sticky.note"].with_user(self.user_a).browse(note.id).write({
            "body": "Updated body.",
        })
        note.invalidate_recordset()
        self.assertEqual(note.body, "Updated body.")

    def test_user_can_delete_own_note(self):
        """A user can unlink their own sticky note."""
        note = self._create_note_as(self.user_a)
        note_id = note.id
        self.env["xpt.sticky.note"].with_user(self.user_a).browse(note_id).unlink()
        self.assertFalse(self.env["xpt.sticky.note"].search([("id", "=", note_id)]))

    def test_user_cannot_edit_other_users_note(self):
        """A user cannot write to a note authored by a different user."""
        note = self._create_note_as(self.user_a)
        with self.assertRaises(AccessError):
            self.env["xpt.sticky.note"].with_user(self.user_b).browse(note.id).write({
                "body": "Attempted overwrite.",
            })

    def test_user_cannot_delete_other_users_note(self):
        """A user cannot unlink a note authored by a different user."""
        note = self._create_note_as(self.user_a)
        with self.assertRaises(AccessError):
            self.env["xpt.sticky.note"].with_user(self.user_b).browse(note.id).unlink()

    def test_admin_can_edit_any_note(self):
        """A user in base.group_system can write to any note regardless of author."""
        note = self._create_note_as(self.user_a)
        admin = self._create_user("admin_edit@example.com", group_xml_id="base.group_system")
        self.env["xpt.sticky.note"].with_user(admin).browse(note.id).write({
            "body": "Admin override.",
        })
        note.invalidate_recordset()
        self.assertEqual(note.body, "Admin override.")

    def test_admin_can_delete_any_note(self):
        """A user in base.group_system can unlink any note regardless of author."""
        note = self._create_note_as(self.user_a)
        note_id = note.id
        admin = self._create_user("admin_delete@example.com", group_xml_id="base.group_system")
        self.env["xpt.sticky.note"].with_user(admin).browse(note_id).unlink()
        self.assertFalse(self.env["xpt.sticky.note"].search([("id", "=", note_id)]))

    def test_cannot_change_author_after_creation(self):
        """write() raises ValidationError when attempting to reassign author_id."""
        note = self._create_note_as(self.user_a)
        with self.assertRaises(ValidationError):
            self.env["xpt.sticky.note"].with_user(self.user_a).browse(note.id).write({
                "author_id": self.user_b.id,
            })

    def test_user_can_read_other_users_note(self):
        """Any internal user can read notes authored by other users (read is unrestricted by record rules)."""
        note = self._create_note_as(self.user_a)
        found = self.env["xpt.sticky.note"].with_user(self.user_b).browse(note.id)
        self.assertEqual(found.body, note.body)

    def test_author_field_set_correctly_under_different_user(self):
        """author_id is set to the acting user even when created via with_user."""
        note = self._create_note_as(self.user_a)
        self.assertEqual(note.author_id, self.user_a)

        note_b = self._create_note_as(self.user_b)
        self.assertEqual(note_b.author_id, self.user_b)
