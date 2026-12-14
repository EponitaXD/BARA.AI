from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class SignUpTests(TestCase):
    def test_signup_page_renders(self):
        response = self.client.get(reverse("signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "BARA")

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "alice",
                "email": "alice@example.com",
                "password1": "S0me-str0ng-pass!",
                "password2": "S0me-str0ng-pass!",
            },
        )
        self.assertRedirects(response, reverse("account"))
        self.assertTrue(User.objects.filter(username="alice").exists())
        self.assertIn("_auth_user_id", self.client.session)

    def test_signup_rejects_duplicate_email(self):
        User.objects.create_user("bob", "bob@example.com", "pass12345!")
        response = self.client.post(
            reverse("signup"),
            {
                "username": "bob2",
                "email": "BOB@example.com",
                "password1": "S0me-str0ng-pass!",
                "password2": "S0me-str0ng-pass!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertFalse(User.objects.filter(username="bob2").exists())


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "carol", "carol@example.com", "S0me-str0ng-pass!"
        )

    def test_login_page_renders(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)

    def test_login_success_redirects_to_account(self):
        response = self.client.post(
            reverse("login"),
            {"username": "carol", "password": "S0me-str0ng-pass!"},
        )
        self.assertRedirects(response, reverse("account"))

    def test_login_failure_shows_error(self):
        response = self.client.post(
            reverse("login"),
            {"username": "carol", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)


class AccountTests(TestCase):
    def test_account_requires_login(self):
        response = self.client.get(reverse("account"))
        self.assertRedirects(
            response, f"{reverse('login')}?next={reverse('account')}"
        )

    def test_account_shows_user_details(self):
        user = User.objects.create_user(
            "dave", "dave@example.com", "S0me-str0ng-pass!"
        )
        self.client.force_login(user)
        response = self.client.get(reverse("account"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "dave")
        self.assertContains(response, "dave@example.com")

    def test_logout_redirects_to_login(self):
        user = User.objects.create_user(
            "erin", "erin@example.com", "S0me-str0ng-pass!"
        )
        self.client.force_login(user)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))
