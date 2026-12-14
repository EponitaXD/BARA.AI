import json
from datetime import date, time
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import chat, views
from .chat import ChatError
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
            title="Event",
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
            "title": "Standup",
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
        self.assertEqual(event.title, "Standup")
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

    def test_missing_title_is_rejected(self):
        response = self.client.post(
            reverse("event_create"), self.valid_data(title="")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(Event.objects.exists())


class EventEditDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "irene", "irene@example.com", "S0me-str0ng-pass!"
        )
        self.other = User.objects.create_user(
            "jack", "jack@example.com", "S0me-str0ng-pass!"
        )
        self.event = Event.objects.create(
            user=self.user,
            title="Planning",
            date=date(2026, 12, 15),
            start_time=time(9, 0),
            end_time=time(10, 0),
            description="Weekly planning",
        )
        self.client.force_login(self.user)

    def update_url(self):
        return reverse("event_update", args=[self.event.pk])

    def delete_url(self):
        return reverse("event_delete", args=[self.event.pk])

    def update_data(self, **overrides):
        data = {
            "title": "Retro",
            "date": "2026-12-22",
            "start_time": "14:00",
            "end_time": "15:00",
            "description": "Sprint retrospective",
        }
        data.update(overrides)
        return data

    def test_update_event(self):
        response = self.client.post(self.update_url(), self.update_data())
        self.assertRedirects(
            response, reverse("agenda_week", args=[2026, 12, 22])
        )
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Retro")
        self.assertEqual(self.event.date, date(2026, 12, 22))
        self.assertEqual(self.event.start_time, time(14, 0))
        self.assertEqual(self.event.end_time, time(15, 0))
        self.assertEqual(self.event.description, "Sprint retrospective")

    def test_update_invalid_reopens_modal_in_edit_mode(self):
        response = self.client.post(
            self.update_url(),
            self.update_data(start_time="16:00", end_time="15:00"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["editing_event"], self.event)
        self.assertTrue(response.context["show_modal"])
        self.assertContains(response, "End time must be after the start time.")
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Planning")

    def test_cannot_update_other_users_event(self):
        self.client.force_login(self.other)
        response = self.client.post(self.update_url(), self.update_data())
        self.assertEqual(response.status_code, 404)
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Planning")

    def test_update_requires_login(self):
        self.client.logout()
        response = self.client.post(self.update_url(), self.update_data())
        self.assertRedirects(
            response, f"{reverse('login')}?next={self.update_url()}"
        )

    def test_update_rejects_get(self):
        response = self.client.get(self.update_url())
        self.assertEqual(response.status_code, 405)

    def test_delete_event(self):
        response = self.client.post(self.delete_url())
        self.assertRedirects(
            response, reverse("agenda_week", args=[2026, 12, 15])
        )
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())

    def test_cannot_delete_other_users_event(self):
        self.client.force_login(self.other)
        response = self.client.post(self.delete_url())
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

    def test_delete_rejects_get(self):
        response = self.client.get(self.delete_url())
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

    def test_delete_requires_login(self):
        self.client.logout()
        response = self.client.post(self.delete_url())
        self.assertRedirects(
            response, f"{reverse('login')}?next={self.delete_url()}"
        )
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())


class ChatViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "kate", "kate@example.com", "S0me-str0ng-pass!"
        )
        self.client.force_login(self.user)
        self.send_url = reverse("chat_send")
        self.clear_url = reverse("chat_clear")

    def send(self, message):
        return self.client.post(
            self.send_url,
            data=json.dumps({"message": message}),
            content_type="application/json",
        )

    def history(self):
        return self.client.session.get(views.CHAT_SESSION_KEY, [])

    def test_endpoints_require_login(self):
        self.client.logout()
        response = self.send("hi")
        self.assertRedirects(
            response, f"{reverse('login')}?next={self.send_url}"
        )
        response = self.client.post(self.clear_url)
        self.assertRedirects(
            response, f"{reverse('login')}?next={self.clear_url}"
        )

    def test_endpoints_reject_get(self):
        self.assertEqual(self.client.get(self.send_url).status_code, 405)
        self.assertEqual(self.client.get(self.clear_url).status_code, 405)

    @mock.patch("agenda.chat.get_reply", return_value="Hello there!")
    def test_send_returns_reply_and_stores_history(self, get_reply):
        response = self.send("Hi Ms. B")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"reply": "Hello there!"})
        self.assertEqual(
            self.history(),
            [
                {"role": "user", "content": "Hi Ms. B"},
                {"role": "assistant", "content": "Hello there!"},
            ],
        )

    @mock.patch("agenda.chat.get_reply", return_value="ok")
    def test_empty_message_is_rejected(self, get_reply):
        self.assertEqual(self.send("").status_code, 400)
        self.assertEqual(self.send("   ").status_code, 400)
        get_reply.assert_not_called()
        self.assertEqual(self.history(), [])

    @mock.patch("agenda.chat.get_reply", return_value="ok")
    def test_too_long_message_is_rejected(self, get_reply):
        response = self.send("x" * (views.CHAT_MAX_MESSAGE_LENGTH + 1))
        self.assertEqual(response.status_code, 400)
        get_reply.assert_not_called()

    @mock.patch("agenda.chat.get_reply", return_value="ok")
    def test_invalid_payloads_are_rejected(self, get_reply):
        response = self.client.post(
            self.send_url, data="not json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            self.send_url,
            data=json.dumps({"message": 123}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            self.send_url,
            data=json.dumps(["list"]),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        get_reply.assert_not_called()

    @mock.patch("agenda.chat.get_reply", return_value="Reply")
    def test_history_is_passed_to_the_model(self, get_reply):
        self.send("first")
        self.send("second")
        sent = get_reply.call_args[0][0]
        self.assertEqual(
            sent,
            [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "Reply"},
                {"role": "user", "content": "second"},
            ],
        )

    @mock.patch("agenda.chat.get_reply", return_value="Reply")
    def test_history_is_capped(self, get_reply):
        session = self.client.session
        session[views.CHAT_SESSION_KEY] = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": str(i)}
            for i in range(30)
        ]
        session.save()

        self.send("latest")
        sent = get_reply.call_args[0][0]
        self.assertEqual(len(sent), views.CHAT_HISTORY_LIMIT)
        self.assertEqual(sent[-1], {"role": "user", "content": "latest"})
        self.assertEqual(len(self.history()), views.CHAT_HISTORY_LIMIT)

    @mock.patch("agenda.chat.get_reply", side_effect=ChatError("Boom"))
    def test_failure_returns_error_and_does_not_store_message(self, get_reply):
        response = self.send("Hello")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"error": "Boom"})
        self.assertEqual(self.history(), [])

    @mock.patch("agenda.chat.get_reply", return_value="Reply")
    def test_clear_empties_history(self, get_reply):
        self.send("Hello")
        self.assertTrue(self.history())
        response = self.client.post(self.clear_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.history(), [])

    def test_agenda_renders_stored_history(self):
        session = self.client.session
        session[views.CHAT_SESSION_KEY] = [
            {"role": "user", "content": "Remember this question"},
            {"role": "assistant", "content": "Remember this answer"},
        ]
        session.save()
        response = self.client.get(reverse("index"))
        self.assertContains(response, "Remember this question")
        self.assertContains(response, "Remember this answer")

    def test_agenda_shows_greeting_without_history(self):
        response = self.client.get(reverse("index"))
        self.assertContains(response, "I&#x27;m Ms. B", count=0)
        self.assertContains(response, "Ms. B")


@override_settings(
    OPENAI_API_KEY="test-key",
    OPENAI_MODEL="test-model",
    OPENAI_BASE_URL="https://example.test/v1/",
    CHAT_TIMEOUT_SECONDS=5,
)
class ChatServiceTests(TestCase):
    history = [{"role": "user", "content": "Hi"}]

    def fake_response(self, payload):
        response = mock.Mock()
        response.json.return_value = payload
        return response

    @override_settings(OPENAI_API_KEY="")
    @mock.patch("agenda.chat.requests.post")
    def test_no_authorization_header_without_key(self, post):
        post.return_value = self.fake_response(
            {"choices": [{"message": {"content": "Hello!"}}]}
        )
        self.assertEqual(chat.get_reply(self.history), "Hello!")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])

    @mock.patch("agenda.chat.requests.post")
    def test_thinking_section_is_stripped(self, post):
        post.return_value = self.fake_response(
            {
                "choices": [
                    {
                        "message": {
                            "content": "<think>\nhmm\n</think>\n\nHi there!"
                        }
                    }
                ]
            }
        )
        self.assertEqual(chat.get_reply(self.history), "Hi there!")

    @mock.patch("agenda.chat.requests.post")
    def test_unclosed_thinking_gives_empty_error(self, post):
        post.return_value = self.fake_response(
            {"choices": [{"message": {"content": "<think>still thinking"}}]}
        )
        with self.assertRaises(ChatError):
            chat.get_reply(self.history)

    @mock.patch(
        "agenda.chat.requests.post", side_effect=requests.ConnectionError
    )
    def test_connection_error_mentions_local_model(self, post):
        with self.assertRaises(ChatError) as ctx:
            chat.get_reply(self.history)
        self.assertIn("not running", str(ctx.exception))

    @mock.patch("agenda.chat.requests.post")
    def test_successful_reply_is_parsed(self, post):
        post.return_value = self.fake_response(
            {"choices": [{"message": {"content": "  Hello!  "}}]}
        )
        self.assertEqual(chat.get_reply(self.history), "Hello!")

        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://example.test/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(kwargs["timeout"], 5)
        self.assertEqual(kwargs["json"]["model"], "test-model")
        self.assertEqual(
            kwargs["json"]["chat_template_kwargs"], {"enable_thinking": False}
        )
        messages = kwargs["json"]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1:], self.history)

    @mock.patch("agenda.chat.requests.post", side_effect=requests.Timeout)
    def test_timeout_raises_chat_error(self, post):
        with self.assertRaises(ChatError):
            chat.get_reply(self.history)

    @mock.patch("agenda.chat.requests.post")
    def test_http_error_raises_chat_error(self, post):
        response = mock.Mock()
        response.raise_for_status.side_effect = requests.HTTPError("401")
        post.return_value = response
        with self.assertRaises(ChatError):
            chat.get_reply(self.history)

    @mock.patch("agenda.chat.requests.post")
    def test_malformed_response_raises_chat_error(self, post):
        post.return_value = self.fake_response({"unexpected": True})
        with self.assertRaises(ChatError):
            chat.get_reply(self.history)

    @mock.patch("agenda.chat.requests.post")
    def test_empty_reply_raises_chat_error(self, post):
        post.return_value = self.fake_response(
            {"choices": [{"message": {"content": "   "}}]}
        )
        with self.assertRaises(ChatError):
            chat.get_reply(self.history)


class RunModelCommandTests(TestCase):
    @override_settings(
        OPENAI_MODEL="Qwen/Qwen3.5-0.8B",
        OPENAI_BASE_URL="http://localhost:9123/v1",
    )
    def test_command_uses_model_and_port_from_settings(self):
        from agenda.management.commands import runmodel

        self.assertEqual(
            runmodel.build_command("transformers"),
            [
                "transformers",
                "serve",
                "Qwen/Qwen3.5-0.8B",
                "--port",
                "9123",
                "--reasoning",
                "off",
            ],
        )

    @override_settings(OPENAI_BASE_URL="http://localhost/v1")
    def test_command_falls_back_to_default_port(self):
        from agenda.management.commands import runmodel

        command = runmodel.build_command()
        self.assertEqual(command[command.index("--port") + 1], "8001")
