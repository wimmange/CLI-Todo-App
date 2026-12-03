# CLI Todo App

A terminal-based task manager with persistent JSON storage, built in Python.

Tasks live in a single JSON file (`~/.todo.json` by default) that is rewritten
atomically, so an interrupted run never leaves a half-written file behind.
No dependencies beyond the Python 3 standard library.

## Install

```bash
git clone https://github.com/wimmange/CLI-Todo-App.git
cd CLI-Todo-App
chmod +x main.py
```

Optionally put it on your `PATH` as `todo`:

```bash
mkdir -p ~/bin
ln -sf "$PWD/main.py" ~/bin/todo
# add to ~/.bashrc or ~/.zshrc if ~/bin isn't already on PATH:
export PATH="$HOME/bin:$PATH"
alias t='todo list'
```

## Usage

```bash
python3 main.py add "Buy milk" --priority high --due 2026-12-05 --tag home
python3 main.py add "Stand-up notes" --repeat weekly --tag work
python3 main.py list
python3 main.py done 1
```

```
[ ]   1. Buy milk  (high, due 2026-12-05, #home)
[ ]   2. Stand-up notes  (medium, repeats weekly, #work)

2 pending, 0 completed.
Tags: #home  #work
```

## Commands

| Command | What it does |
| --- | --- |
| `add TEXT [-p PRIORITY] [-d YYYY-MM-DD] [--tag TAG] [-r REPEAT]` | Add a task (`low`, `medium`, `high`; default `medium`) |
| `list [-s all\|pending\|done] [-p PRIORITY] [--tag TAG] [-q TEXT]` | Show tasks, pending first, then by priority |
| `done ID` | Mark a task as done (a repeating task is rescheduled) |
| `undone ID` | Reopen a completed task |
| `edit ID [-t TEXT] [-p PRIORITY] [-d YYYY-MM-DD] [--tag TAG] [--add-tag TAG] [--remove-tag TAG] [-r REPEAT\|none]` | Change a task |
| `remove ID` | Delete a task |
| `clear [--done] [-y]` | Delete all tasks, or only completed ones |
| `ui` | Interactive mode (add, complete, delete without retyping commands) |

`--version` prints the version. Overdue pending tasks are flagged:

```
[ ]   3. Pay invoice  (high, due 2026-11-30 (overdue), #money)
```

## Tags

`--tag` is repeatable and accepts comma separated values; a leading `#` is
optional, so `--tag home,errands` and `--tag '#home' --tag errands` are the
same. `list --tag errands` shows tasks carrying every tag given, and matching
is case-insensitive.

In `edit`, `--tag` replaces the whole tag list, while `--add-tag` and
`--remove-tag` change it incrementally.

## Recurring tasks

Add `--repeat daily`, `weekly` or `monthly`. Completing the task marks the
original done and appends the next occurrence with an advanced due date:

```bash
python3 main.py add "Water the plants" --repeat weekly
python3 main.py done 4
# Completed task 4: Water the plants
# Next weekly occurrence scheduled as task 5 (due 2026-12-09).
```

The next date is always the first occurrence after today, so finishing an
overdue chore doesn't create a chain of past-due copies. Monthly repeats clamp
to the end of short months (`2026-01-31` repeats on `2026-02-28`). `edit ID -r
none` stops a task from repeating.

## Interactive mode

```bash
python3 main.py ui
```

```
Todo — 2 pending, 0 done

[ ]   1. Buy milk  (high, due 2026-12-05, #home)
[ ]   2. Stand-up notes  (medium, repeats weekly, #work)

a <text> add   d <id> done   u <id> reopen   x <id> delete   q quit
>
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
      "tags": ["home"],
      "repeat": null,
      "created": "2026-12-02T10:15:00",
      "completed": null
    }
  ]
}
```

Task files written by earlier versions (without `tags` or `repeat`) load
unchanged.

## Requirements

Python 3.9 or newer (uses `from __future__ import annotations` for the
`X | None` type hints).

## License

MIT — Copyright © 2026 [Wim Mangé](https://github.com/wimmange). See [LICENSE](LICENSE).
