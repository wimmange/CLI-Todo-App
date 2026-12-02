#!/usr/bin/env python3
"""A terminal-based task manager with persistent JSON storage.

Tasks are kept in a single JSON file (``~/.todo.json`` by default) that is
rewritten atomically, so an interrupted run never leaves a half-written file
behind.

Usage:
    python main.py add "Buy milk" --priority high --due 2026-12-05
    python main.py list
    python main.py done 1
    python main.py remove 2
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

DEFAULT_STORE = Path.home() / ".todo.json"
PRIORITIES = ("low", "medium", "high")


class TodoError(Exception):
    """Raised for problems the user can fix (bad id, unreadable file, ...)."""


@dataclass
class Task:
    id: int
    text: str
    done: bool = False
    priority: str = "medium"
    due: str | None = None
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    completed: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Task":
        return cls(
            id=int(raw["id"]),
            text=str(raw["text"]),
            done=bool(raw.get("done", False)),
            priority=raw.get("priority", "medium"),
            due=raw.get("due"),
            created=raw.get("created") or datetime.now().isoformat(timespec="seconds"),
            completed=raw.get("completed"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TaskStore:
    """Reads and writes the task list as JSON."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser()
        self.tasks: list[Task] = []
        self._next_id = 1
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except json.JSONDecodeError as exc:
            raise TodoError(f"{self.path} is not valid JSON: {exc}") from exc
        except OSError as exc:
            raise TodoError(f"could not read {self.path}: {exc}") from exc

        if not isinstance(data, dict):
            raise TodoError(f"{self.path} must contain a JSON object")

        self.tasks = [Task.from_dict(item) for item in data.get("tasks", [])]
        highest = max((task.id for task in self.tasks), default=0)
        self._next_id = max(int(data.get("next_id", 1)), highest + 1)

    def save(self) -> None:
        payload = {
            "next_id": self._next_id,
            "tasks": [task.to_dict() for task in self.tasks],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=self.path.name + ".",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                json.dump(payload, handle, indent=2)
                handle.write("\n")
            os.replace(handle.name, self.path)
        except OSError as exc:
            Path(handle.name).unlink(missing_ok=True)
            raise TodoError(f"could not write {self.path}: {exc}") from exc

    # -- queries ---------------------------------------------------------

    def get(self, task_id: int) -> Task:
        for task in self.tasks:
            if task.id == task_id:
                return task
        raise TodoError(f"no task with id {task_id}")

    def add(self, text: str, priority: str, due: str | None) -> Task:
        task = Task(id=self._next_id, text=text, priority=priority, due=due)
        self.tasks.append(task)
        self._next_id += 1
        self.save()
        return task

    def pending(self) -> list[Task]:
        return [task for task in self.tasks if not task.done]

    def is_overdue(self, task: Task) -> bool:
        if not task.due or task.done:
            return False
        return date.fromisoformat(task.due) < date.today()


# -- formatting ----------------------------------------------------------


def parse_due(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}, expected YYYY-MM-DD") from exc


def format_task(task: Task, overdue: bool = False) -> str:
    mark = "x" if task.done else " "
    line = f"[{mark}] {task.id:>3}. {task.text}"
    details = [task.priority]
    if task.due:
        details.append(f"due {task.due}" + (" (overdue)" if overdue else ""))
    return f"{line}  ({', '.join(details)})"


def print_tasks(tasks: Iterable[Task], store: TaskStore, empty_message: str) -> None:
    tasks = list(tasks)
    if not tasks:
        print(empty_message)
        return
    for task in tasks:
        print(format_task(task, overdue=store.is_overdue(task)))


def sort_key(task: Task) -> tuple[int, int, int]:
    """Pending first, then high priority, then oldest id."""
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    return (1 if task.done else 0, priority_rank.get(task.priority, 1), task.id)


# -- commands ------------------------------------------------------------


def cmd_add(args: argparse.Namespace, store: TaskStore) -> int:
    text = args.text.strip()
    if not text:
        raise TodoError("task text cannot be empty")
    task = store.add(text, args.priority, args.due)
    print(f"Added task {task.id}: {task.text}")
    return 0


def cmd_list(args: argparse.Namespace, store: TaskStore) -> int:
    tasks = sorted(store.tasks, key=sort_key)
    if args.status == "pending":
        tasks = [task for task in tasks if not task.done]
    elif args.status == "done":
        tasks = [task for task in tasks if task.done]

    if args.priority:
        tasks = [task for task in tasks if task.priority == args.priority]

    if args.search:
        needle = args.search.lower()
        tasks = [task for task in tasks if needle in task.text.lower()]

    print_tasks(tasks, store, "Nothing to show.")
    if tasks:
        remaining = len(store.pending())
        print(f"\n{remaining} pending, {len(store.tasks) - remaining} completed.")
    return 0


def cmd_done(args: argparse.Namespace, store: TaskStore) -> int:
    task = store.get(args.id)
    if task.done:
        print(f"Task {task.id} is already done.")
        return 0
    task.done = True
    task.completed = datetime.now().isoformat(timespec="seconds")
    store.save()
    print(f"Completed task {task.id}: {task.text}")
    return 0


def cmd_undone(args: argparse.Namespace, store: TaskStore) -> int:
    task = store.get(args.id)
    if not task.done:
        print(f"Task {task.id} is already open.")
        return 0
    task.done = False
    task.completed = None
    store.save()
    print(f"Reopened task {task.id}: {task.text}")
    return 0


def cmd_edit(args: argparse.Namespace, store: TaskStore) -> int:
    task = store.get(args.id)
    changed = False
    if args.text is not None:
        text = args.text.strip()
        if not text:
            raise TodoError("task text cannot be empty")
        task.text = text
        changed = True
    if args.priority is not None:
        task.priority = args.priority
        changed = True
    if args.due is not None:
        task.due = args.due
        changed = True
    if not changed:
        raise TodoError("nothing to change: pass --text, --priority or --due")
    store.save()
    print(f"Updated task {task.id}: {format_task(task)}")
    return 0


def cmd_remove(args: argparse.Namespace, store: TaskStore) -> int:
    task = store.get(args.id)
    store.tasks = [item for item in store.tasks if item.id != task.id]
    store.save()
    print(f"Removed task {task.id}: {task.text}")
    return 0


def cmd_clear(args: argparse.Namespace, store: TaskStore) -> int:
    targets = [task for task in store.tasks if task.done] if args.done else list(store.tasks)
    if not targets:
        print("Nothing to clear.")
        return 0
    if not args.yes:
        label = "completed task(s)" if args.done else "task(s)"
        answer = input(f"Delete {len(targets)} {label}? [y/N] ").strip().lower()
        if answer not in {"y", "yes"}:
            print("Cancelled.")
            return 1
    keep = {task.id for task in targets}
    store.tasks = [task for task in store.tasks if task.id not in keep]
    store.save()
    print(f"Cleared {len(targets)} task(s).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="todo",
        description="A terminal-based task manager with persistent JSON storage.",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_STORE,
        help=f"path to the JSON store (default: {DEFAULT_STORE})",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add = subparsers.add_parser("add", help="add a new task")
    add.add_argument("text", help="what needs doing")
    add.add_argument("-p", "--priority", choices=PRIORITIES, default="medium")
    add.add_argument("-d", "--due", type=parse_due, help="due date as YYYY-MM-DD")
    add.set_defaults(func=cmd_add)

    listing = subparsers.add_parser("list", help="list tasks")
    listing.add_argument(
        "-s",
        "--status",
        choices=("all", "pending", "done"),
        default="all",
        help="show only tasks in this state",
    )
    listing.add_argument("-p", "--priority", choices=PRIORITIES)
    listing.add_argument("-q", "--search", help="filter by text")
    listing.set_defaults(func=cmd_list)

    done = subparsers.add_parser("done", help="mark a task as done")
    done.add_argument("id", type=int)
    done.set_defaults(func=cmd_done)

    undone = subparsers.add_parser("undone", help="reopen a completed task")
    undone.add_argument("id", type=int)
    undone.set_defaults(func=cmd_undone)

    edit = subparsers.add_parser("edit", help="change a task")
    edit.add_argument("id", type=int)
    edit.add_argument("-t", "--text")
    edit.add_argument("-p", "--priority", choices=PRIORITIES)
    edit.add_argument("-d", "--due", type=parse_due)
    edit.set_defaults(func=cmd_edit)

    remove = subparsers.add_parser("remove", help="delete a task")
    remove.add_argument("id", type=int)
    remove.set_defaults(func=cmd_remove)

    clear = subparsers.add_parser("clear", help="delete tasks")
    clear.add_argument("--done", action="store_true", help="only delete completed tasks")
    clear.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    clear.set_defaults(func=cmd_clear)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        store = TaskStore(args.file)
        return args.func(args, store)
    except TodoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
