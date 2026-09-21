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
see raw request/response payloads. The Inspector requires Node.js
(`npx`); if you don't have Node, skip this and use the exploit scripts
below, which exercise the server over the real protocol without it.

## Connecting to Claude Desktop

1. Open Claude Desktop's config file:
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
2. Merge in the contents of this repo's `claude_desktop_config.json`
   (adjust the paths if you moved the repo — they must be absolute).
3. Fully quit Claude Desktop (Cmd+Q, not just closing the window) and
   reopen it. The server is a child process of the app, so a full quit
   is what makes it re-read the config and `.env`.
4. In a new chat, ask for something like *"Add a task: finish MCP
   writeup, due 2026-09-19, high priority"*. The `plan_my_day` prompt is
   attached from the **+** menu in the message box.

## Troubleshooting

- **`ModuleNotFoundError: mcp.server.fastmcp`**: `mcp` v2 renamed
  `FastMCP`. This project pins `mcp[cli]<2.0.0`; re-run `uv sync`.
- **Email tool returns the generic error in Claude Desktop but the
  exploit scripts work**: check `logs/server.log`. If it says
  `Missing required SMTP configuration`, the Claude Desktop server
  process started before `.env` existed. Fully quit and reopen the app.
- **`uv sync` fails with "Multiple top-level packages discovered"**:
  make sure `pyproject.toml` contains `[tool.uv]` / `package = false`.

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

Each source file lists its specific sources in its header docstring,
with inline comments where a pattern is borrowed. Summary:

| Where | What was borrowed | Source |
|---|---|---|
| `server.py` | `FastMCP`, `@mcp.tool()`, `@mcp.prompt()`, `mcp.run(transport="stdio")` | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [Build an MCP server](https://modelcontextprotocol.io/docs/develop/build-server) |
| `server.py` | `load_dotenv()` | [python-dotenv](https://github.com/theskumar/python-dotenv) |
| `exploits/_client.py` | `StdioServerParameters` / `stdio_client` / `ClientSession` connection pattern | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [Build an MCP client](https://modelcontextprotocol.io/docs/develop/build-client) |
| `email_client.py` | `EmailMessage` + `smtplib` STARTTLS/login/send pattern | [smtplib docs](https://docs.python.org/3/library/smtplib.html), [email examples](https://docs.python.org/3/library/email.examples.html) |
| `email_client.py`, `.env.example` | Gmail SMTP settings, App Passwords | [Google: SMTP relay/app settings](https://support.google.com/a/answer/176600), [Google: App Passwords](https://support.google.com/accounts/answer/185833) |
| `task_store.py` | Atomic temp-file + `Path.replace` write idiom | [pathlib docs](https://docs.python.org/3/library/pathlib.html#pathlib.Path.replace) |
| `security.py` | Decorator factory with `functools.wraps`; `logging` | [functools docs](https://docs.python.org/3/library/functools.html#functools.wraps), [logging docs](https://docs.python.org/3/library/logging.html) |
| `security.py` | Error-sanitization rationale | [OWASP: Improper Error Handling](https://owasp.org/www-community/Improper_Error_Handling) |
| `claude_desktop_config.json` | `mcpServers` config format | [Build an MCP server](https://modelcontextprotocol.io/docs/develop/build-server) |
| `exploits/exploit_error_disclosure.py` | `.invalid` reserved TLD for a guaranteed-unresolvable host | [RFC 2606](https://www.rfc-editor.org/rfc/rfc2606) |

**AI assistance:** the code in this repository was drafted with help
from Claude (Anthropic) in a Claude Cowork session, then run, tested
(both exploit scripts and live Claude Desktop tool calls), and reviewed
line by line by Jad Karaki.
