"""Chat backend for the Ms. B assistant.

All provider-specific details live in this module so the assistant can later
be pointed at a local open-source model (any OpenAI-compatible server) by
changing settings only.
"""
import logging
import re

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Qwen3 models may emit their reasoning inside <think>...</think>.
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)
_THINK_UNCLOSED = re.compile(r"<think>.*\Z", re.DOTALL)

SYSTEM_PROMPT = (
    "You are Ms. B, the friendly assistant of BARA.AI, a weekly agenda "
    "application. Be helpful, clear and concise."
)


class ChatError(Exception):
    """Raised when the assistant could not produce a reply.

    The message is safe to show to the end user.
    """


def strip_thinking(text):
    """Remove any reasoning section the model may have included."""
    text = _THINK_BLOCK.sub("", text)
    if "</think>" in text:
        # The opening tag may have been part of the prompt template.
        text = text.rsplit("</think>", 1)[1]
    text = _THINK_UNCLOSED.sub("", text)
    return text.strip()


def complete(messages, tools=None):
    """Send `messages` to the model and return the assistant message dict.

    The message may contain `content` and/or `tool_calls`. Raises ChatError
    (with a user-safe message) if the model could not be queried.
    """
    # A local server needs no key; only send one if it is configured.
    headers = {}
    if settings.OPENAI_API_KEY:
        headers["Authorization"] = f"Bearer {settings.OPENAI_API_KEY}"

    url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": messages,
        settings.CHAT_MAX_TOKENS_PARAM: settings.CHAT_MAX_TOKENS,
        # Provider-specific fields, e.g. Qwen3's chat_template_kwargs.
        **settings.CHAT_EXTRA_BODY,
    }
    if tools:
        payload["tools"] = tools

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=settings.CHAT_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        if not isinstance(message, dict):
            raise TypeError("message is not an object")
    except requests.Timeout:
        logger.warning("Chat API request timed out after %ss", url)
        raise ChatError("Ms. B took too long to answer. Please try again.")
    except requests.HTTPError as exc:
        status = None
        body = ""
        if exc.response is not None:
            status = exc.response.status_code
            body = (exc.response.text or "")[:500]
        logger.error("Chat API returned HTTP %s from %s: %s", status, url, body)
        if status in (401, 403):
            raise ChatError(
                "Ms. B's API key was rejected. Please check the configuration."
            )
        if status == 429:
            raise ChatError(
                "Ms. B is rate limited or out of quota. Please try again later."
            )
        if status == 404:
            raise ChatError(
                "Ms. B's model or endpoint was not found. "
                "Please check the configuration."
            )
        if status == 400:
            raise ChatError(
                "Ms. B's model server rejected the request. "
                "Please check the configuration."
            )
        raise ChatError("Ms. B could not be reached. Please try again.")
    except requests.ConnectionError as exc:
        logger.error("Could not connect to the chat server at %s: %r", url, exc)
        raise ChatError(
            "Ms. B's local model is not running. Please start the model "
            "server and try again."
        )
    except requests.RequestException as exc:
        logger.error("Chat API request to %s failed: %r", url, exc)
        raise ChatError("Ms. B could not be reached. Please try again.")
    except (ValueError, KeyError, IndexError, TypeError):
        logger.error("Chat API returned an unexpected payload from %s", url)
        raise ChatError("Ms. B sent an unexpected response. Please try again.")

    return message


def get_reply(history):
    """Return the assistant's plain-text reply (no tools) for a history."""
    message = complete(
        [{"role": "system", "content": SYSTEM_PROMPT}, *history]
    )
    reply = message.get("content")
    if isinstance(reply, str):
        reply = strip_thinking(reply)
    if not isinstance(reply, str) or not reply:
        raise ChatError("Ms. B sent an empty response. Please try again.")
    return reply
