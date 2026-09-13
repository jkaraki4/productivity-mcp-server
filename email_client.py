"""
email_client.py

Thin SMTP wrapper for the `send_task_reminder_email` tool. This is where
"handle any needed authentication" for the Personal Productivity domain
lives: SMTP credentials are read from environment variables (populated
from .env via python-dotenv in server.py), never hardcoded and never
passed as tool arguments.

Deliberately raises on failure rather than swallowing errors -- the
error-disclosure best practice (server.py) is responsible for catching
these and deciding what's safe to tell the MCP client. Keeping that
decision out of this module is intentional separation of concerns.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


class EmailConfigError(RuntimeError):
    """Raised when required SMTP env vars are missing."""


def _get_smtp_config() -> dict:
    required = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise EmailConfigError(
            f"Missing required SMTP configuration in .env: {', '.join(missing)}"
        )
    return {
        "host": os.environ["SMTP_HOST"],
        "port": int(os.environ["SMTP_PORT"]),
        "user": os.environ["SMTP_USER"],
        "password": os.environ["SMTP_PASSWORD"],
        "from_addr": os.environ["SMTP_FROM"],
    }


def send_email(to_address: str, subject: str, body: str) -> None:
    """Send a plain-text email. Raises on any failure (config, network,
    auth) -- caller (server.py) decides what's safe to surface."""
    cfg = _get_smtp_config()

    msg = EmailMessage()
    msg["From"] = cfg["from_addr"]
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=10) as smtp:
        smtp.starttls()
        smtp.login(cfg["user"], cfg["password"])
        smtp.send_message(msg)
