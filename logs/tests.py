from django.test import TestCase

from users.models import UserAccount

from .models import TransactionLogs, UserLogs


class OperationalLogIntegrityTest(TestCase):
    def setUp(self):
        self.user = UserAccount.objects.create_user(
            email="log-integrity@example.com",
            password="StrongPassword!123",
            first_name="Log",
            last_name="Owner",
        )

    def test_user_log_is_append_only_and_survives_account_deletion(self):
        event = UserLogs.objects.create(user=self.user, action="TEST")
        event.action = "TAMPERED"
        with self.assertRaises(RuntimeError):
            event.save()
        with self.assertRaises(RuntimeError):
            UserLogs.objects.filter(pk=event.pk).update(action="TAMPERED")
        self.user.delete()
        event.refresh_from_db()
        self.assertIsNone(event.user)
        self.assertIsNotNone(event.public_id)

    def test_transaction_log_is_append_only(self):
        event = TransactionLogs.objects.create(transaction_type="TEST")
        with self.assertRaises(RuntimeError):
            event.delete()
        with self.assertRaises(RuntimeError):
            TransactionLogs.objects.all().delete()
