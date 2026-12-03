"""C5 : le journal d'audit ne s'efface pas depuis l'admin."""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from core.models import AuditLog

User = get_user_model()


class AuditLogAdminNoDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(phone="+22370009900", password="x-Admin-2026", display_name="Admin")
        self.entry = AuditLog.objects.create(action="test.entry", entity_type="Test", entity_id=1)
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

    def _request(self):
        request = RequestFactory().get("/admin/core/auditlog/")
        request.user = self.user
        return request

    def test_no_delete_action_even_for_superuser(self):
        model_admin = admin.site._registry[AuditLog]
        self.assertNotIn("delete_selected", model_admin.get_actions(self._request()))
        self.assertFalse(model_admin.has_delete_permission(self._request(), self.entry))

    def test_delete_page_refused(self):
        url = reverse("admin:core_auditlog_delete", args=[self.entry.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(AuditLog.objects.filter(pk=self.entry.pk).exists())

    def test_posting_the_bulk_action_deletes_nothing(self):
        self.client.post(
            reverse("admin:core_auditlog_changelist"),
            {"action": "delete_selected", "_selected_action": [self.entry.pk], "post": "yes"},
        )
        self.assertTrue(AuditLog.objects.filter(pk=self.entry.pk).exists())
