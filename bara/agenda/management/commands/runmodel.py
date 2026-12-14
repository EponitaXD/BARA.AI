import os
import shutil
from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

DEFAULT_PORT = 8001


def build_command(executable="transformers"):
    """Build the command that serves the configured model locally."""
    port = urlparse(settings.OPENAI_BASE_URL).port or DEFAULT_PORT
    return [
        executable,
        "serve",
        settings.OPENAI_MODEL,
        "--port",
        str(port),
        "--reasoning",
        "off",
    ]


class Command(BaseCommand):
    help = (
        "Serve the configured chat model (OPENAI_MODEL) through a local "
        "OpenAI-compatible server. Run it in a separate terminal."
    )

    def handle(self, *args, **options):
        executable = shutil.which("transformers")
        if executable is None:
            raise CommandError(
                "The 'transformers' command was not found. Install the "
                "dependencies with: pip install -r requirements.txt"
            )

        command = build_command(executable)
        self.stdout.write(f"Starting model server: {' '.join(command)}")
        os.execv(executable, command)
