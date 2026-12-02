#!/usr/bin/env python3
"""A terminal-based task manager with persistent JSON storage.

Tasks are kept in a single JSON file (``~/.todo.json`` by default) that is
rewritten atomically, so an interrupted run never leaves a half-written file
behind.

Usage:
    python main.py add "Buy milk" --priority high --due 2026-12-05 --tag home
    python main.py add "Stand-up notes" --repeat weekly
    python main.py list --tag home
    python main.py done 1
    python main.py ui
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

__version__ = "1.0.0"

DEFAULT_STORE = Path.home() / ".todo.json"
PRIORITIES = ("low", "medium", "high")
REPEATS = ("daily", "weekly", "monthly")


class TodoError(Exception):
    """Raised for problems the user can fix (bad id, unreadable file, ...)."""


def normalise_tags(values: Iterable[str]) -> list[str]:
    """Split comma separated tag arguments, strip a leading '#' and dedupe."""
    tags: list[str] = []
    seen: set[str] = set()
    for value in values:
        for piece in value.split(","):
            cleaned = piece.strip().lstrip("#").replace(" ", "-")
            if not cleaned:
                raise TodoError("tags cannot be empty")
            key = cleaned.lower()
            if key not in seen:
                seen.add(key)
                tags.append(cleaned)
    return tags


@dataclass
class Task:
    id: int
    text: str
    done: bool = False
    priority: str = "medium"
    due: str | None = None
    tags: list[str] = field(default_factory=list)
    repeat: str | None = None
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    completed: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Task":
        tags = raw.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        return cls(
            id=int(raw["id"]),
            text=str(raw["text"]),
            done=bool(raw.get("done", False)),
            priority=raw.get("priority", "medium"),
            due=raw.get("due"),
            tags=[str(tag) for tag in tags],
            repeat=raw.get("repeat"),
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

    def add(
        self,
        text: str,
        priority: str = "medium",
        due: str | None = None,
        tags: list[str] | None = None,
        repeat: str | None = None,
    ) -> Task:
        task = Task(
            id=self._next_id,
            text=text,
            priority=priority,
            due=due,
            tags=list(tags or []),
            repeat=repeat,
        )
        self.tasks.append(task)
        self._next_id += 1
        self.save()
        return task

    def pending(self) -> list[Task]:
        return [task for task in self.tasks if not task.done]

    def known_tags(self) -> list[str]:
        seen: dict[str, str] = {}
        for task in self.tasks:
            for tag in task.tags:
                seen.setdefault(tag.lower(), tag)
        return sorted(seen.values(), key=str.lower)

    def is_overdue(self, task: Task) -> bool:
        if not task.due or task.done:
            return False
        return date.fromisoformat(task.due) < date.today()


# -- recurrence ----------------------------------------------------------


def parse_due(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}, expected YYYY-MM-DD") from exc


def add_months(day: date, months: int) -> date:
    """Add whole months, clamping to the last day (31 Jan + 1 month = 28/29 Feb)."""
    index = day.month - 1 + months
    year = day.year + index // 12
    month = index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def advance(day: date, repeat: str) -> date:
    if repeat == "daily":
        return day + timedelta(days=1)
    if repeat == "weekly":
        return day + timedelta(days=7)
    return add_months(day, 1)


def next_due(due: str | None, repeat: str, today: date | None = None) -> str:
    """First occurrence after today, walking forward from the current due date."""
    today = today or date.today()
    try:
        current = date.fromisoformat(due) if due else today
    except ValueError as exc:
        raise TodoError(f"cannot repeat task with invalid due date {due!r}") from exc
    for _ in range(1000):
        current = advance(current, repeat)
        if current > today:
            break
    return current.isoformat()


# -- formatting ----------------------------------------------------------


def format_task(task: Task, overdue: bool = False) -> str:
    mark = "x" if task.done else " "
    line = f"[{mark}] {task.id:>3}. {task.text}"
    details = [task.priority]
    if task.due:
        details.append(f"due {task.due}" + (" (overdue)" if overdue else ""))
    if task.repeat:
        details.append(f"repeats {task.repeat}")
    if task.tags:
        details.append(" ".join(f"#{tag}" for tag in task.tags))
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
    tags = normalise_tags(args.tag or [])
    task = store.add(text, args.priority, args.due, tags=tags, repeat=args.repeat)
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

    if args.tag:
        wanted = {tag.lower() for tag in normalise_tags(args.tag)}
        tasks = [
            task
            for task in tasks
            if wanted.issubset({tag.lower() for tag in task.tags})
        ]

    if args.search:
        needle = args.search.lower()
        tasks = [task for task in tasks if needle in task.text.lower()]

    print_tasks(tasks, store, "Nothing to show.")
    if tasks:
        remaining = len(store.pending())
        print(f"\n{remaining} pending, {len(store.tasks) - remaining} completed.")
    known = store.known_tags()
    if known:
        print("Tags: " + "  ".join(f"#{tag}" for tag in known))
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
    if task.repeat:
        due = next_due(task.due, task.repeat)
        follow_up = store.add(task.text, task.priority, due, tags=list(task.tags), repeat=task.repeat)
        print(f"Next {task.repeat} occurrence scheduled as task {follow_up.id} (due {due}).")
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
    if args.tag is not None:
        task.tags = normalise_tags(args.tag)
        changed = True
    if args.add_tag:
        existing = {tag.lower() for tag in task.tags}
        for tag in normalise_tags(args.add_tag):
            if tag.lower() not in existing:
                task.tags.append(tag)
                existing.add(tag.lower())
        changed = True
    if args.remove_tag:
        drop = {tag.lower() for tag in normalise_tags(args.remove_tag)}
        task.tags = [tag for tag in task.tags if tag.lower() not in drop]
        changed = True
    if args.repeat is not None:
        task.repeat = None if args.repeat == "none" else args.repeat
        changed = True
    if not changed:
        raise TodoError("nothing to change: pass --text, --priority, --due, --tag or --repeat")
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


UI_HELP = "a <text> add   d <id> done   u <id> reopen   x <id> delete   q quit"


def cmd_ui(args: argparse.Namespace, store: TaskStore) -> int:
    """Interactive loop; falls back to plain output when piped."""
    while True:
        if sys.stdout.isatty():
            sys.stdout.write("\033[2J\033[H")
        pending = len(store.pending())
        print(f"Todo — {pending} pending, {len(store.tasks) - pending} done")
        print()
        print_tasks(sorted(store.tasks, key=sort_key), store, "  (nothing yet)")
        print()
        print(UI_HELP)
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        command, _, rest = line.partition(" ")
        rest = rest.strip()
        if command in {"q", "quit", "exit"}:
            return 0
        try:
            if command in {"a", "add"}:
                if not rest:
                    raise TodoError("usage: a <text>")
                task = store.add(rest, "medium", None)
                print(f"Added task {task.id}.")
            elif command in {"d", "done", "u", "undone", "x", "rm", "remove"}:
                if not rest.isdigit():
                    raise TodoError("that command needs a task id")
                task_id = int(rest)
                if command in {"d", "done"}:
                    cmd_done(argparse.Namespace(id=task_id), store)
                elif command in {"u", "undone"}:
                    cmd_undone(argparse.Namespace(id=task_id), store)
                else:
                    cmd_remove(argparse.Namespace(id=task_id), store)
            else:
                raise TodoError(f"unknown command {command!r}")
        except (TodoError, ValueError) as exc:
            print(f"error: {exc}")
        if not sys.stdin.isatty():
            continue
        print()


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
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add = subparsers.add_parser("add", help="add a new task")
    add.add_argument("text", help="what needs doing")
    add.add_argument("-p", "--priority", choices=PRIORITIES, default="medium")
    add.add_argument("-d", "--due", type=parse_due, help="due date as YYYY-MM-DD")
    add.add_argument("--tag", action="append", help="tag it (repeatable, comma separated)")
    add.add_argument("-r", "--repeat", choices=REPEATS, help="reschedule on completion")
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
    listing.add_argument("--tag", action="append", help="only tasks carrying these tags")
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
    edit.add_argument("--tag", action="append", help="replace the tag list")
    edit.add_argument("--add-tag", action="append", help="add tags")
    edit.add_argument("--remove-tag", action="append", help="remove tags")
    edit.add_argument("-r", "--repeat", choices=REPEATS + ("none",), help="'none' clears it")
    edit.set_defaults(func=cmd_edit)

    remove = subparsers.add_parser("remove", help="delete a task")
    remove.add_argument("id", type=int)
    remove.set_defaults(func=cmd_remove)

    clear = subparsers.add_parser("clear", help="delete tasks")
    clear.add_argument("--done", action="store_true", help="only delete completed tasks")
    clear.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    clear.set_defaults(func=cmd_clear)

    ui = subparsers.add_parser("ui", help="browse and edit tasks interactively")
    ui.set_defaults(func=cmd_ui)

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
