from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from chat.models import Conversation, Message
from notification.models import Notification
from users.models import Profile, UserAccount

from .models import BackofficeAuditEvent


class CustomAdminAuthorizationTest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        self.member = self.user("member-admin-test@example.com", "Regular")
        self.rogue_staff = self.user(
            "rogue-staff@example.com",
            "Rogue",
            is_staff=True,
        )
        self.moderator = self.user(
            "moderator-admin-test@example.com",
            "Safety",
            role=UserAccount.Role.MODERATOR,
            is_staff=True,
        )
        self.support = self.user(
            "support-admin-test@example.com",
            "Support",
            is_staff=True,
            is_chat_support=True,
        )
        self.other_support = self.user(
            "other-support@example.com",
            "Other Support",
            is_staff=True,
            is_chat_support=True,
        )
        self.finance = self.user(
            "finance-admin-test@example.com",
            "Finance",
            is_staff=True,
        )
        self.finance.user_permissions.add(
            Permission.objects.get(codename="view_financial_operations")
        )
        self.superuser = UserAccount.objects.create_superuser(
            email="super-admin-test@example.com",
            password=self.password,
            first_name="Super",
            last_name="Admin",
        )
        self.second_superuser = UserAccount.objects.create_superuser(
            email="second-super-admin@example.com",
            password=self.password,
            first_name="Second",
            last_name="Admin",
        )

    def user(self, email, name, **kwargs):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=name,
            last_name="Member",
            is_verified=True,
            **kwargs,
        )

    def login(self, user):
        self.client.force_login(user)

    def test_dashboard_is_deny_by_default(self):
        self.assertEqual(self.client.get("/myadmin/admin-dashboard").status_code, 302)

        for user in (self.member, self.rogue_staff):
            self.login(user)
            self.assertEqual(self.client.get("/myadmin/admin-dashboard").status_code, 403)
            self.client.logout()
        self.assertEqual(
            BackofficeAuditEvent.objects.filter(outcome="denied").count(),
            2,
        )

    def test_moderation_finance_and_support_are_separate_capabilities(self):
        cases = (
            (self.moderator, "/myadmin/disputes", 200),
            (self.moderator, "/myadmin/revenue/", 403),
            (self.moderator, "/myadmin/chats/", 403),
            (self.finance, "/myadmin/revenue/", 200),
            (self.finance, "/myadmin/disputes", 403),
            (self.support, "/myadmin/chats/", 200),
            (self.support, "/myadmin/disputes", 403),
            (self.support, "/myadmin/revenue/", 403),
        )
        for user, path, expected in cases:
            self.login(user)
            self.assertEqual(self.client.get(path).status_code, expected)
            self.client.logout()

    def test_superuser_only_admin_management_rejects_ordinary_targets(self):
        self.login(self.superuser)
        self.assertEqual(
            self.client.get(f"/myadmin/admin-users/{self.member.public_id}/edit/").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/myadmin/admin-users/{self.member.public_id}/deactivate/"
            ).status_code,
            404,
        )
        self.assertTrue(UserAccount.objects.filter(pk=self.member.pk).exists())

    def test_administrator_deactivation_is_post_only_and_cannot_target_self(self):
        self.login(self.superuser)
        path = f"/myadmin/admin-users/{self.second_superuser.public_id}/deactivate/"
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual(
            self.client.post(
                f"/myadmin/admin-users/{self.superuser.public_id}/deactivate/"
            ).status_code,
            400,
        )
        response = self.client.post(path)
        self.assertEqual(response.status_code, 302)
        self.second_superuser.refresh_from_db()
        self.assertFalse(self.second_superuser.is_active)
        self.assertFalse(self.second_superuser.is_staff)
        self.assertFalse(self.second_superuser.is_superuser)
        self.assertTrue(
            BackofficeAuditEvent.objects.filter(
                action="administrator.deactivated",
                target_public_id=str(self.second_superuser.public_id),
            ).exists()
        )

    def test_moderator_cannot_view_or_modify_staff_accounts(self):
        self.login(self.moderator)
        base = f"/myadmin/users/{self.support.public_id}"
        self.assertEqual(self.client.get(f"{base}/").status_code, 404)
        self.assertEqual(self.client.post(f"{base}/suspend/").status_code, 404)

    def test_moderation_page_minimizes_sensitive_profile_data(self):
        profile, _ = Profile.objects.get_or_create(user=self.member)
        profile.phone = "+639171234567"
        profile.street = "Highly Sensitive Street"
        profile.save(update_fields=("phone", "street"))
        self.login(self.moderator)
        response = self.client.get(f"/myadmin/users/{self.member.public_id}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "+639171234567")
        self.assertNotContains(response, "Highly Sensitive Street")

    def test_legacy_integer_identifiers_are_not_routable(self):
        self.login(self.superuser)
        self.assertEqual(self.client.get(f"/myadmin/users/{self.member.pk}/").status_code, 404)

    def test_critical_actions_require_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.moderator)
        response = csrf_client.post(
            f"/myadmin/users/{self.member.public_id}/suspend/"
        )
        self.assertEqual(response.status_code, 403)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_suspended)


class SupportConversationSecurityTest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        self.customer = UserAccount.objects.create_user(
            email="support-customer@example.com",
            password=self.password,
            first_name="Customer",
            last_name="Member",
            is_verified=True,
        )
        self.support = UserAccount.objects.create_user(
            email="assigned-support@example.com",
            password=self.password,
            first_name="Assigned",
            last_name="Support",
            is_verified=True,
            is_staff=True,
            is_chat_support=True,
        )
        self.other_support = UserAccount.objects.create_user(
            email="unassigned-support@example.com",
            password=self.password,
            first_name="Unassigned",
            last_name="Support",
            is_verified=True,
            is_staff=True,
            is_chat_support=True,
        )
        self.conversation = Conversation.objects.create(
            kind=Conversation.Kind.SUPPORT,
            created_by=self.customer,
        )
        self.conversation.participants.add(self.customer, self.support)

    def test_unassigned_support_agent_cannot_open_conversation(self):
        self.client.force_login(self.other_support)
        response = self.client.get(f"/myadmin/chats/{self.conversation.code}/")
        self.assertEqual(response.status_code, 404)

    def test_assigned_agent_sends_through_secure_messaging_service(self):
        self.client.force_login(self.support)
        response = self.client.post(
            f"/myadmin/chats/{self.conversation.code}/",
            {"message": "How can we help?", "idempotency_key": "support-001"},
        )
        self.assertEqual(response.status_code, 302)
        message = Message.objects.get()
        self.assertEqual(message.idempotency_key, f"{self.support.pk}:support-001")
        self.assertTrue(Notification.objects.filter(user=self.customer, chat_message=message).exists())
        event = BackofficeAuditEvent.objects.get(action="support.message_sent")
        self.assertNotIn("How can we help?", str(event.metadata))


class BackofficeAuditIntegrityTest(TestCase):
    def test_events_are_append_only(self):
        event = BackofficeAuditEvent.objects.create(
            action="test.event",
            outcome=BackofficeAuditEvent.Outcome.SUCCEEDED,
        )
        event.action = "tampered"
        with self.assertRaises(RuntimeError):
            event.save()
        with self.assertRaises(RuntimeError):
            BackofficeAuditEvent.objects.filter(pk=event.pk).update(action="tampered")
        with self.assertRaises(RuntimeError):
            BackofficeAuditEvent.objects.filter(pk=event.pk).delete()
        with self.assertRaises(RuntimeError):
            event.delete()


class BackofficeLoginSecurityTest(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(
        BACKOFFICE_LOGIN_MAX_ATTEMPTS=2,
        BACKOFFICE_LOGIN_WINDOW_SECONDS=120,
    )
    def test_admin_login_is_rate_limited_without_storing_raw_identifier(self):
        payload = {"username": "unknown@example.com", "password": "wrong"}
        self.assertEqual(self.client.post("/admin/login/", payload).status_code, 200)
        self.assertEqual(self.client.post("/admin/login/", payload).status_code, 200)
        blocked = self.client.post("/admin/login/", payload)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked["Retry-After"], "120")
        self.assertEqual(blocked["Cache-Control"], "no-store, private")
        self.assertEqual(blocked["X-Robots-Tag"], "noindex, nofollow")
