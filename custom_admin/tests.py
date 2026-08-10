from django.test import TestCase

from users.models import UserAccount


class CustomAdminAuthorizationTest(TestCase):
    def setUp(self):
        self.password = "StrongPassword!123"
        self.member = UserAccount.objects.create_user(
            email="member-admin-test@example.com",
            password=self.password,
            first_name="Regular",
            last_name="Member",
        )
        self.staff = UserAccount.objects.create_superuser(
            email="staff-admin-test@example.com",
            password=self.password,
            first_name="Staff",
            last_name="Member",
        )
        self.moderator = UserAccount.objects.create_user(
            email="moderator-admin-test@example.com",
            password=self.password,
            first_name="Safety",
            last_name="Moderator",
            role=UserAccount.Role.MODERATOR,
            is_staff=True,
        )

    def test_anonymous_and_non_staff_users_cannot_open_custom_admin(self):
        anonymous = self.client.get("/myadmin/admin-dashboard")
        self.assertEqual(anonymous.status_code, 302)

        self.client.force_login(self.member)
        non_staff = self.client.get("/myadmin/admin-dashboard")
        self.assertEqual(non_staff.status_code, 302)

    def test_staff_user_can_open_custom_admin(self):
        self.client.force_login(self.staff)
        response = self.client.get("/myadmin/admin-dashboard")
        self.assertEqual(response.status_code, 200)

    def test_destructive_admin_action_rejects_get(self):
        self.client.force_login(self.staff)
        response = self.client.get(f"/myadmin/delete_admin/{self.member.pk}/")
        self.assertEqual(response.status_code, 405)
        self.assertTrue(UserAccount.objects.filter(pk=self.member.pk).exists())

    def test_admin_cannot_delete_own_account(self):
        self.client.force_login(self.staff)
        response = self.client.post(f"/myadmin/delete_admin/{self.staff.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertTrue(UserAccount.objects.filter(pk=self.staff.pk).exists())

    def test_moderator_cannot_manage_superusers_or_view_revenue(self):
        self.client.force_login(self.moderator)

        for path in (
            "/myadmin/admin_users/",
            "/myadmin/create_admin/",
            "/myadmin/revenue/",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)

        response = self.client.post(f"/myadmin/delete_admin/{self.staff.pk}/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(UserAccount.objects.filter(pk=self.staff.pk).exists())

# Create your tests here.
