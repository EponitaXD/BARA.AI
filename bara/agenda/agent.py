"""Agent loop for the Ms. B assistant.

The model can call tools (currently only `create_event`). Our code validates
and executes every tool call, appends the result to the conversation and asks
the model again, until it answers with plain text or the step limit is hit.
"""
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.conf import settings
from django.utils import timezone

from . import chat
from .chat import ChatError
from .forms import EventForm

logger = logging.getLogger(__name__)

DEFAULT_DURATION = timedelta(hours=1)
MAX_TOOL_CALLS_PER_STEP = 10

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

TOOL_SCHEMAS = [CREATE_EVENT_TOOL]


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
        "ask the user. Never say an event was created unless the tool "
        "reported success."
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


TOOLS = {"create_event": create_event}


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


def _summary_reply(created):
    if created:
        return "I added: " + "; ".join(created) + "."
    return "I couldn't finish that. Please try rephrasing your request."


def run_agent(user, history):
    """Answer the conversation, calling tools on behalf of `user`."""
    messages = [{"role": "system", "content": _system_prompt()}, *history]
    created = []

    for step in range(settings.AGENT_MAX_STEPS):
        try:
            message = chat.complete(messages, tools=TOOL_SCHEMAS)
        except ChatError:
            if created:
                return AgentResult(_summary_reply(created), True)
            raise

        content = message.get("content")
        content = chat.strip_thinking(content) if isinstance(content, str) else ""
        calls, text = _extract(message, content, step)

        if not calls:
            if not text:
                if created:
                    return AgentResult(_summary_reply(created), True)
                raise ChatError(
                    "Ms. B sent an empty response. Please try again."
                )
            return AgentResult(text, bool(created))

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
            result = _run_tool(user, call)
            if call["name"] == "create_event" and result.get("ok"):
                created.append(result["summary"])
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result),
                }
            )

    return AgentResult(_summary_reply(created), bool(created))
