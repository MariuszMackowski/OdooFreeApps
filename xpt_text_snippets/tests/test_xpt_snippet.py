from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class SnippetTestMixin:
    """Shared helpers for snippet test classes."""

    def _create_user(self, login, group_xml_id="base.group_user"):
        """Create a minimal internal user in the given group."""
        return self.env["res.users"].with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": login,
            "groups_id": [Command.set([self.env.ref(group_xml_id).id])],
        })


class TestSnippetBasic(SnippetTestMixin, TransactionCase):
    """Tests for xpt.snippet field defaults and creation."""

    def test_create_personal_snippet(self):
        """A snippet with user_id set is stored as a personal snippet."""
        snippet = self.env["xpt.snippet"].create({
            "name": "Thank you",
            "body": "Thank you for your order.",
            "user_id": self.env.user.id,
        })
        self.assertEqual(snippet.name, "Thank you")
        self.assertEqual(snippet.body, "Thank you for your order.")
        self.assertEqual(snippet.user_id, self.env.user)

    def test_create_global_snippet(self):
        """A snippet without user_id is a global snippet (user_id is False)."""
        snippet = self.env["xpt.snippet"].create({
            "name": "Global greeting",
            "body": "Hello, how can I help you?",
            "user_id": False,
        })
        self.assertFalse(snippet.user_id)

    def test_shortcut_is_optional(self):
        """Snippets can be created without a shortcut keyword."""
        snippet = self.env["xpt.snippet"].create({
            "name": "No shortcut",
            "body": "Some text.",
        })
        self.assertFalse(snippet.shortcut)

    def test_shortcut_stored_correctly(self):
        """Shortcut keyword is stored and retrieved correctly."""
        snippet = self.env["xpt.snippet"].create({
            "name": "Confirmation",
            "shortcut": "conf",
            "body": "Please confirm receipt.",
        })
        self.assertEqual(snippet.shortcut, "conf")

    def test_sequence_defaults_to_ten(self):
        """Sequence defaults to 10 when not specified."""
        snippet = self.env["xpt.snippet"].create({
            "name": "Seq test",
            "body": "body",
        })
        self.assertEqual(snippet.sequence, 10)

    def test_global_snippet_readable_by_any_internal_user(self):
        """Any internal user can read a global snippet (user_id = False)."""
        snippet = self.env["xpt.snippet"].create({
            "name": "Global",
            "body": "Global body.",
            "user_id": False,
        })
        reader = self._create_user("reader@test.com")
        found = self.env["xpt.snippet"].with_user(reader).browse(snippet.id)
        self.assertEqual(found.body, "Global body.")

    def test_personal_snippet_readable_by_other_user(self):
        """A personal snippet is readable by other internal users."""
        user_a = self._create_user("user_a@test.com")
        snippet = self.env["xpt.snippet"].with_user(user_a).create({
            "name": "Personal",
            "body": "My note.",
            "user_id": user_a.id,
        })
        user_b = self._create_user("user_b@test.com")
        found = self.env["xpt.snippet"].with_user(user_b).browse(snippet.id)
        self.assertEqual(found.body, "My note.")


class TestSnippetSecurity(SnippetTestMixin, TransactionCase):
    """Tests for xpt.snippet record-level security rules."""

    def setUp(self):
        super().setUp()
        self.user_a = self._create_user("user_a@test.com")
        self.user_b = self._create_user("user_b@test.com")

    def _make_personal(self, user, name="Snippet", body="Body"):
        """Create a personal snippet owned by the given user."""
        return self.env["xpt.snippet"].with_user(user).create({
            "name": name,
            "body": body,
            "user_id": user.id,
        })

    def test_user_can_edit_own_snippet(self):
        """A user can update the body of their own snippet."""
        snippet = self._make_personal(self.user_a)
        self.env["xpt.snippet"].with_user(self.user_a).browse(snippet.id).write({
            "body": "Updated.",
        })
        snippet.invalidate_recordset()
        self.assertEqual(snippet.body, "Updated.")

    def test_user_can_delete_own_snippet(self):
        """A user can unlink their own snippet."""
        snippet = self._make_personal(self.user_a)
        sid = snippet.id
        self.env["xpt.snippet"].with_user(self.user_a).browse(sid).unlink()
        self.assertFalse(self.env["xpt.snippet"].search([("id", "=", sid)]))

    def test_user_cannot_edit_other_users_snippet(self):
        """A user cannot write to a snippet owned by another user."""
        snippet = self._make_personal(self.user_a)
        with self.assertRaises(AccessError):
            self.env["xpt.snippet"].with_user(self.user_b).browse(snippet.id).write({
                "body": "Hijacked.",
            })

    def test_user_cannot_delete_other_users_snippet(self):
        """A user cannot unlink a snippet owned by another user."""
        snippet = self._make_personal(self.user_a)
        with self.assertRaises(AccessError):
            self.env["xpt.snippet"].with_user(self.user_b).browse(snippet.id).unlink()

    def test_user_cannot_edit_global_snippet(self):
        """A regular user cannot write to a global snippet (user_id = False)."""
        global_snippet = self.env["xpt.snippet"].create({
            "name": "Global",
            "body": "Shared.",
            "user_id": False,
        })
        with self.assertRaises(AccessError):
            self.env["xpt.snippet"].with_user(self.user_a).browse(global_snippet.id).write({
                "body": "Tampered.",
            })

    def test_admin_can_edit_any_snippet(self):
        """A user in base.group_system can write to any snippet."""
        snippet = self._make_personal(self.user_a)
        admin = self._create_user("admin@test.com", group_xml_id="base.group_system")
        self.env["xpt.snippet"].with_user(admin).browse(snippet.id).write({
            "body": "Admin override.",
        })
        snippet.invalidate_recordset()
        self.assertEqual(snippet.body, "Admin override.")

    def test_admin_can_delete_any_snippet(self):
        """A user in base.group_system can unlink any snippet."""
        snippet = self._make_personal(self.user_a)
        sid = snippet.id
        admin = self._create_user("admin_del@test.com", group_xml_id="base.group_system")
        self.env["xpt.snippet"].with_user(admin).browse(sid).unlink()
        self.assertFalse(self.env["xpt.snippet"].search([("id", "=", sid)]))

    def test_regular_user_cannot_create_global_snippet(self):
        """A regular user cannot create a snippet with user_id=False."""
        with self.assertRaises((AccessError, ValidationError)):
            self.env["xpt.snippet"].with_user(self.user_a).create({
                "name": "Global attempt",
                "body": "Body.",
                "user_id": False,
            })

    def test_regular_user_cannot_promote_snippet_to_global(self):
        """A regular user cannot change their own snippet's owner to nobody (global)."""
        snippet = self._make_personal(self.user_a)
        with self.assertRaises((AccessError, ValidationError)):
            self.env["xpt.snippet"].with_user(self.user_a).browse(snippet.id).write({
                "user_id": False,
            })
