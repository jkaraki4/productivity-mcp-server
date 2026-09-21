"""
task_store.py

Minimal local persistence for tasks. Backs the `add_task` tool and the
`plan_my_day` prompt. Deliberately just a JSON file on disk (via pathlib) --
this is a class assignment, not a production task manager, and a flat file
keeps the storage layer trivial to audit and explain in the demo/quiz.

No external service, no auth needed for this module.

Sources:
  - Atomic write (write temp file, then Path.replace) is a standard
    Python idiom; Path.replace semantics per the Python docs:
      https://docs.python.org/3/library/pathlib.html#pathlib.Path.replace
  - date.fromisoformat for validation, per the Python datetime docs:
      https://docs.python.org/3/library/datetime.html#datetime.date.fromisoformat
AI assistance: this file was drafted with help from Claude (Anthropic)
in a Claude Cowork session, then reviewed, run, and tested by Jad Karaki.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, date
from pathlib import Path
from typing import Literal

Priority = Literal["low", "medium", "high"]
VALID_PRIORITIES = {"low", "medium", "high"}


class InvalidTaskError(ValueError):
    """Raised for bad task input (e.g. malformed date, bad priority)."""


class TaskStore:
    """Thread-safe wrapper around a JSON file of tasks."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._write([])

    def _read(self) -> list[dict]:
        with self._path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, tasks: list[dict]) -> None:
        # Write to a temp file then replace -- avoids a half-written
        # tasks.json if the process is killed mid-write.
        tmp_path = self._path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(tasks, f, indent=2)
        tmp_path.replace(self._path)

    def add_task(self, title: str, due_date: str, priority: str = "medium") -> dict:
        title = (title or "").strip()
        if not title:
            raise InvalidTaskError("Task title cannot be empty.")
        if len(title) > 200:
            raise InvalidTaskError("Task title must be 200 characters or fewer.")

        priority = (priority or "medium").strip().lower()
        if priority not in VALID_PRIORITIES:
            raise InvalidTaskError(
                f"priority must be one of {sorted(VALID_PRIORITIES)}, got {priority!r}."
            )

        try:
            date.fromisoformat(due_date)
        except ValueError as exc:
            raise InvalidTaskError(
                f"due_date must be an ISO date (YYYY-MM-DD), got {due_date!r}."
            ) from exc

        task = {
            "id": str(uuid.uuid4()),
            "title": title,
            "due_date": due_date,
            "priority": priority,
            "status": "open",
            "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }

        with self._lock:
            tasks = self._read()
            tasks.append(task)
            self._write(tasks)

        return task

    def list_tasks(self, status: str = "open") -> list[dict]:
        with self._lock:
            tasks = self._read()
        if status == "all":
            return tasks
        return [t for t in tasks if t.get("status") == status]
