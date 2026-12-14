"""Agent loop for the Ms. B assistant.

The model can call tools to find, create, edit, reschedule and delete events.
Our code validates
and executes every tool call, appends the result to the conversation and asks
the model again, until it answers with plain text or the step limit is hit.
"""
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from . import chat
from .chat import ChatError
from .forms import EventForm
from .models import Event

logger = logging.getLogger(__name__)

DEFAULT_DURATION = timedelta(hours=1)
MAX_TOOL_CALLS_PER_STEP = 10
MAX_FIND_RESULTS = 10
_BASE_DATE = date(2000, 1, 1)

# Fallback parsing for servers that return tool calls as plain text.
_TOOL_CALL_BLOCK = re.compile(r"<tool_call>(.*?)</tool_call>", re.DOTALL)
_TOOL_CALL_UNCLOSED = re.compile(r"<tool_call>.*\Z", re.DOTALL)
_FUNCTION_TAG = re.compile(
    r"<function=([\w.-]+)>(.*?)(?:</function>|\Z)", re.DOTALL
)
_PARAMETER_TAG = re.compile(
    r"<parameter=([\w.-]+)>\s*(.*?)\s*</parameter>", re.DOTALL
)

CREATE_EVENT_TOOL = {
    "type": "function",
    "function": {
        "name": "create_event",
        "description": (
            "Create an event in the user's agenda. Call it once per event. "
            "If no end time is given, the event lasts one hour."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Short event title.",
                },
                "date": {
                    "type": "string",
                    "description": "Event date as YYYY-MM-DD.",
                },
                "start_time": {
                    "type": "string",
                    "description": "Start time as 24-hour HH:MM.",
                },
                "end_time": {
                    "type": "string",
                    "description": (
                        "End time as 24-hour HH:MM. Optional: defaults to "
                        "one hour after the start time."
                    ),
                },
                "description": {
                    "type": "string",
                    "description": (
                        "Optional notes. Defaults to the title."
                    ),
                },
            },
            "required": ["title", "date", "start_time"],
        },
    },
}


def _string(description):
    return {"type": "string", "description": description}


def _event_id_property():
    return {
        "type": "integer",
        "description": "The event_id returned by find_events.",
    }


def _tool(name, description, properties, required=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
            },
        },
    }


FIND_EVENTS_TOOL = _tool(
    "find_events",
    (
        "Search the user's agenda and return matching events with their "
        "event_id. Always use it before deleting, updating or rescheduling "
        "an event. Without date filters it only returns events from today "
        "onward."
    ),
    {
        "query": _string("Text to look for in event titles and descriptions."),
        "date": _string("Only events on this date, as YYYY-MM-DD."),
        "date_from": _string(
            "Only events on or after this date, as YYYY-MM-DD."
        ),
        "date_to": _string(
            "Only events on or before this date, as YYYY-MM-DD."
        ),
    },
)

DELETE_EVENT_TOOL = _tool(
    "delete_event",
    "Delete one event, identified by the event_id returned by find_events.",
    {"event_id": _event_id_property()},
    required=["event_id"],
)

UPDATE_EVENT_TOOL = _tool(
    "update_event",
    (
        "Change the title and/or description of an event. Only the given "
        "fields change. To change the date or times use reschedule_event."
    ),
    {
        "event_id": _event_id_property(),
        "title": _string("New title."),
        "description": _string("New description."),
    },
    required=["event_id"],
)

RESCHEDULE_EVENT_TOOL = _tool(
    "reschedule_event",
    (
        "Move an event to another date and/or time. Only the given fields "
        "change. If only start_time is given, the event keeps its duration."
    ),
    {
        "event_id": _event_id_property(),
        "date": _string("New date as YYYY-MM-DD."),
        "start_time": _string("New start time as 24-hour HH:MM."),
        "end_time": _string("New end time as 24-hour HH:MM."),
    },
    required=["event_id"],
)

TOOL_SCHEMAS = [
    CREATE_EVENT_TOOL,
    FIND_EVENTS_TOOL,
    DELETE_EVENT_TOOL,
    UPDATE_EVENT_TOOL,
    RESCHEDULE_EVENT_TOOL,
]


@dataclass
class AgentResult:
    reply: str
    events_changed: bool = False


def _system_prompt():
    today = timezone.localdate()
    return (
        "You are Ms. B, the friendly assistant of BARA.AI, a weekly agenda "
        "application. Be helpful, clear and concise.\n"
        f"Today is {today:%A}, {today.isoformat()}.\n"
        "You can add events to the user's agenda with the create_event tool. "
        "Use it whenever the user asks you to add, schedule or remind them "
        "of something. Convert relative dates such as 'tomorrow' or "
        "'next Tuesday' into YYYY-MM-DD using today's date, and use "
        "24-hour HH:MM times. If the user gives a start time but no end "
        "time, the event lasts one hour. If the date or the start time is "
        "missing, ask the user instead of guessing. Call the tool once per "
        "event. After the tool results, confirm briefly what was created. "
        "If a tool returns an error, fix the arguments and try again, or "
        "ask the user. Never say an action was done unless the tool "
        "reported success. "
        "To delete, edit or reschedule an event, first call find_events to "
        "look it up, then use the event_id it returned with delete_event, "
        "update_event (title or description) or reschedule_event (date or "
        "times). Never invent an event_id. If find_events returns several "
        "plausible events, ask the user which one they mean; if it returns "
        "none, tell the user. Only delete an event when the user clearly "
        "asked for it and exactly one event matched. When rescheduling with "
        "only a new start time, the event keeps its duration."
    )


# ---- Tools ------------------------------------------------------------------


def _text(value):
    return "" if value is None else str(value).strip()


def _parse_time(value):
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).time()
        except ValueError:
            continue
    return None


def _summarize(event):
    return (
        f"{event.title} on {event.date:%A %Y-%m-%d} "
        f"from {event.start_time:%H:%M} to {event.end_time:%H:%M}"
    )


def create_event(user, arguments):
    """Create an event for `user` from model-provided arguments."""
    title = _text(arguments.get("title"))
    start = _text(arguments.get("start_time"))
    end = _text(arguments.get("end_time"))
    description = _text(arguments.get("description")) or title

    if not end and start:
        start_time = _parse_time(start)
        if start_time is not None:
            start_dt = datetime.combine(date(2000, 1, 1), start_time)
            end_dt = start_dt + DEFAULT_DURATION
            if end_dt.date() != start_dt.date():
                return {
                    "ok": False,
                    "errors": {
                        "end_time": [
                            "The event would run past midnight. "
                            "Ask the user for an end time."
                        ]
                    },
                }
            end = end_dt.strftime("%H:%M")

    form = EventForm(
        {
            "title": title,
            "date": _text(arguments.get("date")),
            "start_time": start,
            "end_time": end,
            "description": description,
        }
    )
    if not form.is_valid():
        return {
            "ok": False,
            "errors": {
                field: [str(error) for error in errors]
                for field, errors in form.errors.items()
            },
        }

    event = form.save(commit=False)
    event.user = user
    event.save()
    return {"ok": True, "event_id": event.pk, "summary": _summarize(event)}


def _form_errors(form):
    return {
        field: [str(error) for error in errors]
        for field, errors in form.errors.items()
    }


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _event_data(event):
    return {
        "event_id": event.pk,
        "title": event.title,
        "date": event.date.isoformat(),
        "start_time": f"{event.start_time:%H:%M}",
        "end_time": f"{event.end_time:%H:%M}",
        "description": event.description,
    }


def _get_event(user, arguments):
    """Return (event, None), or (None, error result) if it can't be used."""
    raw = arguments.get("event_id")
    try:
        if isinstance(raw, bool):
            raise ValueError
        event_id = int(raw)
    except (TypeError, ValueError):
        return None, {
            "ok": False,
            "error": "event_id must be an integer returned by find_events.",
        }
    event = Event.objects.filter(pk=event_id, user=user).first()
    if event is None:
        return None, {
            "ok": False,
            "error": (
                f"No event with id {event_id} was found. "
                "Use find_events to look it up."
            ),
        }
    return event, None


def _apply_update(event, values):
    """Validate `values` merged over the event's data, then save."""
    data = {
        "title": event.title,
        "date": event.date.isoformat(),
        "start_time": f"{event.start_time:%H:%M}",
        "end_time": f"{event.end_time:%H:%M}",
        "description": event.description,
    }
    data.update(values)
    form = EventForm(data, instance=event)
    if not form.is_valid():
        return {"ok": False, "errors": _form_errors(form)}
    event = form.save()
    return {"ok": True, "event_id": event.pk, "summary": _summarize(event)}


def find_events(user, arguments):
    """List the user's events, from today onward unless dates are given."""
    parsed = {}
    errors = {}
    for name in ("date", "date_from", "date_to"):
        value = _text(arguments.get(name))
        if not value:
            continue
        parsed_value = _parse_date(value)
        if parsed_value is None:
            errors[name] = ["Use the format YYYY-MM-DD."]
        else:
            parsed[name] = parsed_value
    if errors:
        return {"ok": False, "errors": errors}

    events = Event.objects.filter(user=user)
    if "date" in parsed:
        events = events.filter(date=parsed["date"])
    else:
        events = events.filter(
            date__gte=parsed.get("date_from") or timezone.localdate()
        )
        if "date_to" in parsed:
            events = events.filter(date__lte=parsed["date_to"])

    query = _text(arguments.get("query"))
    if query:
        events = events.filter(
            Q(title__icontains=query) | Q(description__icontains=query)
        )

    found = list(events[: MAX_FIND_RESULTS + 1])
    return {
        "ok": True,
        "count": min(len(found), MAX_FIND_RESULTS),
        "truncated": len(found) > MAX_FIND_RESULTS,
        "events": [_event_data(event) for event in found[:MAX_FIND_RESULTS]],
    }


def delete_event(user, arguments):
    """Delete one of the user's events."""
    event, error = _get_event(user, arguments)
    if error:
        return error
    summary = _summarize(event)
    event.delete()
    return {"ok": True, "summary": summary}


def update_event(user, arguments):
    """Change the title and/or description of one of the user's events."""
    event, error = _get_event(user, arguments)
    if error:
        return error
    values = {
        name: _text(arguments.get(name))
        for name in ("title", "description")
        if _text(arguments.get(name))
    }
    if not values:
        return {
            "ok": False,
            "error": "Provide a new title and/or description.",
        }
    return _apply_update(event, values)


def reschedule_event(user, arguments):
    """Change the date and/or times of one of the user's events."""
    event, error = _get_event(user, arguments)
    if error:
        return error

    new_date = _text(arguments.get("date"))
    new_start = _text(arguments.get("start_time"))
    new_end = _text(arguments.get("end_time"))
    if not (new_date or new_start or new_end):
        return {
            "ok": False,
            "error": "Provide a new date, start_time and/or end_time.",
        }

    values = {}
    if new_date:
        values["date"] = new_date
    if new_start:
        values["start_time"] = new_start
        if not new_end:
            # Keep the event's duration by shifting the end time.
            start_time = _parse_time(new_start)
            if start_time is not None:
                duration = datetime.combine(
                    _BASE_DATE, event.end_time
                ) - datetime.combine(_BASE_DATE, event.start_time)
                end_dt = datetime.combine(_BASE_DATE, start_time) + duration
                if end_dt.date() != _BASE_DATE:
                    return {
                        "ok": False,
                        "errors": {
                            "end_time": [
                                "Keeping the duration would run past "
                                "midnight. Ask the user for an end time."
                            ]
                        },
                    }
                values["end_time"] = end_dt.strftime("%H:%M")
    if new_end:
        values["end_time"] = new_end
    return _apply_update(event, values)


TOOLS = {
    "create_event": create_event,
    "find_events": find_events,
    "delete_event": delete_event,
    "update_event": update_event,
    "reschedule_event": reschedule_event,
}

# Tools that change the agenda, and how their results are reported.
ACTION_LABELS = {
    "create_event": "Added",
    "delete_event": "Deleted",
    "update_event": "Updated",
    "reschedule_event": "Moved",
}


def _run_tool(user, call):
    if call["error"]:
        return {"ok": False, "error": call["error"]}
    function = TOOLS.get(call["name"])
    if function is None:
        return {
            "ok": False,
            "error": (
                f"Unknown tool '{call['name']}'. "
                f"Available tools: {', '.join(TOOLS)}."
            ),
        }
    try:
        return function(user, call["arguments"])
    except Exception:
        logger.exception("Tool %s failed", call["name"])
        return {"ok": False, "error": "The tool failed unexpectedly."}


# ---- Tool call parsing ------------------------------------------------------


def _coerce_arguments(raw):
    """Return tool arguments as a dict, or raise ValueError."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ValueError("Arguments must be a JSON object.")
    return raw


def _make_call(call_id, name, raw_arguments):
    call = {
        "id": call_id,
        "name": name if isinstance(name, str) else "",
        "arguments": {},
        "error": None,
    }
    try:
        call["arguments"] = _coerce_arguments(raw_arguments)
    except ValueError:
        call["error"] = (
            "The tool arguments were not valid JSON. "
            "Send the arguments as a JSON object."
        )
    return call


def _invalid_call(call_id):
    return {
        "id": call_id,
        "name": "",
        "arguments": {},
        "error": "The tool call could not be parsed. Use valid JSON.",
    }


def _native_calls(message, step):
    raw_calls = message.get("tool_calls")
    if not isinstance(raw_calls, list):
        return []
    calls = []
    for index, raw in enumerate(raw_calls):
        function = raw.get("function") if isinstance(raw, dict) else None
        if not isinstance(function, dict):
            continue
        calls.append(
            _make_call(
                f"call_{step}_{index}",
                function.get("name"),
                function.get("arguments"),
            )
        )
    return calls


def _text_calls(content, step):
    calls = []
    for index, body in enumerate(_TOOL_CALL_BLOCK.findall(content)):
        call_id = f"call_{step}_{index}"
        function = _FUNCTION_TAG.search(body)
        if function:
            arguments = dict(_PARAMETER_TAG.findall(function.group(2)))
            calls.append(_make_call(call_id, function.group(1), arguments))
            continue
        try:
            data = json.loads(body)
        except ValueError:
            calls.append(_invalid_call(call_id))
            continue
        if not isinstance(data, dict):
            calls.append(_invalid_call(call_id))
            continue
        calls.append(
            _make_call(call_id, data.get("name"), data.get("arguments"))
        )
    return calls


def _extract(message, content, step):
    """Return (tool calls, visible text) for an assistant message."""
    calls = _native_calls(message, step) or _text_calls(content, step)
    text = _TOOL_CALL_BLOCK.sub("", content)
    text = _TOOL_CALL_UNCLOSED.sub("", text).strip()
    return calls[:MAX_TOOL_CALLS_PER_STEP], text


# ---- Loop -------------------------------------------------------------------


def _summary_reply(actions):
    if actions:
        return "Done: " + "; ".join(actions) + "."
    return "I couldn't finish that. Please try rephrasing your request."


def run_agent(user, history):
    """Answer the conversation, calling tools on behalf of `user`."""
    messages = [{"role": "system", "content": _system_prompt()}, *history]
    actions = []
    performed = set()

    for step in range(settings.AGENT_MAX_STEPS):
        try:
            message = chat.complete(messages, tools=TOOL_SCHEMAS)
        except ChatError:
            if actions:
                return AgentResult(_summary_reply(actions), True)
            raise

        content = message.get("content")
        content = chat.strip_thinking(content) if isinstance(content, str) else ""
        calls, text = _extract(message, content, step)

        if not calls:
            if not text:
                if actions:
                    return AgentResult(_summary_reply(actions), True)
                raise ChatError(
                    "Ms. B sent an empty response. Please try again."
                )
            return AgentResult(text, bool(actions))

        messages.append(
            {
                "role": "assistant",
                "content": text,
                "tool_calls": [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["arguments"]),
                        },
                    }
                    for call in calls
                ],
            }
        )
        for call in calls:
            key = None
            if call["name"] in ACTION_LABELS and not call["error"]:
                key = (
                    call["name"],
                    json.dumps(call["arguments"], sort_keys=True),
                )
            if key is not None and key in performed:
                # A looping model repeated an action that already succeeded.
                result = {
                    "ok": True,
                    "skipped": True,
                    "note": (
                        "This exact action was already done in this "
                        "request. Do not repeat it."
                    ),
                }
            else:
                result = _run_tool(user, call)
                if key is not None and result.get("ok"):
                    performed.add(key)
                    label = ACTION_LABELS[call["name"]]
                    actions.append(f"{label} {result['summary']}")
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result),
                }
            )

    return AgentResult(_summary_reply(actions), bool(actions))
