"""Chat backend for the Ms. B assistant.

All provider-specific details live in this module so the assistant can later
be pointed at a local open-source model (any OpenAI-compatible server) by
changing settings only.
"""
import requests
from django.conf import settings

SYSTEM_PROMPT = (
    "You are Ms. B, the friendly assistant of BARA.AI, a weekly agenda "
    "application. Be helpful, clear and concise."
)


class ChatError(Exception):
    """Raised when the assistant could not produce a reply.

    The message is safe to show to the end user.
    """


def get_reply(history):
    """Return the assistant's reply for a list of {"role", "content"} dicts."""
    api_key = settings.OPENAI_API_KEY
    if not api_key:
        raise ChatError("Ms. B is not configured yet. Please try again later.")

    url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *history],
    }

    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=settings.CHAT_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        reply = response.json()["choices"][0]["message"]["content"]
    except requests.Timeout:
        raise ChatError("Ms. B took too long to answer. Please try again.")
    except requests.RequestException:
        raise ChatError("Ms. B could not be reached. Please try again.")
    except (ValueError, KeyError, IndexError, TypeError):
        raise ChatError("Ms. B sent an unexpected response. Please try again.")

    if not isinstance(reply, str) or not reply.strip():
        raise ChatError("Ms. B sent an empty response. Please try again.")
    return reply.strip()
