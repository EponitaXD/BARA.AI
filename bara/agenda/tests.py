from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Event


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
        self.assertRedirects(response, reverse("index"))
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

    def test_login_success_redirects_to_agenda(self):
        response = self.client.post(
            reverse("login"),
            {"username": "carol", "password": "S0me-str0ng-pass!"},
        )
        self.assertRedirects(response, reverse("index"))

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


class WeekViewTests(TestCase):
    # 2026-12-14 is a Monday, so its week runs Sun Dec 13 - Sat Dec 19.
    def setUp(self):
        self.user = User.objects.create_user(
            "frank", "frank@example.com", "S0me-str0ng-pass!"
        )
        self.other = User.objects.create_user(
            "gina", "gina@example.com", "S0me-str0ng-pass!"
        )
        self.client.force_login(self.user)

    def week_url(self, year, month, day):
        return reverse("agenda_week", args=[year, month, day])

    def make_event(self, user, day, description):
        return Event.objects.create(
            user=user,
            date=day,
            start_time=time(9, 0),
            end_time=time(10, 0),
            description=description,
        )

    def test_agenda_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("index"))
        self.assertRedirects(
            response, f"{reverse('login')}?next={reverse('index')}"
        )

    def test_index_shows_current_week(self):
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["days"]), 7)

    def test_week_starts_on_sunday(self):
        response = self.client.get(self.week_url(2026, 12, 16))
        self.assertEqual(response.context["week_start"], date(2026, 12, 13))
        self.assertEqual(response.context["week_end"], date(2026, 12, 19))

    def test_shows_only_own_events_in_week(self):
        self.make_event(self.user, date(2026, 12, 15), "Dentist visit")
        self.make_event(self.user, date(2026, 12, 21), "Next week thing")
        self.make_event(self.other, date(2026, 12, 15), "Secret meeting")

        response = self.client.get(self.week_url(2026, 12, 14))
        self.assertContains(response, "Dentist visit")
        self.assertNotContains(response, "Next week thing")
        self.assertNotContains(response, "Secret meeting")

    def test_previous_and_next_links(self):
        response = self.client.get(self.week_url(2026, 12, 14))
        self.assertEqual(
            response.context["prev_url"], self.week_url(2026, 12, 6)
        )
        self.assertEqual(
            response.context["next_url"], self.week_url(2026, 12, 20)
        )

    def test_invalid_date_returns_404(self):
        response = self.client.get(self.week_url(2026, 2, 30))
        self.assertEqual(response.status_code, 404)


class EventCreateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "henry", "henry@example.com", "S0me-str0ng-pass!"
        )
        self.client.force_login(self.user)

    def valid_data(self, **overrides):
        data = {
            "date": "2026-12-15",
            "start_time": "09:00",
            "end_time": "10:30",
            "description": "Team standup",
        }
        data.update(overrides)
        return data

    def test_create_event_saves_for_logged_in_user(self):
        response = self.client.post(reverse("event_create"), self.valid_data())
        self.assertRedirects(
            response, reverse("agenda_week", args=[2026, 12, 15])
        )
        event = Event.objects.get()
        self.assertEqual(event.user, self.user)
        self.assertEqual(event.description, "Team standup")
        self.assertEqual(event.start_time, time(9, 0))
        self.assertEqual(event.end_time, time(10, 30))

    def test_end_time_must_be_after_start_time(self):
        response = self.client.post(
            reverse("event_create"),
            self.valid_data(start_time="11:00", end_time="10:00"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "End time must be after the start time.")
        self.assertFalse(Event.objects.exists())

    def test_missing_description_is_rejected(self):
        response = self.client.post(
            reverse("event_create"), self.valid_data(description="")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(Event.objects.exists())

    def test_create_requires_login(self):
        self.client.logout()
        response = self.client.post(reverse("event_create"), self.valid_data())
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('event_create')}",
        )
        self.assertFalse(Event.objects.exists())

    def test_create_rejects_get(self):
        response = self.client.get(reverse("event_create"))
        self.assertEqual(response.status_code, 405)
