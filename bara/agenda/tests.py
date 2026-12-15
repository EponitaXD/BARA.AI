import json
from datetime import date, time, timedelta
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from . import agent, chat, views
from .agent import AgentResult
from .chat import ChatError
from .models import Event


class SignUpRemovedTests(TestCase):
    def test_signup_url_is_gone(self):
        with self.assertRaises(NoReverseMatch):
            reverse("signup")
        self.assertEqual(self.client.get("/agenda/signup/").status_code, 404)

    def test_login_page_has_no_signup_link(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Sign up")
        self.assertNotContains(response, "Create an account")


class AdminAccountManagementTests(TestCase):
    password = "S0me-str0ng-pass!"

    def setUp(self):
        self.admin = User.objects.create_superuser(
            "root", "root@example.com", self.password
        )
        self.regular = User.objects.create_user(
            "sam", "sam@example.com", self.password
        )

    def test_admin_can_create_user_who_can_log_in(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("admin:auth_user_add"),
            {
                "username": "newbie",
                "usable_password": "true",
                "password1": self.password,
                "password2": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="newbie").exists())

        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": "newbie", "password": self.password},
        )
        self.assertRedirects(response, reverse("index"))

    def test_admin_can_delete_user_and_their_events(self):
        Event.objects.create(
            user=self.regular,
            title="Dentist",
            date=date(2026, 12, 22),
            start_time=time(15, 0),
            end_time=time(16, 0),
            description="Check-up",
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("admin:auth_user_delete", args=[self.regular.pk]),
            {"post": "yes"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=self.regular.pk).exists())
        self.assertFalse(Event.objects.exists())

        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": "sam", "password": self.password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_regular_user_cannot_use_the_admin(self):
        self.client.force_login(self.regular)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

        response = self.client.post(
            reverse("admin:auth_user_add"),
            {
                "username": "intruder",
                "usable_password": "true",
                "password1": self.password,
                "password2": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username="intruder").exists())


class HealthCheckTests(TestCase):
    def test_healthz_is_public(self):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")

    def test_healthz_rejects_post(self):
        self.assertEqual(self.client.post(reverse("healthz")).status_code, 405)


class RootRedirectTests(TestCase):
    def test_root_redirects_to_agenda(self):
        response = self.client.get("/")
        self.assertRedirects(
            response, reverse("index"), fetch_redirect_response=False
        )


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

    @mock.patch(
        "agenda.agent.run_agent",
        return_value=AgentResult("Added it.", True),
    )
    def test_send_reports_events_changed(self, run_agent):
        response = self.send("Add dentist tomorrow at 3pm")
        self.assertEqual(
            response.json(), {"reply": "Added it.", "events_changed": True}
        )
        self.assertEqual(run_agent.call_args[0][0], self.user)

    @mock.patch(
        "agenda.agent.run_agent",
        return_value=AgentResult("Hello there!", False),
    )
    def test_send_returns_reply_and_stores_history(self, run_agent):
        response = self.send("Hi Ms. B")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"reply": "Hello there!", "events_changed": False},
        )
        self.assertEqual(
            self.history(),
            [
                {"role": "user", "content": "Hi Ms. B"},
                {"role": "assistant", "content": "Hello there!"},
            ],
        )

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("ok", False)
    )
    def test_empty_message_is_rejected(self, run_agent):
        self.assertEqual(self.send("").status_code, 400)
        self.assertEqual(self.send("   ").status_code, 400)
        run_agent.assert_not_called()
        self.assertEqual(self.history(), [])

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("ok", False)
    )
    def test_too_long_message_is_rejected(self, run_agent):
        response = self.send("x" * (views.CHAT_MAX_MESSAGE_LENGTH + 1))
        self.assertEqual(response.status_code, 400)
        run_agent.assert_not_called()

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("ok", False)
    )
    def test_invalid_payloads_are_rejected(self, run_agent):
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
        run_agent.assert_not_called()

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("Reply", False)
    )
    def test_history_is_passed_to_the_model(self, run_agent):
        self.send("first")
        self.send("second")
        sent = run_agent.call_args[0][1]
        self.assertEqual(
            sent,
            [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "Reply"},
                {"role": "user", "content": "second"},
            ],
        )

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("Reply", False)
    )
    def test_history_is_capped(self, run_agent):
        session = self.client.session
        session[views.CHAT_SESSION_KEY] = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": str(i)}
            for i in range(30)
        ]
        session.save()

        self.send("latest")
        sent = run_agent.call_args[0][1]
        self.assertEqual(len(sent), views.CHAT_HISTORY_LIMIT)
        self.assertEqual(sent[-1], {"role": "user", "content": "latest"})
        self.assertEqual(len(self.history()), views.CHAT_HISTORY_LIMIT)

    @mock.patch("agenda.agent.run_agent", side_effect=ChatError("Boom"))
    def test_failure_returns_error_and_does_not_store_message(self, run_agent):
        response = self.send("Hello")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"error": "Boom"})
        self.assertEqual(self.history(), [])

    @mock.patch(
        "agenda.agent.run_agent", return_value=AgentResult("Reply", False)
    )
    def test_clear_empties_history(self, run_agent):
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
    CHAT_EXTRA_BODY={"chat_template_kwargs": {"enable_thinking": False}},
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
    def test_connection_error_says_server_is_unreachable(self, post):
        with self.assertRaises(ChatError) as ctx:
            chat.get_reply(self.history)
        self.assertIn("unreachable", str(ctx.exception))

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

    @override_settings(
        CHAT_EXTRA_BODY={},
        CHAT_MAX_TOKENS=77,
        CHAT_MAX_TOKENS_PARAM="max_completion_tokens",
    )
    @mock.patch("agenda.chat.requests.post")
    def test_payload_uses_configured_token_param_and_no_extra_body(self, post):
        post.return_value = self.fake_response(
            {"choices": [{"message": {"content": "Hello!"}}]}
        )
        chat.get_reply(self.history)
        payload = post.call_args.kwargs["json"]
        self.assertNotIn("chat_template_kwargs", payload)
        self.assertNotIn("max_tokens", payload)
        self.assertEqual(payload["max_completion_tokens"], 77)

    @mock.patch("agenda.chat.requests.post")
    def test_bad_request_is_explained(self, post):
        response = mock.Mock(status_code=400, text="unsupported parameter")
        response.raise_for_status.side_effect = requests.HTTPError(
            response=response
        )
        post.return_value = response
        with self.assertRaises(ChatError) as ctx:
            chat.get_reply(self.history)
        self.assertIn("rejected the request", str(ctx.exception))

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


EVENT_ARGS = {
    "title": "Dentist",
    "date": "2026-12-22",
    "start_time": "15:00",
    "end_time": "16:00",
    "description": "Check-up",
}


def native_tool_message(*arguments, name="create_event"):
    """Build an assistant message with native tool calls."""
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"srv_{index}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": (
                        args if isinstance(args, str) else json.dumps(args)
                    ),
                },
            }
            for index, args in enumerate(arguments)
        ],
    }


class CreateEventToolTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "lena", "lena@example.com", "S0me-str0ng-pass!"
        )

    def test_creates_event_for_user(self):
        result = agent.create_event(self.user, dict(EVENT_ARGS))
        self.assertTrue(result["ok"])
        event = Event.objects.get()
        self.assertEqual(event.pk, result["event_id"])
        self.assertEqual(event.user, self.user)
        self.assertEqual(event.title, "Dentist")
        self.assertEqual(event.date, date(2026, 12, 22))
        self.assertEqual(event.start_time, time(15, 0))
        self.assertEqual(event.end_time, time(16, 0))
        self.assertEqual(event.description, "Check-up")

    def test_end_time_defaults_to_one_hour(self):
        args = {k: v for k, v in EVENT_ARGS.items() if k != "end_time"}
        args["start_time"] = "09:30"
        result = agent.create_event(self.user, args)
        self.assertTrue(result["ok"])
        self.assertEqual(Event.objects.get().end_time, time(10, 30))

    def test_description_defaults_to_title(self):
        args = {k: v for k, v in EVENT_ARGS.items() if k != "description"}
        agent.create_event(self.user, args)
        self.assertEqual(Event.objects.get().description, "Dentist")

    def test_default_duration_cannot_pass_midnight(self):
        args = {k: v for k, v in EVENT_ARGS.items() if k != "end_time"}
        args["start_time"] = "23:30"
        result = agent.create_event(self.user, args)
        self.assertFalse(result["ok"])
        self.assertIn("end_time", result["errors"])
        self.assertFalse(Event.objects.exists())

    def test_invalid_arguments_create_nothing(self):
        cases = {
            "end before start": {"end_time": "14:00"},
            "bad date": {"date": "tomorrow"},
            "missing title": {"title": ""},
        }
        for label, overrides in cases.items():
            with self.subTest(label):
                result = agent.create_event(
                    self.user, {**EVENT_ARGS, **overrides}
                )
                self.assertFalse(result["ok"])
                self.assertTrue(result["errors"])
        self.assertFalse(Event.objects.exists())


class AgentLoopTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "mia", "mia@example.com", "S0me-str0ng-pass!"
        )
        self.history = [{"role": "user", "content": "hi"}]

    @mock.patch("agenda.chat.complete", return_value={"content": "Hello!"})
    def test_plain_answer_without_tool_call(self, complete):
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(result, AgentResult("Hello!", False))
        self.assertEqual(complete.call_args.kwargs["tools"], agent.TOOL_SCHEMAS)
        system = complete.call_args[0][0][0]
        self.assertEqual(system["role"], "system")
        self.assertIn(timezone.localdate().isoformat(), system["content"])

    @mock.patch("agenda.chat.complete")
    def test_tool_call_then_final_answer(self, complete):
        complete.side_effect = [
            native_tool_message(EVENT_ARGS),
            {"content": "Added the dentist."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(result.reply, "Added the dentist.")
        self.assertTrue(result.events_changed)
        self.assertEqual(Event.objects.get().user, self.user)
        self.assertEqual(complete.call_count, 2)
        sent = complete.call_args_list[1][0][0]
        tool_messages = [m for m in sent if m["role"] == "tool"]
        self.assertEqual(len(tool_messages), 1)
        self.assertTrue(json.loads(tool_messages[0]["content"])["ok"])

    @mock.patch("agenda.chat.complete")
    def test_multiple_tool_calls_in_one_turn(self, complete):
        complete.side_effect = [
            native_tool_message(
                {**EVENT_ARGS, "date": "2026-12-21", "title": "Gym"},
                {**EVENT_ARGS, "date": "2026-12-23", "title": "Gym"},
            ),
            {"content": "Added both."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(Event.objects.count(), 2)
        self.assertTrue(result.events_changed)
        self.assertEqual(complete.call_count, 2)

    @mock.patch("agenda.chat.complete")
    def test_text_tool_call_json_fallback(self, complete):
        text = "<tool_call>\n{}\n</tool_call>".format(
            json.dumps({"name": "create_event", "arguments": EVENT_ARGS})
        )
        complete.side_effect = [{"content": text}, {"content": "Done."}]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(Event.objects.get().title, "Dentist")
        self.assertEqual(result, AgentResult("Done.", True))

    @mock.patch("agenda.chat.complete")
    def test_text_tool_call_xml_fallback(self, complete):
        text = (
            "<tool_call>\n<function=create_event>\n"
            "<parameter=title>\nDentist\n</parameter>\n"
            "<parameter=date>\n2026-12-22\n</parameter>\n"
            "<parameter=start_time>\n15:00\n</parameter>\n"
            "</function>\n</tool_call>"
        )
        complete.side_effect = [{"content": text}, {"content": "Done."}]
        result = agent.run_agent(self.user, self.history)
        event = Event.objects.get()
        self.assertEqual(event.start_time, time(15, 0))
        self.assertEqual(event.end_time, time(16, 0))
        self.assertTrue(result.events_changed)

    @mock.patch("agenda.chat.complete")
    def test_malformed_arguments_are_reported_to_the_model(self, complete):
        complete.side_effect = [
            native_tool_message("{not json"),
            {"content": "Sorry, I could not add it."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertFalse(Event.objects.exists())
        self.assertEqual(result.events_changed, False)
        sent = complete.call_args_list[1][0][0]
        tool_message = [m for m in sent if m["role"] == "tool"][0]
        self.assertFalse(json.loads(tool_message["content"])["ok"])

    @mock.patch("agenda.chat.complete")
    def test_unknown_tool_is_reported_to_the_model(self, complete):
        complete.side_effect = [
            native_tool_message({}, name="delete_everything"),
            {"content": "I can't do that."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(result.reply, "I can't do that.")
        sent = complete.call_args_list[1][0][0]
        tool_message = [m for m in sent if m["role"] == "tool"][0]
        self.assertIn("Unknown tool", json.loads(tool_message["content"])["error"])

    @override_settings(AGENT_MAX_STEPS=3)
    @mock.patch("agenda.chat.complete")
    def test_step_cap_stops_runaway_loops(self, complete):
        complete.return_value = native_tool_message({}, name="unknown_tool")
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(complete.call_count, 3)
        self.assertIn("couldn't finish", result.reply)
        self.assertFalse(result.events_changed)

    @mock.patch("agenda.chat.complete")
    def test_model_cannot_choose_the_user(self, complete):
        other = User.objects.create_user(
            "nina", "nina@example.com", "S0me-str0ng-pass!"
        )
        complete.side_effect = [
            native_tool_message(
                {**EVENT_ARGS, "user": other.pk, "user_id": other.pk}
            ),
            {"content": "Done."},
        ]
        agent.run_agent(self.user, self.history)
        self.assertEqual(Event.objects.get().user, self.user)

    @mock.patch("agenda.chat.complete")
    def test_failure_after_creating_event_still_reports_it(self, complete):
        complete.side_effect = [
            native_tool_message(EVENT_ARGS),
            ChatError("down"),
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertTrue(result.events_changed)
        self.assertTrue(result.reply.startswith("Done"))
        self.assertIn("Added Dentist", result.reply)

    @mock.patch("agenda.chat.complete", side_effect=ChatError("down"))
    def test_failure_without_events_propagates(self, complete):
        with self.assertRaises(ChatError):
            agent.run_agent(self.user, self.history)


def make_event(user, **overrides):
    values = {
        "user": user,
        "title": "Dentist",
        "date": date(2026, 12, 22),
        "start_time": time(15, 0),
        "end_time": time(16, 0),
        "description": "Check-up",
    }
    values.update(overrides)
    return Event.objects.create(**values)


class AgendaToolTestCase(TestCase):
    """Shared fixtures for the tools that work on existing events."""

    def setUp(self):
        self.user = User.objects.create_user(
            "olga", "olga@example.com", "S0me-str0ng-pass!"
        )
        self.other = User.objects.create_user(
            "paul", "paul@example.com", "S0me-str0ng-pass!"
        )
        patcher = mock.patch.object(
            agent.timezone, "localdate", return_value=date(2026, 12, 14)
        )
        patcher.start()
        self.addCleanup(patcher.stop)


class FindEventsToolTests(AgendaToolTestCase):
    def ids(self, result):
        return [event["event_id"] for event in result["events"]]

    def test_defaults_to_today_onward(self):
        make_event(self.user, date=date(2026, 12, 10))
        today = make_event(self.user, date=date(2026, 12, 14))
        future = make_event(self.user, date=date(2026, 12, 22))
        result = agent.find_events(self.user, {})
        self.assertTrue(result["ok"])
        self.assertEqual(self.ids(result), [today.pk, future.pk])
        self.assertEqual(result["events"][0]["title"], "Dentist")
        self.assertEqual(result["events"][0]["start_time"], "15:00")

    def test_query_matches_title_and_description_case_insensitively(self):
        by_title = make_event(
            self.user, title="Gym session", description="legs"
        )
        by_description = make_event(
            self.user,
            title="Call",
            description="Ask about GYM fees",
            start_time=time(17, 0),
            end_time=time(18, 0),
        )
        make_event(self.user, title="Dentist")
        result = agent.find_events(self.user, {"query": "gym"})
        self.assertEqual(
            set(self.ids(result)), {by_title.pk, by_description.pk}
        )

    def test_exact_date_can_be_in_the_past(self):
        past = make_event(self.user, date=date(2026, 12, 10))
        result = agent.find_events(self.user, {"date": "2026-12-10"})
        self.assertEqual(self.ids(result), [past.pk])

    def test_date_range(self):
        make_event(self.user, date=date(2026, 12, 15))
        middle = make_event(self.user, date=date(2026, 12, 20))
        make_event(self.user, date=date(2026, 12, 30))
        result = agent.find_events(
            self.user, {"date_from": "2026-12-16", "date_to": "2026-12-25"}
        )
        self.assertEqual(self.ids(result), [middle.pk])

    def test_date_to_only_still_starts_today(self):
        make_event(self.user, date=date(2026, 12, 10))
        soon = make_event(self.user, date=date(2026, 12, 15))
        make_event(self.user, date=date(2026, 12, 30))
        result = agent.find_events(self.user, {"date_to": "2026-12-16"})
        self.assertEqual(self.ids(result), [soon.pk])

    def test_only_returns_own_events(self):
        make_event(self.other)
        result = agent.find_events(self.user, {})
        self.assertEqual(result["events"], [])
        self.assertEqual(result["count"], 0)

    def test_results_are_capped(self):
        for _ in range(12):
            make_event(self.user)
        result = agent.find_events(self.user, {})
        self.assertEqual(len(result["events"]), agent.MAX_FIND_RESULTS)
        self.assertTrue(result["truncated"])

    def test_invalid_date_returns_errors(self):
        result = agent.find_events(self.user, {"date": "next friday"})
        self.assertFalse(result["ok"])
        self.assertIn("date", result["errors"])


class DeleteEventToolTests(AgendaToolTestCase):
    def test_deletes_own_event(self):
        event = make_event(self.user)
        result = agent.delete_event(self.user, {"event_id": event.pk})
        self.assertTrue(result["ok"])
        self.assertIn("Dentist", result["summary"])
        self.assertFalse(Event.objects.exists())

    def test_unknown_id_is_not_found(self):
        result = agent.delete_event(self.user, {"event_id": 9999})
        self.assertFalse(result["ok"])
        self.assertIn("No event", result["error"])

    def test_other_users_event_is_not_found_and_kept(self):
        event = make_event(self.other)
        result = agent.delete_event(self.user, {"event_id": event.pk})
        self.assertFalse(result["ok"])
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())

    def test_invalid_id_is_rejected(self):
        event = make_event(self.user)
        for arguments in ({}, {"event_id": "abc"}, {"event_id": True}):
            with self.subTest(arguments=arguments):
                result = agent.delete_event(self.user, arguments)
                self.assertFalse(result["ok"])
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())


class UpdateEventToolTests(AgendaToolTestCase):
    def test_updates_title_only(self):
        event = make_event(self.user)
        result = agent.update_event(
            self.user, {"event_id": event.pk, "title": "Orthodontist"}
        )
        self.assertTrue(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.title, "Orthodontist")
        self.assertEqual(event.description, "Check-up")
        self.assertEqual(event.date, date(2026, 12, 22))
        self.assertEqual(event.start_time, time(15, 0))

    def test_updates_description_only(self):
        event = make_event(self.user)
        agent.update_event(
            self.user, {"event_id": event.pk, "description": "Bring X-rays"}
        )
        event.refresh_from_db()
        self.assertEqual(event.title, "Dentist")
        self.assertEqual(event.description, "Bring X-rays")

    def test_date_and_times_are_ignored(self):
        event = make_event(self.user)
        agent.update_event(
            self.user,
            {
                "event_id": event.pk,
                "title": "New",
                "date": "2030-01-01",
                "start_time": "01:00",
            },
        )
        event.refresh_from_db()
        self.assertEqual(event.date, date(2026, 12, 22))
        self.assertEqual(event.start_time, time(15, 0))

    def test_requires_a_field_to_change(self):
        event = make_event(self.user)
        result = agent.update_event(self.user, {"event_id": event.pk})
        self.assertFalse(result["ok"])

    def test_other_users_event_is_not_changed(self):
        event = make_event(self.other)
        result = agent.update_event(
            self.user, {"event_id": event.pk, "title": "Hacked"}
        )
        self.assertFalse(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.title, "Dentist")

    def test_invalid_title_changes_nothing(self):
        event = make_event(self.user)
        result = agent.update_event(
            self.user, {"event_id": event.pk, "title": "x" * 121}
        )
        self.assertFalse(result["ok"])
        self.assertIn("title", result["errors"])
        event.refresh_from_db()
        self.assertEqual(event.title, "Dentist")


class RescheduleEventToolTests(AgendaToolTestCase):
    def test_date_only_keeps_times(self):
        event = make_event(self.user)
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "date": "2026-12-25"}
        )
        self.assertTrue(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.date, date(2026, 12, 25))
        self.assertEqual(event.start_time, time(15, 0))
        self.assertEqual(event.end_time, time(16, 0))

    def test_start_only_keeps_duration(self):
        event = make_event(self.user, end_time=time(16, 30))
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "start_time": "09:00"}
        )
        self.assertTrue(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.start_time, time(9, 0))
        self.assertEqual(event.end_time, time(10, 30))

    def test_start_only_cannot_pass_midnight(self):
        event = make_event(self.user, end_time=time(17, 0))
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "start_time": "23:00"}
        )
        self.assertFalse(result["ok"])
        self.assertIn("end_time", result["errors"])
        event.refresh_from_db()
        self.assertEqual(event.start_time, time(15, 0))
        self.assertEqual(event.end_time, time(17, 0))

    def test_end_before_start_is_rejected(self):
        event = make_event(self.user)
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "end_time": "14:00"}
        )
        self.assertFalse(result["ok"])
        self.assertIn("end_time", result["errors"])
        event.refresh_from_db()
        self.assertEqual(event.end_time, time(16, 0))

    def test_start_and_end_together(self):
        event = make_event(self.user)
        result = agent.reschedule_event(
            self.user,
            {
                "event_id": event.pk,
                "date": "2026-12-23",
                "start_time": "10:00",
                "end_time": "10:45",
            },
        )
        self.assertTrue(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.date, date(2026, 12, 23))
        self.assertEqual(event.start_time, time(10, 0))
        self.assertEqual(event.end_time, time(10, 45))

    def test_invalid_time_changes_nothing(self):
        event = make_event(self.user)
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "start_time": "3pm"}
        )
        self.assertFalse(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.start_time, time(15, 0))

    def test_requires_something_to_change(self):
        event = make_event(self.user)
        result = agent.reschedule_event(self.user, {"event_id": event.pk})
        self.assertFalse(result["ok"])

    def test_other_users_event_is_not_changed(self):
        event = make_event(self.other)
        result = agent.reschedule_event(
            self.user, {"event_id": event.pk, "date": "2026-12-30"}
        )
        self.assertFalse(result["ok"])
        event.refresh_from_db()
        self.assertEqual(event.date, date(2026, 12, 22))


class AgentManageEventsLoopTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "quinn", "quinn@example.com", "S0me-str0ng-pass!"
        )
        self.other = User.objects.create_user(
            "ruth", "ruth@example.com", "S0me-str0ng-pass!"
        )
        self.history = [{"role": "user", "content": "manage my agenda"}]
        self.day = timezone.localdate() + timedelta(days=7)

    def tool_results(self, complete):
        """Tool results as seen by the last model call."""
        sent = complete.call_args_list[-1][0][0]
        return [
            json.loads(m["content"]) for m in sent if m["role"] == "tool"
        ]

    @mock.patch("agenda.chat.complete")
    def test_find_then_reschedule(self, complete):
        event = make_event(self.user, date=self.day)
        new_day = self.day + timedelta(days=1)
        complete.side_effect = [
            native_tool_message({"query": "dentist"}, name="find_events"),
            native_tool_message(
                {
                    "event_id": event.pk,
                    "date": new_day.isoformat(),
                    "start_time": "16:00",
                },
                name="reschedule_event",
            ),
            {"content": "Moved your dentist appointment."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(result.reply, "Moved your dentist appointment.")
        self.assertTrue(result.events_changed)
        self.assertEqual(complete.call_count, 3)
        event.refresh_from_db()
        self.assertEqual(event.date, new_day)
        self.assertEqual(event.start_time, time(16, 0))
        self.assertEqual(event.end_time, time(17, 0))
        found, moved = self.tool_results(complete)
        self.assertEqual(found["events"][0]["event_id"], event.pk)
        self.assertTrue(moved["ok"])

    @mock.patch("agenda.chat.complete")
    def test_find_with_no_match_does_not_change_events(self, complete):
        make_event(self.user, date=self.day)
        complete.side_effect = [
            native_tool_message({"query": "zzz"}, name="find_events"),
            {"content": "I couldn't find that."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertFalse(result.events_changed)
        self.assertEqual(result.reply, "I couldn't find that.")
        self.assertEqual(self.tool_results(complete)[0]["events"], [])

    @mock.patch("agenda.chat.complete")
    def test_delete_event_through_the_loop(self, complete):
        event = make_event(self.user, date=self.day)
        complete.side_effect = [
            native_tool_message({"event_id": event.pk}, name="delete_event"),
            {"content": "Deleted."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertTrue(result.events_changed)
        self.assertFalse(Event.objects.exists())

    @mock.patch("agenda.chat.complete")
    def test_edit_event_through_the_loop(self, complete):
        event = make_event(self.user, date=self.day)
        complete.side_effect = [
            native_tool_message(
                {"event_id": event.pk, "title": "Orthodontist"},
                name="update_event",
            ),
            {"content": "Renamed."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertTrue(result.events_changed)
        event.refresh_from_db()
        self.assertEqual(event.title, "Orthodontist")

    @mock.patch("agenda.chat.complete")
    def test_duplicate_mutating_call_is_skipped(self, complete):
        complete.side_effect = [
            native_tool_message(EVENT_ARGS, EVENT_ARGS),
            {"content": "Added."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertEqual(Event.objects.count(), 1)
        self.assertTrue(result.events_changed)
        first, second = self.tool_results(complete)
        self.assertNotIn("skipped", first)
        self.assertTrue(second["skipped"])

    @mock.patch("agenda.chat.complete")
    def test_other_users_event_id_is_rejected(self, complete):
        event = make_event(self.other, date=self.day)
        complete.side_effect = [
            native_tool_message({"event_id": event.pk}, name="delete_event"),
            {"content": "I couldn't find that event."},
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertFalse(result.events_changed)
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())
        self.assertFalse(self.tool_results(complete)[0]["ok"])

    @mock.patch("agenda.chat.complete")
    def test_failure_after_delete_still_reports_it(self, complete):
        event = make_event(self.user, date=self.day)
        complete.side_effect = [
            native_tool_message({"event_id": event.pk}, name="delete_event"),
            ChatError("down"),
        ]
        result = agent.run_agent(self.user, self.history)
        self.assertTrue(result.events_changed)
        self.assertTrue(result.reply.startswith("Done: Deleted"))
