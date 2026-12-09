from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice


class StaffTOTPLoginTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser("staff-totp", password="test-password")
        self.device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)
        self.url = reverse("two_factor:login")
        self.client.get(self.url)
        response = self.client.post(self.url, {
            "staff_login_view-current_step": "auth",
            "auth-username": user.username,
            "auth-password": "test-password",
        })
        self.assertContains(response, 'name="token-otp_token"')

    def submit_code(self, code):
        return self.client.post(self.url, {
            "staff_login_view-current_step": "token", "token-otp_token": f"{code:06d}",
        })

    @override_settings(AXES_FAILURE_LIMIT=1)
    def test_rejected_totp_counts_once_and_enforces_the_shared_lockout(self):
        valid = {totp(self.device.bin_key, drift=d) for d in range(-2, 3)}
        invalid = next(n for n in range(6) if n not in valid)
        self.assertEqual(self.submit_code(invalid).status_code, 429)
        self.assertEqual(self.submit_code(totp(self.device.bin_key)).status_code, 429)
        self.device.refresh_from_db()
        self.assertEqual(self.device.throttling_failure_count, 1)
        self.assertEqual(AccessAttempt.objects.get(username="staff-totp").failures_since_start, 1)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)

    def test_valid_totp_grants_access_to_admin(self):
        response = self.submit_code(totp(self.device.bin_key))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertFalse(AccessAttempt.objects.exists())
