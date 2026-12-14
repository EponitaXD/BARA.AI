import json
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import agent as agent_service
from .chat import ChatError
from .forms import EventForm, SignUpForm
from .models import Event

CHAT_SESSION_KEY = "chat_history"
CHAT_HISTORY_LIMIT = 20
CHAT_MAX_MESSAGE_LENGTH = 2000


def _week_start(day):
    """Return the Sunday that starts the week containing `day`."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def _week_url(day):
    return reverse("agenda_week", args=[day.year, day.month, day.day])


def _render_week(
    request, anchor, form=None, show_modal=False, editing_event=None
):
    today = timezone.localdate()
    try:
        week_start = _week_start(anchor)
        week_end = week_start + timedelta(days=6)
        prev_url = _week_url(week_start - timedelta(days=7))
        next_url = _week_url(week_start + timedelta(days=7))
    except OverflowError:
        raise Http404("Week out of range.")

    default_date = today if week_start <= today <= week_end else week_start

    events_by_date = defaultdict(list)
    events = Event.objects.filter(
        user=request.user, date__range=(week_start, week_end)
    )
    for event in events:
        events_by_date[event.date].append(event)

    days = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        days.append(
            {
                "date": day,
                "events": events_by_date.get(day, []),
                "is_today": day == today,
            }
        )

    if form is None:
        form = EventForm(initial={"date": default_date})

    context = {
        "week_start": week_start,
        "week_end": week_end,
        "days": days,
        "prev_url": prev_url,
        "next_url": next_url,
        "today_url": reverse("index"),
        "default_date": default_date,
        "form": form,
        "show_modal": show_modal,
        "editing_event": editing_event,
        "chat_history": request.session.get(CHAT_SESSION_KEY, []),
        "chat_max_length": CHAT_MAX_MESSAGE_LENGTH,
    }
    return render(request, "agenda/week.html", context)


@login_required
def agenda_week(request, year=None, month=None, day=None):
    if year is None:
        anchor = timezone.localdate()
    else:
        try:
            anchor = date(year, month, day)
        except ValueError:
            raise Http404("Invalid date.")
    return _render_week(request, anchor)


@login_required
@require_POST
def event_create(request):
    form = EventForm(request.POST)
    if form.is_valid():
        event = form.save(commit=False)
        event.user = request.user
        event.save()
        return redirect(_week_url(event.date))

    anchor = form.cleaned_data.get("date") or timezone.localdate()
    return _render_week(request, anchor, form=form, show_modal=True)


@login_required
@require_POST
def event_update(request, pk):
    event = get_object_or_404(Event, pk=pk, user=request.user)
    form = EventForm(request.POST, instance=event)
    if form.is_valid():
        event = form.save()
        return redirect(_week_url(event.date))

    anchor = form.cleaned_data.get("date") or event.date
    return _render_week(
        request,
        anchor,
        form=form,
        show_modal=True,
        editing_event=event,
    )


@login_required
@require_POST
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk, user=request.user)
    day = event.date
    event.delete()
    return redirect(_week_url(day))


@login_required
@require_POST
def chat_send(request):
    try:
        message = json.loads(request.body).get("message")
    except (ValueError, AttributeError):
        return JsonResponse({"error": "Invalid request."}, status=400)

    if not isinstance(message, str):
        return JsonResponse({"error": "Invalid request."}, status=400)

    message = message.strip()
    if not message:
        return JsonResponse({"error": "Please type a message."}, status=400)
    if len(message) > CHAT_MAX_MESSAGE_LENGTH:
        return JsonResponse(
            {
                "error": (
                    f"Messages can be at most {CHAT_MAX_MESSAGE_LENGTH} "
                    "characters long."
                )
            },
            status=400,
        )

    history = request.session.get(CHAT_SESSION_KEY, [])
    candidate = (history + [{"role": "user", "content": message}])[
        -CHAT_HISTORY_LIMIT:
    ]

    try:
        result = agent_service.run_agent(request.user, candidate)
    except ChatError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    # Only the user and final assistant messages are kept in the session.
    request.session[CHAT_SESSION_KEY] = (
        candidate + [{"role": "assistant", "content": result.reply}]
    )[-CHAT_HISTORY_LIMIT:]
    return JsonResponse(
        {"reply": result.reply, "events_changed": result.events_changed}
    )


@login_required
@require_POST
def chat_clear(request):
    request.session.pop(CHAT_SESSION_KEY, None)
    return JsonResponse({"ok": True})


def signup(request):
    if request.user.is_authenticated:
        return redirect("index")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("index")
    else:
        form = SignUpForm()

    return render(request, "registration/signup.html", {"form": form})


@login_required
def account(request):
    return render(request, "agenda/account.html")
