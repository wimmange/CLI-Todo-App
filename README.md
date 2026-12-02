# CLI Todo App

A terminal-based task manager with persistent JSON storage, built in Python.

Tasks live in a single JSON file (`~/.todo.json` by default) that is rewritten
atomically, so an interrupted run never leaves a half-written file behind.
No dependencies beyond the Python 3 standard library.

## Usage

```bash
python3 main.py add "Buy milk" --priority high --due 2026-12-05
python3 main.py add "Write release notes"
python3 main.py list
```

```
[ ]   1. Buy milk  (high, due 2026-12-05)
[ ]   2. Write release notes  (medium)

2 pending, 0 completed.
```

## Commands

| Command | What it does |
| --- | --- |
| `add TEXT [-p PRIORITY] [-d YYYY-MM-DD]` | Add a task (`low`, `medium`, `high`; default `medium`) |
| `list [-s all\|pending\|done] [-p PRIORITY] [-q TEXT]` | Show tasks, pending first, then by priority |
| `done ID` | Mark a task as done |
| `undone ID` | Reopen a completed task |
| `edit ID [-t TEXT] [-p PRIORITY] [-d YYYY-MM-DD]` | Change a task |
| `remove ID` | Delete a task |
| `clear [--done] [-y]` | Delete all tasks, or only completed ones |

Overdue pending tasks are flagged in the listing:

```
[ ]   3. Pay invoice  (high, due 2026-11-30 (overdue))
```

## Store location

Pass `--file` before the subcommand to use another store:

```bash
python3 main.py --file ./work.json add "Review PR 42"
```

The JSON file looks like this:

```json
{
  "next_id": 3,
  "tasks": [
    {
      "id": 1,
      "text": "Buy milk",
      "done": false,
      "priority": "high",
      "due": "2026-12-05",
      "created": "2026-12-02T10:15:00",
      "completed": null
    }
  ]
}
```

## Requirements

Python 3.9 or newer (uses `from __future__ import annotations` for the
`X | None` type hints).
