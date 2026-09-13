# Productivity MCP Server

An [MCP](https://modelcontextprotocol.io/) server for the **Personal
Productivity** domain: local task tracking plus SMTP email reminders,
built for Cornell "AI Applications" Assignment 4.

Exposes 2 tools and 1 prompt:

| Type  | Name                         | Purpose                                             |
|-------|------------------------------|------------------------------------------------------|
| Tool  | `add_task`                   | Create a task (title, due date, priority) in a local JSON store |
| Tool  | `send_task_reminder_email`   | Email a reminder via SMTP (rate-limited)             |
| Prompt| `plan_my_day`                | Day-planning prompt template seeded with open tasks  |

Best practices implemented: **Rate Limiting** (on the email tool) and
**Error Disclosure** (generic errors to the client, full detail logged
server-side). See `security.py` and `exploits/`.

## Architecture

```mermaid
flowchart LR
    subgraph Client["MCP Host (Claude Desktop)"]
        LLM[Claude]
    end

    subgraph Server["productivity-mcp-server (stdio subprocess)"]
        FMCP["FastMCP app (server.py)"]
        AddTask["tool: add_task"]
        SendEmail["tool: send_task_reminder_email"]
        Prompt["prompt: plan_my_day"]
        RL["RateLimiter (security.py)"]
        SafeTool["safe_tool decorator (security.py)"]
        Store["TaskStore -> data/tasks.json"]
        EmailClient["email_client.py (smtplib)"]
        Log["logs/server.log"]
    end

    Env[".env (SMTP secrets)"]
    SMTP[("SMTP server")]

    LLM <-->|"JSON-RPC over stdio"| FMCP
    FMCP --> AddTask
    FMCP --> SendEmail
    FMCP --> Prompt
    AddTask --> SafeTool --> Store
    SendEmail --> SafeTool
    SafeTool --> RL
    SafeTool --> EmailClient
    Prompt --> Store
    EmailClient -.->|"loads at startup"| Env
    EmailClient --> SMTP
    SafeTool -.->|"full exception + traceback"| Log
```

## Setup

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone <this-repo-url>
cd productivity-mcp-server
uv sync
cp .env.example .env
# edit .env: fill in real SMTP_HOST/PORT/USER/PASSWORD/FROM
# (a Gmail App Password or a sandbox provider like Mailtrap both work --
# see comments in .env.example)
```

`uv sync` reads `pyproject.toml` and creates `.venv/` with the two
dependencies (`mcp[cli]`, `python-dotenv`). `requirements.txt` is also
included per the assignment spec and lists the same two packages.

## Running standalone (for testing, without Claude Desktop)

```bash
uv run mcp dev server.py
```

This opens the MCP Inspector in your browser so you can call
`add_task` / `send_task_reminder_email` / `plan_my_day` directly and
see raw request/response payloads.

## Connecting to Claude Desktop

1. Open Claude Desktop's config file:
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
2. Merge in the contents of this repo's `claude_desktop_config.json`
   (adjust the paths if you moved the repo — they must be absolute).
3. Restart Claude Desktop. The tools/prompt should appear under the
   hammer/tools icon in a new chat.

## Demonstrating the best practices

```bash
uv run python exploits/exploit_rate_limit.py
uv run python exploits/exploit_error_disclosure.py
```

Both scripts launch `server.py` as a real MCP subprocess (same stdio
path Claude Desktop uses) and call tools through `ClientSession` —
they exercise the actual protocol, not just the underlying Python
functions. See the docstring at the top of each script for exactly
what it does and what "blocked" looks like.

## Project structure

```
server.py                        FastMCP app: tool/prompt definitions
task_store.py                    JSON-backed task storage
email_client.py                  SMTP sending (auth via .env)
security.py                      RateLimiter + safe_tool error-sanitizing decorator
exploits/exploit_rate_limit.py       exploit + block demo: rate limiting
exploits/exploit_error_disclosure.py exploit + block demo: error disclosure
exploits/_client.py               shared MCP client helper for the exploit scripts
claude_desktop_config.json        Claude Desktop MCP config (paths are absolute -- adjust if you move the repo)
.env.example                      template for required SMTP secrets
data/tasks.json                   runtime task store (gitignored, created on first run)
logs/server.log                   full server-side error log (gitignored)
```

## Security notes

- Secrets (SMTP credentials) live only in `.env` (gitignored), loaded
  via `python-dotenv` + `pathlib.Path`. Never hardcoded, never passed
  as a tool argument, never logged.
- `send_task_reminder_email` is capped at 3 calls / 60s
  (`security.RateLimiter`). Exceeding it returns a clear rate-limit
  error rather than silently queuing or, worse, just sending anyway.
- Every tool is wrapped in `security.safe_tool`, which logs the real
  exception (with traceback) to `logs/server.log` and returns only a
  short, fixed, non-identifying message to the MCP client. Expected,
  user-facing validation errors (bad priority, malformed date, rate
  limit hit) are the one exception — those messages are safe and
  useful to return verbatim.

## Code attribution

The stdio client connection pattern in `exploits/_client.py` follows
the usage pattern documented in the MCP Python SDK's own README/client
examples: https://github.com/modelcontextprotocol/python-sdk
Everything else (server structure, tool/prompt logic, task store,
rate limiter, error-sanitizing decorator) is original for this
assignment.
