"""
server.py

MCP server for the "Personal Productivity" domain (Cornell AI
Applications, Assignment 4). Exposes:

  Tools:
    - add_task                  : create a task in the local store
    - send_task_reminder_email  : email a reminder about a task (SMTP,
                                   rate-limited, error-sanitized)

  Prompt:
    - plan_my_day               : a template that pulls current open
                                   tasks into a day-planning prompt

Best practices implemented (see security.py):
    - Rate limiting     : send_task_reminder_email is capped at
                           MAX_EMAILS_PER_WINDOW per EMAIL_WINDOW_SECONDS.
    - Error disclosure  : every tool is wrapped in @safe_tool, which logs
                           real exceptions to logs/server.log and returns
                           only a generic message to the MCP client.

Transport: stdio (the standard local-process transport MCP hosts like
Claude Desktop use -- see claude_desktop_config.json).

Sources:
  - FastMCP usage (FastMCP(...), @mcp.tool(), @mcp.prompt(), mcp.run(
    transport="stdio")) follows the official MCP Python SDK README and
    the "Build an MCP server" tutorial:
      https://github.com/modelcontextprotocol/python-sdk
      https://modelcontextprotocol.io/docs/develop/build-server
  - load_dotenv() usage from the python-dotenv README:
      https://github.com/theskumar/python-dotenv
AI assistance: this file was drafted with help from Claude (Anthropic)
in a Claude Cowork session, then reviewed, run, and tested by Jad Karaki.
"""
from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from email_client import send_email
from security import RateLimiter, safe_tool, logger
from task_store import InvalidTaskError, TaskStore

# --- setup -------------------------------------------------------------

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")  # explicit path: don't depend on the
# caller's cwd, since Claude Desktop launches this as a subprocess with
# an unpredictable working directory.
task_store = TaskStore(BASE_DIR / "data" / "tasks.json")

MAX_EMAILS_PER_WINDOW = 3
EMAIL_WINDOW_SECONDS = 60
email_rate_limiter = RateLimiter(
    max_calls=MAX_EMAILS_PER_WINDOW, window_seconds=EMAIL_WINDOW_SECONDS
)

# Pattern from the MCP Python SDK README (FastMCP quickstart).
mcp = FastMCP("productivity-server")


# --- tools ---------------------------------------------------------------


@mcp.tool()
@safe_tool(
    generic_message="Could not create the task. Check your input and try again.",
    expected=(InvalidTaskError,),
)
def add_task(title: str, due_date: str, priority: str = "medium") -> dict:
    """Create a new task in the local task store.

    Args:
        title: Short description of the task (max 200 chars).
        due_date: ISO date the task is due, e.g. "2026-09-20".
        priority: One of "low", "medium", "high". Defaults to "medium".
    """
    task = task_store.add_task(title=title, due_date=due_date, priority=priority)
    logger.info("task created: %s", task["id"])
    return {"status": "created", "task": task}


@mcp.tool()
@safe_tool(
    generic_message=(
        "Could not send the reminder email right now. Please verify the "
        "recipient address and try again later."
    )
)
def send_task_reminder_email(recipient_email: str, subject: str, body: str) -> dict:
    """Send a task-reminder email over SMTP.

    Rate-limited to protect against mail-bombing: at most
    MAX_EMAILS_PER_WINDOW calls per EMAIL_WINDOW_SECONDS.

    Args:
        recipient_email: Address to send the reminder to.
        subject: Email subject line.
        body: Plain-text email body.
    """
    email_rate_limiter.check("send_task_reminder_email")
    send_email(to_address=recipient_email, subject=subject, body=body)
    logger.info("reminder email sent to %s", recipient_email)
    return {"status": "sent", "to": recipient_email}


# --- prompt ----------------------------------------------------------------


@mcp.prompt()
def plan_my_day(focus: str = "") -> str:
    """Build a day-planning prompt seeded with the user's current open
    tasks, optionally weighted toward a stated focus area.

    Args:
        focus: Optional area to prioritize, e.g. "job search" or "MEM coursework".
    """
    tasks = task_store.list_tasks(status="open")

    if not tasks:
        task_lines = "(no open tasks in the tracker)"
    else:
        task_lines = "\n".join(
            f"- [{t['priority']}] {t['title']} (due {t['due_date']})" for t in tasks
        )

    focus_line = f"\nFocus area for today: {focus}\n" if focus else ""

    return (
        "You are helping plan today's schedule. Here are the currently "
        f"open tasks:\n\n{task_lines}\n{focus_line}\n"
        "Propose a prioritized plan for today: order the tasks sensibly "
        "(due date and priority both matter), suggest realistic time "
        "blocks, and call out anything that looks overdue or at risk."
    )


# --- entrypoint --------------------------------------------------------

if __name__ == "__main__":
    # stdio entrypoint, as in the SDK's "Build an MCP server" tutorial.
    mcp.run(transport="stdio")
