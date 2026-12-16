<img width="1344" height="756" alt="image" src="https://github.com/user-attachments/assets/cb8a2386-4fd3-4f8e-af12-72db5a1c9325" />

# BARA.AI

**Behavioral Assistant for Routines and Bookings**

BARA.AI is a Django web application with a weekly agenda (Sunday to Saturday)
and a built-in chat assistant called **Ms. B**. Users can manage their events
through the regular UI (modal forms) or simply by talking to Ms. B, which is
backed by any **OpenAI-compatible LLM server**: a local one in development
(by default `Qwen/Qwen3.5-0.8B`) or a hosted API such as OpenAI in
production. Ms. B can create, find, edit, reschedule and delete events
through tool calling.

## Table of contents

1. [Features](#features)
2. [Tech stack](#tech-stack)
3. [Project layout](#project-layout)
4. [Run it locally, step by step](#run-it-locally-step-by-step)
5. [Getting started](#getting-started)
6. [Configuration](#configuration)
7. [Account management](#account-management)
8. [Django architecture in detail](#django-architecture-in-detail)
9. [The LLM agent (Ms. B)](#the-llm-agent-ms-b)
10. [Testing](#testing)
11. [Deployment](#deployment)

## Features

- Log in, log out and an account page. There is no public sign-up: accounts
  are created and deleted by an admin in the Django admin.
- Weekly agenda view (weeks start on Sunday) with previous / next / today
  navigation.
- Create, edit and delete events (title, date, start time, end time,
  description) through a modal form.
- Every user only ever sees and touches their own events.
- Chat panel with Ms. B, an assistant that can manage the agenda using natural
  language ("move my dentist appointment to Friday at 10").
- Chat history kept in the user's session, with a "clear" action.
- Can run fully locally: no cloud API is required for the assistant in
  development. In production it can use a hosted OpenAI-compatible API.

## Tech stack

- **Python / Django 6.1.4**, **PostgreSQL** (via `psycopg` 3).
- **gunicorn**, **WhiteNoise** and **Caddy** (in Docker) for production.
- **requests** for talking to the model server.
- **python-dotenv** for loading settings from a `.env` file.
- **Bootstrap** styling (forms use the `form-control` class, the chat uses
  Bootstrap spinners) plus a small vanilla JavaScript file for the chat panel.
- **Hugging Face `transformers`** (`transformers serve`) and **torch** as the
  default local OpenAI-compatible model server. Any other compatible server
  (vLLM, llama.cpp, Ollama...) works by changing settings only.
- **flake8** for linting.

## Project layout

```
.
├── README.md
├── LICENSE
├── requirements.txt              # Development dependencies (runtime + flake8 + local model)
├── requirements-prod.txt         # Runtime-only dependencies (Docker image)
├── .env.example                  # Template for the local development .env
├── .env.prod.example             # Template for the production .env
├── .env                          # Your real settings (never committed)
├── .gitignore
├── .dockerignore
├── Dockerfile                    # Production image (gunicorn)
├── docker-compose.yml            # Local PostgreSQL for development
├── docker-compose.prod.yml       # Production stack: web + Caddy
├── Caddyfile                     # Caddy reverse proxy / automatic HTTPS
└── bara/
    ├── manage.py                 # Django entry point
    ├── mysite/                   # Django project package (configuration)
    │   ├── __init__.py
    │   ├── settings.py
    │   ├── urls.py
    │   ├── wsgi.py
    │   └── asgi.py
    └── agenda/                   # The single Django app
        ├── __init__.py
        ├── admin.py
        ├── apps.py
        ├── models.py
        ├── forms.py
        ├── views.py
        ├── urls.py
        ├── chat.py               # LLM transport layer
        ├── agent.py              # LLM agent loop + tools
        ├── tests.py
        ├── migrations/
        │   ├── 0001_initial.py
        │   └── 0002_event_title.py
        ├── management/
        │   └── commands/
        │       └── runmodel.py   # `manage.py runmodel`
        ├── static/agenda/
        │   ├── css/style.css     # Application styles
        │   └── js/chat.js        # Chat panel front end
        └── templates/
            ├── agenda/
            │   ├── base.html           # Base layout
            │   ├── week.html           # Weekly agenda page
            │   ├── _chat.html          # Ms. B chat panel (partial)
            │   ├── _form_fields.html   # Shared form fields (partial)
            │   └── account.html        # Account page
            └── registration/
                └── login.html
```

## Run it locally, step by step

This walkthrough takes you from a fresh clone to a working agenda with Ms. B.
All commands are run from the repository root, on Linux or macOS (on Windows
use WSL, or adapt the paths and the `source` line).

### Prerequisites

- **Python 3.12** and `venv`.
- **Docker** with the Compose plugin, used for the local PostgreSQL database.
  Any PostgreSQL 14+ you already have also works: point the `POSTGRES_*`
  variables at it instead (see step 4).
- **Git**.
- Only for Ms. B with a local model: a few GB of free disk space and some
  patience. `torch` and the model weights are large downloads, and a CPU-only
  machine answers slowly. The agenda itself does not need any of this.

### 1. Get the code

```bash
git clone <your-repository-url> BARA.AI
cd BARA.AI
```

### 2. Create a virtual environment and install the dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

This installs Django, PostgreSQL support and flake8, plus `torch` and
`transformers[serving]` for the local model. If you only want the agenda and
will use a hosted model API instead, you can install the lighter
`requirements-prod.txt`.

### 3. Create your `.env` file

```bash
cp .env.example .env
```

The template already contains working local values: debug mode on, database
credentials that match `docker-compose.yml`, and the local model settings. If
you already have a `.env` from an earlier version, don't overwrite it: add the
missing variables by hand (at least `DJANGO_DEBUG=True` and the `POSTGRES_*`
lines), otherwise Django refuses to start with
`Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=True ...)`.

Optional: set `DJANGO_TIME_ZONE` (for example `America/Bogota`) so "today"
and "tomorrow" match your own time zone.

### 4. Start PostgreSQL

```bash
docker compose up -d --wait db
```

`--wait` returns only when the database is ready to accept connections.
Without it, the next step can fail on a fresh start with "Connection
refused". Check that it is healthy with `docker compose ps`.

If you use your own PostgreSQL instead, create the database and user, and put
their details in the `POSTGRES_*` variables in `.env`.

### 5. Create the tables

```bash
python bara/manage.py migrate
```

### 6. Create the admin account

```bash
python bara/manage.py createsuperuser
```

Choose a username and a password. The admin is only used to manage accounts:
there is no public sign-up page.

### 7. Start the web application

```bash
python bara/manage.py runserver
```

Leave this terminal running. The app is now at http://localhost:8000/.

### 8. Create a regular user

1. Open http://localhost:8000/admin/ and log in with the admin account.
2. Go to *Users* → *Add user*, choose a username and password, and save.
3. Log out of the admin (or use a private window).

### 9. Log in and use the agenda

1. Open http://localhost:8000/agenda/ and log in with the regular user.
2. Use the previous / next / today buttons to move between weeks.
3. Create an event with the add button (title, date, start and end time,
   description). Click an existing event to edit or delete it.

### 10. Start the model server for Ms. B (optional)

Open a **second terminal** in the repository root, activate the virtual
environment again, and run:

```bash
source .venv/bin/activate
python bara/manage.py runmodel
```

The first run downloads the model (`Qwen/Qwen3.5-0.8B` by default), which can
take several minutes. Wait until the server reports that it is listening on
port 8001. The agenda keeps working while the model is not running; the chat
just answers with a friendly error.

### 11. Chat with Ms. B

Open the chat panel in the agenda and try messages such as:

- "Add a dentist appointment next Tuesday at 3pm."
- "What do I have this week?"
- "Move my dentist appointment to Friday at 10."
- "Delete my dentist appointment."

When Ms. B changes your events, the page reloads to show them. Small local
models can be slow and make mistakes, so give them a moment and rephrase if
needed. Use *clear* in the chat panel to reset the conversation.

### Using OpenAI instead of a local model (optional)

Instead of running `runmodel`, Ms. B can use the OpenAI API (or any hosted
OpenAI-compatible API). You need an OpenAI API key from a project that has
credit. A ChatGPT subscription is separate from API billing and does not
provide API credit. In `.env`, change **all** of these, not only the key:

```
OPENAI_API_KEY=<your key>
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
# Must be empty: OpenAI rejects the Qwen-only field from .env.example.
CHAT_EXTRA_BODY=
# A hosted API is fast, so a short timeout is enough.
CHAT_TIMEOUT_SECONDS=60
```

Some newer OpenAI models (for example the gpt-5 and o-series) reject
`max_tokens`. For those, also set `CHAT_MAX_TOKENS_PARAM=max_completion_tokens`.

Then **restart `runserver`**: settings are only read at startup. You don't
need `runmodel` in this mode.

Real environment variables take precedence over `.env`. If you ever ran
`export OPENAI_API_KEY=...` in your shell, that old key is used and the one in
`.env` is ignored. Check with `printenv | grep OPENAI_API_KEY` and clear it with
`unset OPENAI_API_KEY`.

To go back to the local model, restore the values from `.env.example` and
start `runmodel` again.

### 12. Run the tests and the linter (optional)

The tests mock the model, so only PostgreSQL has to be running:

```bash
python bara/manage.py test agenda
flake8 bara
```

### 13. Stop everything

Press `Ctrl+C` in the terminals running `runserver` and `runmodel`, then:

```bash
docker compose stop db
```

Your data stays in the Docker volume `pgdata`. To delete the database
completely, run `docker compose down -v`.

### Troubleshooting

| Problem | Cause and fix |
|---------|---------------|
| `ImproperlyConfigured: Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=True ...)` | Your `.env` is missing or has no `DJANGO_DEBUG=True`. Copy `.env.example` (step 3), and run the command from the repository root so the file is found. |
| `required variable POSTGRES_PASSWORD is missing a value` when starting Docker | `.env` has no `POSTGRES_PASSWORD`. Add the `POSTGRES_*` lines from `.env.example`. |
| `connection to server at "127.0.0.1", port 5432 failed: Connection refused` | PostgreSQL is not ready yet or not running. Use `docker compose up -d --wait db` and check `docker compose ps` and `docker compose logs db`. |
| Port 5432 is already in use | Another PostgreSQL is running. Set `POSTGRES_PORT=5433` in `.env` and restart the database container. |
| `password authentication failed` | The `POSTGRES_*` values in `.env` differ from the ones the database volume was created with. Either fix them, or reset with `docker compose down -v` and start again. |
| `permission denied to create database` when running the tests | The database user needs the `CREATEDB` privilege. The Docker setup user already has it. |
| Chat shows "Ms. B's model server is unreachable" | The model server is not running. Start `python bara/manage.py runmodel`, and check that `OPENAI_BASE_URL` points to its port (8001 by default). |
| Chat shows "took too long to answer" | A CPU-only machine can be slow. Wait and retry, or raise `CHAT_TIMEOUT_SECONDS`. |
| Chat shows "rejected the request" | The model server did not accept a request field. Check `CHAT_EXTRA_BODY` in `.env`: keep it for a local Qwen3 server and leave it empty for hosted APIs. Newer OpenAI models may also need `CHAT_MAX_TOKENS_PARAM=max_completion_tokens`. |
| Chat shows "API key was rejected" | The key is wrong, has stray spaces or quotes in `.env`, or a key exported in your shell overrides it (`printenv \| grep OPENAI_API_KEY`, then `unset OPENAI_API_KEY`). Restart `runserver` after changing it. |
| Chat shows "model or endpoint was not found" | `OPENAI_MODEL` is misspelled, or your OpenAI project has no access to that model. Also check that `OPENAI_BASE_URL` ends in `/v1`. |
| Chat shows "rate limited or out of quota" although you have balance | OpenAI also returns this for `insufficient_quota`. Prepaid credit can take a few minutes to apply, and the key's project may have a $0 budget limit. A ChatGPT subscription does not give API credit. The `runserver` log shows the provider's exact message. |
| Chat error appears with a new key but nothing changes | Settings are read at startup: restart `runserver` after editing `.env`. To see what the app is using, run `python bara/manage.py shell -c "from django.conf import settings as s; print(s.OPENAI_BASE_URL, s.OPENAI_MODEL, s.CHAT_EXTRA_BODY, bool(s.OPENAI_API_KEY))"`. |
| `The 'transformers' command was not found` | The virtual environment is not active, or `requirements.txt` was not installed. Activate it and run `pip install -r requirements.txt`. |
| Cannot log in as a new user | Accounts are created in the admin at `/admin/`. Make sure you log in with the regular user at `/agenda/login/`. |

## Getting started

A shorter version of the walkthrough above. Run everything from the
repository root.

1. (Recommended) create and activate a virtual environment, then install the
   pinned dependencies from `requirements.txt`:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   `requirements.txt` includes `requirements-prod.txt` (Django, `requests`,
   `python-dotenv`, `psycopg`, `gunicorn`, `whitenoise`...), plus `flake8` and
   `transformers[serving]` / `torch`, which provide the `transformers serve`
   command used for the local model. Those are large downloads. Only direct
   dependencies are listed and pip resolves the rest. The production Docker
   image installs only `requirements-prod.txt`. Developer tools such as
   `aider-chat` are not listed; install them separately (for example with
   `pipx`).

2. Create your `.env` file from the provided template (see
   [Configuration](#configuration)). It sets `DJANGO_DEBUG=True` and the local
   PostgreSQL credentials, so it is required for local development:

   ```bash
   cp .env.example .env
   ```

   Then start a local PostgreSQL. Docker is the easiest way; the container
   uses the `POSTGRES_*` values from `.env`. `--wait` makes the command
   return only once the database accepts connections (the first start takes a
   few seconds), so the next step doesn't fail with "Connection refused":

   ```bash
   docker compose up -d --wait db
   ```

3. Create the tables, create an admin account and start the web app:

   ```bash
   python bara/manage.py migrate
   python bara/manage.py createsuperuser
   python bara/manage.py runserver
   ```

4. In a **separate terminal**, start the local model server used by Ms. B:

   ```bash
   python bara/manage.py runmodel
   ```

5. Open http://localhost:8000/admin/, log in with the admin account and
   create a regular user (see [Account management](#account-management)).
   Then open http://localhost:8000/agenda/, log in with that user and start
   planning.

The agenda works without the model server; only the chat panel needs it. If
the model server is down, Ms. B answers with a friendly error message.

## Configuration

All settings live in `bara/mysite/settings.py`. Overrides are read from
environment variables, which can be provided through a `.env` file in the
repository root (loaded with `python-dotenv`). `.env.example` is a
ready-to-copy template containing every variable below with its default value.
The real `.env` file must never be committed. Variables already set in the
shell take precedence over `.env`, and settings are only read when the server
starts, so restart `runserver` after changing them.

| Variable                | Default                       | Description                                                         |
|-------------------------|-------------------------------|---------------------------------------------------------------------|
| `OPENAI_API_KEY`        | *(empty)*                     | Optional. Only sent as a `Bearer` token if set (local servers don't need it). |
| `OPENAI_MODEL`          | `Qwen/Qwen3.5-0.8B`           | Model name sent to the server and served by `runmodel`.             |
| `OPENAI_BASE_URL`       | `http://localhost:8001/v1`    | Base URL of the OpenAI-compatible server. `runmodel` takes its port from here. |
| `CHAT_TIMEOUT_SECONDS`  | `600`                         | Timeout per model call (generous because CPU-only machines are slow). |
| `CHAT_MAX_TOKENS`       | `512`                         | `max_tokens` for each model call.                                   |
| `AGENT_MAX_STEPS`       | `6`                           | Maximum number of model calls per chat message in the agent loop.   |
| `CHAT_MAX_TOKENS_PARAM` | `max_tokens`                  | Name of the token-limit field in the request (`max_completion_tokens` for some newer OpenAI models). |
| `CHAT_EXTRA_BODY`       | *(empty)*                     | JSON object merged into every request body, e.g. `{"chat_template_kwargs": {"enable_thinking": false}}` for a local Qwen3 server. Leave empty for hosted APIs, which reject unknown fields. |

Other relevant settings: `USE_TZ = True`,
`LOGIN_URL = 'login'`, `LOGIN_REDIRECT_URL = 'index'`,
`LOGOUT_REDIRECT_URL = 'login'`.

Django and database variables:

| Variable                 | Default       | Description                                                         |
|--------------------------|---------------|---------------------------------------------------------------------|
| `DJANGO_DEBUG`           | `False`       | Set to `True` for local development (`.env.example` does this).     |
| `DJANGO_SECRET_KEY`      | *(none)*      | Required when `DJANGO_DEBUG` is off; the app refuses to start without it. |
| `DJANGO_ALLOWED_HOSTS`   | *(empty)*     | Comma-separated hostnames. `localhost` and `127.0.0.1` are always allowed. |
| `CSRF_TRUSTED_ORIGINS`   | *(empty)*     | Comma-separated origins, e.g. `https://example.com`.                |
| `DJANGO_SECURE`          | `False`       | Behind an HTTPS proxy: HTTPS redirect, secure cookies, HSTS. The `/agenda/healthz/` path is exempt from the redirect. |
| `POSTGRES_DB`            | `bara`        | Database name.                                                      |
| `POSTGRES_USER`          | `bara`        | Database user (needs `CREATEDB` to run the tests).                  |
| `POSTGRES_PASSWORD`      | *(empty)*     | Database password.                                                  |
| `POSTGRES_HOST`          | `localhost`   | Database host.                                                      |
| `POSTGRES_PORT`          | `5432`        | Database port.                                                      |
| `POSTGRES_SSLMODE`       | *(unset)*     | e.g. `require` for RDS.                                             |
| `LOG_LEVEL`              | `INFO`        | Log level for application logs (written to stdout).                 |
| `DJANGO_TIME_ZONE`       | `UTC`         | Time zone name (e.g. `America/Bogota`). It decides what "today" means for the week view and for Ms. B's relative dates. |

## Account management

There is no public registration page. Accounts are managed by an admin with
the built-in Django admin at `/admin/`:

- **Create an account:** log in to `/admin/` with a superuser (created with
  `python bara/manage.py createsuperuser`), open *Users* → *Add user*, and
  choose a username and a password.
- **Delete an account:** open the user in *Users* and delete it.
  **Deleting a user also deletes all of their events** (`CASCADE`).
- **Reset a password:** change it from the user's page in the admin. There is
  no self-service password reset.

Regular users (no staff flag) log in at `/agenda/login/` with their username
and password. They cannot access `/admin/`.

## Django architecture in detail

The project follows the standard Django split: a **project package**
(`mysite`) holding configuration and one **app** (`agenda`) holding all the
domain logic.

### `bara/manage.py`

Standard Django command-line utility (`migrate`, `runserver`, `test`, plus the
custom `runmodel` command). It sets `DJANGO_SETTINGS_MODULE` to
`mysite.settings`.

### Project package: `bara/mysite/`

| File          | Description                                                                                       |
|---------------|---------------------------------------------------------------------------------------------------|
| `settings.py` | Installed apps (`agenda` plus the Django contrib apps), middleware (plus WhiteNoise when `DEBUG` is off), template engine (app directories), PostgreSQL database, static files, HTTPS / security options, logging, password validators, auth redirects, the `MAILERS` email backend (console when `DEBUG` is on, dummy otherwise, since the app sends no email) and the Ms. B / LLM settings. Everything environment-specific is read from environment variables; `.env` is loaded from the repository root. |
| `urls.py`     | Root URL configuration (`ROOT_URLCONF = 'mysite.urls'`); redirects `/` to the agenda, mounts the `agenda` app under `/agenda/` and the Django admin under `/admin/`. |
| `wsgi.py`     | WSGI entry point (`WSGI_APPLICATION = 'mysite.wsgi.application'`).                                |
| `asgi.py`     | ASGI entry point.                                                                                 |

### App: `bara/agenda/`

#### Data model: `models.py`

`Event` is the only model:

| Field         | Type                               | Notes                                          |
|---------------|------------------------------------|------------------------------------------------|
| `user`        | `ForeignKey(AUTH_USER_MODEL)`      | `CASCADE`, `related_name="events"`             |
| `title`       | `CharField(max_length=120)`        | Added in migration `0002_event_title`          |
| `date`        | `DateField`                        |                                                |
| `start_time`  | `TimeField`                        |                                                |
| `end_time`    | `TimeField`                        |                                                |
| `description` | `TextField`                        | Required in forms                              |

`Meta` orders events by `date, start_time, end_time` and adds an index on
`(user, date)`, which matches the main query (a user's events in a week).
`__str__` renders `Title (date HH:MM-HH:MM)`.

#### Migrations: `migrations/`

- `0001_initial.py`: creates the `Event` table and the `(user, date)` index.
- `0002_event_title.py`: adds the `title` field. Existing rows get the value
  `"Untitled"` (the default is only used for the migration).

#### Forms: `forms.py`

- `BootstrapFormMixin`: adds the Bootstrap `form-control` CSS class to every
  field widget.
- `LoginForm`: `AuthenticationForm` with Bootstrap styling.
- `EventForm`: `ModelForm` for `Event` with the fields `title`, `date`,
  `start_time`, `end_time`, `description`, using HTML5 `date` / `time` inputs.
  Its `clean()` makes sure the end time is after the start time ("End time
  must be after the start time.").

`EventForm` is the single source of validation for events: it is used by the
HTML views **and** by the LLM tools (see below), so the assistant can never
store data the UI would reject.

#### Views: `views.py`

| View            | Method(s)   | Description                                                                 |
|-----------------|-------------|-----------------------------------------------------------------------------|
| `agenda_week`   | GET         | Renders the week containing the given date (or today). Invalid dates, or dates that overflow when computing neighbouring weeks, return 404. |
| `event_create`  | POST        | Validates `EventForm`, saves the event for `request.user` and redirects to that event's week. On errors it re-renders the week with the modal open. |
| `event_update`  | POST        | Same, for an existing event of the current user (`get_object_or_404` with `user=request.user`). Re-opens the modal in *edit mode* on errors. |
| `event_delete`  | POST        | Deletes one of the user's events and redirects to its week.                |
| `chat_send`     | POST (JSON) | Chat endpoint: validates the message, runs the agent, stores history and returns JSON. |
| `chat_clear`    | POST        | Clears the chat history stored in the session.                             |
| `account`       | GET         | Account details page.                                                      |
| `healthz`       | GET / HEAD  | Public liveness check returning `ok`. Does not touch the database.         |

Helpers:

- `_week_start(day)`: returns the **Sunday** that starts the week of `day`
  (`day - ((weekday + 1) % 7)` days).
- `_week_url(day)`: reverse of the `agenda_week` route for a date.
- `_render_week(...)`: shared renderer used by the week, create and update
  views. It loads the user's events for the week, groups them by day, builds
  the 7 day cells (flagging today), computes previous / next / today links,
  chooses the default date for the "new event" form (today if it is inside the
  displayed week, otherwise the first day of the week), and passes the chat
  history from the session to the template. Template context: `week_start`,
  `week_end`, `days`, `prev_url`, `next_url`, `today_url`, `default_date`,
  `form`, `show_modal`, `editing_event`, `chat_history`, `chat_max_length`.

All views require login (`@login_required`), and all mutating views are
restricted to POST (`@require_POST`).

Constants: `CHAT_SESSION_KEY = "chat_history"`, `CHAT_HISTORY_LIMIT = 20`,
`CHAT_MAX_MESSAGE_LENGTH = 2000`.

#### URLs: `urls.py`

These paths are relative to the `/agenda/` prefix set in `mysite/urls.py`
(for example, the agenda is at `/agenda/`).

| Path                                   | View / name                         |
|----------------------------------------|-------------------------------------|
| `/`                                    | `agenda_week` (`index`)             |
| `/week/<year>/<month>/<day>/`          | `agenda_week` (`agenda_week`)       |
| `/events/new/`                         | `event_create`                      |
| `/events/<pk>/edit/`                   | `event_update`                      |
| `/events/<pk>/delete/`                 | `event_delete`                      |
| `/chat/send/`                          | `chat_send`                         |
| `/chat/clear/`                         | `chat_clear`                        |
| `/login/`                              | Django `LoginView` with `LoginForm`, redirecting authenticated users |
| `/logout/`                             | Django `LogoutView` (POST)          |
| `/account/`                            | `account`                           |
| `/healthz/`                            | `healthz` (no login required)       |

#### Templates

| Template                              | Purpose                                                    |
|---------------------------------------|------------------------------------------------------------|
| `agenda/base.html`                    | Base layout shared by the pages.                           |
| `agenda/week.html`                    | The weekly agenda, the event modal (create / edit / delete) and the Ms. B chat panel. |
| `agenda/_chat.html`                   | Chat panel partial (included by the week page).            |
| `agenda/_form_fields.html`            | Reusable form-field rendering partial.                     |
| `agenda/account.html`                 | Account page.                                              |
| `registration/login.html`             | Login page.                                                |

#### Static files

- `static/agenda/css/style.css`: application styles.
- `static/agenda/js/chat.js`: front end of the chat panel. It looks up the
  elements `agendaLayout`, `chatPanel`, `chatToggle`, `chatClose`,
  `chatClear`, `chatMessages`, `chatForm`, `chatInput` and `chatSend`, and
  reads the send URL, clear URL, CSRF token (`data-send-url`,
  `data-clear-url`, `data-csrf` on the panel) and greeting
  (`data-greeting` on the message list) from the markup. It:
  - opens / closes the panel and remembers that choice in `localStorage`
    (separately for wide and small screens; the panel is open by default on
    screens of at least 992px),
  - appends user and assistant bubbles, shows a spinner while Ms. B is
    thinking, shows errors in the bubble, disables the controls while a
    request is in flight, and scrolls to the latest message,
  - sends on Enter (Shift+Enter inserts a new line),
  - **reloads the page when the response has `events_changed: true`**, so the
    agenda shows the new state,
  - calls the clear endpoint and restores the greeting on "clear".

#### Admin and app config

- `admin.py`: registers `Event` with `EventAdmin` (list columns: title, date,
  start, end, user; filter by date; search by title, description and
  username).
- `apps.py`: `AgendaConfig`.

#### Chat transport: `chat.py`

Everything provider-specific lives here (see the next section).

#### Agent: `agent.py`

The tool-calling loop and the agenda tools (see the next section).

#### Management command: `management/commands/runmodel.py`

`python bara/manage.py runmodel` serves the configured chat model
(`OPENAI_MODEL`) through a local OpenAI-compatible server. It builds and
`exec`s this command:

```
transformers serve <OPENAI_MODEL> --port <port> --reasoning off
```

The port is taken from `OPENAI_BASE_URL` (falling back to `8001` when the URL
has none). If the `transformers` executable is not on the `PATH`, the command
fails with a hint to run `pip install -r requirements.txt`. Run it in a
separate terminal.

## The LLM agent (Ms. B)

The assistant is implemented as a small, self-contained **tool-calling agent**
without any agent framework. It is split into two layers:

```
 Browser (chat.js)
      │  POST /chat/send/  {"message": "..."}
      ▼
 views.chat_send ── validates input, loads history from the session
      │
      ▼
 agent.run_agent(user, history)      ← the loop, the tools, the safety rules
      │
      ▼
 chat.complete(messages, tools)      ← one HTTP call to /chat/completions
      │
      ▼
 Local OpenAI-compatible server (transformers serve / vLLM / ...)
```

### 1. Transport layer: `chat.py`

- `complete(messages, tools=None)` sends one request to
  `{OPENAI_BASE_URL}/chat/completions` and returns the assistant **message
  dict** (which may contain `content` and/or `tool_calls`).
  - The `Authorization` header is only added if `OPENAI_API_KEY` is set.
  - The payload includes `model`, `messages`, the token limit (field name set
    by `CHAT_MAX_TOKENS_PARAM`), optional `tools`, and anything in
    `CHAT_EXTRA_BODY`. For a local Qwen3 server, `CHAT_EXTRA_BODY` carries
    `chat_template_kwargs: {"enable_thinking": false}` to turn off the
    reasoning phase; hosted APIs such as OpenAI need it empty.
  - All failures are translated into `ChatError` with a **user-safe** message
    (timeout, 400 rejected request, 401/403 bad key, 429 rate limit, 404 model
    not found, other HTTP errors, connection failures = "model server is
    unreachable", malformed payloads). Technical details go to the logs, not
    to the user.
- `strip_thinking(text)` removes `<think>...</think>` sections, including the
  case where only the closing tag is present or the block is never closed.
- `get_reply(history)` is a plain, tool-less completion with a minimal system
  prompt. The web app uses the agent instead; this helper is a simple
  fallback.

### 2. The agent: `agent.py`

#### Tools

The model is given five tools as OpenAI-style JSON schemas (`TOOL_SCHEMAS`),
and each one maps to a Python function in the `TOOLS` registry:

| Tool               | Arguments                                                        | What it does |
|--------------------|------------------------------------------------------------------|--------------|
| `create_event`     | `title`, `date`, `start_time` (required); `end_time`, `description` (optional) | Creates an event. If `end_time` is missing the event lasts **one hour** (refused if it would pass midnight, so the model asks the user). `description` defaults to the title. |
| `find_events`      | `query`, `date`, `date_from`, `date_to` (all optional)           | Searches the user's events (case-insensitive match on title and description). Without date filters it returns events **from today onward**. Returns at most 10 events plus a `truncated` flag, each with its `event_id`. |
| `delete_event`     | `event_id`                                                       | Deletes one event. |
| `update_event`     | `event_id`, `title` and/or `description`                         | Changes only the given text fields. Date and times are deliberately **not** editable here. |
| `reschedule_event` | `event_id`, `date`, `start_time`, `end_time` (any combination)   | Moves an event. If only `start_time` is given the event **keeps its duration** (refused if that would run past midnight). |

Design rules shared by the tools:

- **The model never chooses the user.** Every tool receives the authenticated
  `user` from the view, and event lookups are always filtered by that user.
  An `event_id` belonging to somebody else is reported exactly like a
  non-existent id.
- **Validation reuses `EventForm`.** `create_event` and, through
  `_apply_update` (which merges the changes over the event's current data),
  `update_event` and `reschedule_event` run through the same form as the UI,
  so the end-after-start rule and field formats are enforced identically.
- **Errors are data, not exceptions.** Tools return `{"ok": False, "error"}`
  or `{"ok": False, "errors": {field: [...]}}`. These are fed back to the
  model so it can fix its arguments or ask the user. Unexpected exceptions are
  logged and turned into a generic "tool failed" result.
- **The model must look before it acts.** The system prompt (and the
  `find_events` description) tell it to call `find_events` before deleting,
  updating or rescheduling, never to invent an `event_id`, to ask the user
  when several events match, and to delete only when exactly one matched and
  the user clearly asked for it.

#### System prompt

`_system_prompt()` is built on every request. It introduces Ms. B, includes
**today's date and weekday** (so relative dates like "next Tuesday" can be
converted to `YYYY-MM-DD`), explains the tools and the conventions (24-hour
`HH:MM`, default one-hour duration, ask instead of guessing when date or start
time is missing) and forbids claiming an action was done unless a tool
reported success.

#### The loop: `run_agent(user, history)`

```
messages = [system prompt] + history
for step in range(AGENT_MAX_STEPS):
    message = chat.complete(messages, tools=TOOL_SCHEMAS)
    content = strip_thinking(message.content)
    calls, text = _extract(message, content, step)

    if no calls:
        return the text as the final answer
    append the assistant message (with its tool_calls) to messages
    for each call:
        run the tool (or skip it if it is an exact duplicate action)
        append a {"role": "tool", ...} message with the JSON result
return a summary of what was done (step cap reached)
```

Details:

1. **History in, answer out.** The view passes the last 20 messages of the
   conversation. The agent returns an `AgentResult(reply, events_changed)`.
   `events_changed` is `True` when at least one create / delete / update /
   reschedule succeeded, so the front end knows the agenda changed and
   reloads.
2. **Tool call extraction (`_extract`).** Native OpenAI `tool_calls` are used
   first. Because small local models and some servers return tool calls as
   plain text, there is a **fallback parser** for `<tool_call>...</tool_call>`
   blocks containing either JSON (`{"name": ..., "arguments": ...}`) or the
   Qwen XML style (`<function=name><parameter=key>value</parameter></function>`).
   Tool-call markup is stripped from the visible text, including unclosed
   blocks. At most 10 tool calls are executed per step.
3. **Malformed calls don't crash anything.** Invalid JSON arguments, unparsable
   blocks and unknown tool names produce an error result that is sent back to
   the model so it can retry.
4. **Duplicate protection.** For mutating tools, a `(tool name, canonical JSON
   arguments)` key is remembered once it succeeded. If a looping model repeats
   the exact same action, the call is answered with `skipped: true` and a note
   instead of being executed again (no double-created or double-deleted
   events).
5. **Step cap.** `AGENT_MAX_STEPS` (default 6) bounds the number of model
   calls per user message. When the cap is reached the agent returns a summary
   such as `Done: Added Dentist on Tuesday 2026-12-22 from 15:00 to 16:00.`
   or, if nothing was done, "I couldn't finish that. Please try rephrasing
   your request."
6. **Partial failures are still reported.** If the model server fails (or
   returns an empty answer) *after* some actions already succeeded, the agent
   returns the summary of those actions with `events_changed=True` rather than
   an error, so the user knows what really happened. If nothing was done, the
   `ChatError` propagates.

#### The HTTP endpoint: `views.chat_send`

1. Parses the JSON body and validates the message: must be a string, not
   empty, and at most 2000 characters (otherwise HTTP 400 with a message).
2. Loads the history from the session, appends the new user message and keeps
   the last 20 entries.
3. Calls `agent.run_agent(request.user, candidate)`. A `ChatError` becomes an
   HTTP 502 JSON error, and **the user message is not stored** in that case.
4. On success, stores only the **user message and the final assistant reply**
   in the session (tool calls and tool results are not persisted), capped at
   20 entries, and returns `{"reply": ..., "events_changed": ...}`.

`chat_clear` simply removes the history from the session.

### Adding a new tool

1. Write `my_tool(user, arguments)` in `agent.py`. Return a dict with an `ok`
   key and either result data or `error` / `errors`. Always scope queries by
   `user`.
2. Define its JSON schema (with the `_tool(...)` helper) and add it to
   `TOOL_SCHEMAS`.
3. Register it in `TOOLS`. If it changes the agenda, also add it to
   `ACTION_LABELS` (and return a `summary`) so it is de-duplicated and counted
   in `events_changed`.
4. Mention it in `_system_prompt()` and add tests with `chat.complete` mocked.

## Testing

`bara/agenda/tests.py` mocks every model call, so the model server does not
need to be running. PostgreSQL does need to be running (`docker compose up -d
--wait db`), and the database user needs the `CREATEDB` privilege because Django
creates a separate test database:

```bash
python bara/manage.py test agenda
```

Test classes:

| Class                         | Covers                                                          |
|-------------------------------|-----------------------------------------------------------------|
| `SignUpRemovedTests`          | Sign-up route is gone (404, no reverse), no sign-up link on the login page. |
| `AdminAccountManagementTests` | Admin can create users (who can then log in) and delete users (their events are deleted too); regular users cannot use the admin. |
| `HealthCheckTests`            | `/agenda/healthz/` is public, GET / HEAD only.                  |
| `RootRedirectTests`           | `/` redirects to the agenda.                                    |
| `LoginTests`                  | Login page, success redirect, failure errors.                   |
| `AccountTests`                | Login required, account details, logout.                        |
| `WeekViewTests`               | Login required, Sunday week start, per-user events, prev / next links, invalid dates. |
| `EventCreateTests`            | Creating events, validation (end after start, title, description), login and POST-only. |
| `EventEditDeleteTests`        | Updating and deleting, modal re-opened in edit mode, other users' events return 404, login and POST-only. |
| `ChatViewTests`               | Chat endpoints: login, POST-only, payload validation, history storage / cap / clear, error handling. |
| `ChatServiceTests`            | `chat.py`: request payload and headers, thinking-tag stripping, timeout, HTTP and malformed-response errors. |
| `RunModelCommandTests`        | `runmodel` command line (model and port from settings).         |
| `CreateEventToolTests`        | `create_event`: defaults, midnight rule, invalid arguments.     |
| `AgentLoopTests`              | The loop: plain answers, native and text tool calls (JSON and XML), malformed / unknown calls, step cap, user isolation, partial failures. |
| `FindEventsToolTests`         | `find_events`: date defaults, query, ranges, user scoping, result cap. |
| `DeleteEventToolTests`        | `delete_event`: own vs. other users' events, invalid ids.       |
| `UpdateEventToolTests`        | `update_event`: text-only changes, validation, user scoping.    |
| `RescheduleEventToolTests`    | `reschedule_event`: duration kept, midnight rule, validation, user scoping. |
| `AgentManageEventsLoopTests`  | End-to-end loops: find then reschedule, delete, edit, duplicate-call skipping, cross-user ids. |

Lint with:

```bash
flake8 bara
```

## Deployment

The repository is ready to run as containers on a single Linux host (for
example an EC2 instance), with an external PostgreSQL (for example RDS) and a
hosted OpenAI-compatible API for Ms. B:

```
Browser ──HTTPS──► Caddy (automatic Let's Encrypt) ──► gunicorn (Django + WhiteNoise)
                                                          │
                                  ┌───────────────────────┴───────────────┐
                                  ▼                                       ▼
                          PostgreSQL (RDS)                      OpenAI API (HTTPS)
```

This section only covers the application side. Creating the cloud resources
(instance, database, security groups, IP address) is up to you.

| File                       | Purpose                                                        |
|----------------------------|----------------------------------------------------------------|
| `Dockerfile`               | Builds the app image from `requirements-prod.txt`, runs `collectstatic`, starts gunicorn as a non-root user. |
| `docker-compose.prod.yml`  | Runs `web` (gunicorn, with a health check) and `caddy` (ports 80 / 443). |
| `Caddyfile`                | Reverse proxy and automatic HTTPS for `SITE_ADDRESS`.          |
| `.env.prod.example`        | Template of every production variable.                         |

### Requirements on the server

- Docker with the Compose plugin and git.
- A PostgreSQL database reachable from the server, and its credentials.
- A hostname pointing to the server. Without a domain you can use
  [sslip.io](https://sslip.io): the name `203-0-113-10.sslip.io` resolves to
  the IP `203.0.113.10`, and Caddy can get a real certificate for it. Use a
  fixed IP address, otherwise the name changes when the IP does.
- Ports 80 and 443 open to the internet (Caddy needs both to get the
  certificate).
- An OpenAI API key with its own billing balance (cloud credits do not pay
  for it).

### Steps

1. Clone the repository on the server and create the production `.env`:

   ```bash
   cp .env.prod.example .env
   ```

   Edit `.env`: set a new `DJANGO_SECRET_KEY`, your hostname in
   `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (with `https://`) and
   `SITE_ADDRESS`, the `POSTGRES_*` values and `OPENAI_API_KEY`.

2. Build and start the stack:

   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ```

3. Create the tables and the admin account (migrations are intentionally not
   run automatically at start):

   ```bash
   docker compose -f docker-compose.prod.yml exec web python manage.py migrate
   docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
   ```

4. Check it works:
   - `https://<hostname>/agenda/healthz/` returns `ok`.
   - `https://<hostname>/admin/`: log in and create a regular user.
   - `https://<hostname>/`: log in as that user and chat with Ms. B.

5. Useful commands:

   ```bash
   docker compose -f docker-compose.prod.yml logs -f web
   docker compose -f docker-compose.prod.yml down
   ```

### Notes

- **HTTPS is required for login to work** when `DJANGO_SECURE=True` (secure
  cookies). For plain HTTP set `DJANGO_SECURE=False` and `SITE_ADDRESS=:80`.
- **Static files** are collected at image build time and served by WhiteNoise,
  so the admin keeps its styling with `DEBUG` off.
- **Time zone:** set `DJANGO_TIME_ZONE` to your own zone, otherwise "today"
  and "tomorrow" follow UTC and can be a day off in the evening.
- **`check --deploy`:** the two HSTS warnings (include-subdomains and preload)
  are silenced on purpose, because the app is usually served from a hostname
  you don't own (such as sslip.io). Run it with the production variables set:
  `DJANGO_DEBUG=False DJANGO_SECRET_KEY=... python bara/manage.py check --deploy`.
- **Ms. B in production** uses the hosted API configured by `OPENAI_*`.
  `CHAT_EXTRA_BODY` stays empty because OpenAI rejects Qwen-specific fields.
  If a model requires `max_completion_tokens`, set `CHAT_MAX_TOKENS_PARAM`.
- **Database reachability** is configured outside the app: the server must be
  able to reach `POSTGRES_HOST:POSTGRES_PORT`. With RDS, use
  `POSTGRES_SSLMODE=require`.
- **Cleanup:** stopping the containers does not stop cloud costs. Remove the
  resources you created (instance, public IP, database) when you are done and
  revoke the OpenAI key if it was only for a demo.

## License

See [LICENSE](LICENSE).
