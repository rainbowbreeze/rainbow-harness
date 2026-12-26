#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime
import json
import os
import re
import sys
import tempfile
from typing import Final, Literal
import unicodedata


TodoSource = Literal["email", "user-command", "unknown"]
TodoItem = dict[str, str]

VALID_SOURCES: Final[tuple[TodoSource, ...]] = ("email", "user-command", "unknown")
REQUIRED_FIELDS: Final[tuple[str, ...]] = ("slug", "title", "description", "source")


class TodoArgs(argparse.Namespace):
    command: Literal["add", "remove", "update", "query"]
    title: str | None
    description: str | None
    source: TodoSource | None
    due_date: str | None
    slug: str


def lint_todos(data: object) -> list[str]:
    """Core linting logic that checks an in-memory list of todos for consistency."""
    errors: list[str] = []
    if not isinstance(data, list):
        return [f"Database must be a JSON array, got {type(data).__name__}"]

    slugs: set[str] = set()

    for i, todo in enumerate(data):
        if not isinstance(todo, dict):
            errors.append(f"Todo at index {i} is not an object.")
            continue

        todo_dict: dict[str, object] = {str(k): v for k, v in todo.items()}
        for field in REQUIRED_FIELDS:
            val = todo_dict.get(field)
            if not val or not str(val).strip():
                errors.append(f"Todo at index {i} is missing or has empty required field: '{field}'")

        raw_slug = todo_dict.get("slug", "")
        slug = str(raw_slug) if raw_slug else ""

        if slug:
            if slug in slugs:
                errors.append(f"Duplicate slug found: '{slug}' at index {i}")
            slugs.add(slug)

        # Check source validity
        source = todo_dict.get("source")
        if source and source not in VALID_SOURCES:
            errors.append(
                f"Todo at index {i} has invalid source '{source}'. Must be one of: email, user-command, unknown."
            )

        # Check due date logical consistency
        due_date = todo_dict.get("due_date")
        if due_date:
            if not isinstance(due_date, str):
                errors.append(f"Todo at index {i} has invalid due_date format: '{due_date}'. Expected YYYY-MM-DD.")
            else:
                try:
                    datetime.strptime(due_date, "%Y-%m-%d")
                except ValueError:
                    errors.append(f"Todo at index {i} has invalid due_date format: '{due_date}'. Expected YYYY-MM-DD.")

    return errors


def generate_slug(title: str, creation_date: str) -> str:
    """Generate a kebab-case ASCII slug from creation date (YYYYMMDD) and title."""
    date_formatted = creation_date.replace("-", "")
    # Decompose accented characters (e.g., àèéìòù -> aeeiou) before stripping non-ASCII.
    normalized = unicodedata.normalize("NFKD", title)
    ascii_title = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    title_slug = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")
    return f"{date_formatted}-{title_slug}"


def get_db_path() -> str:
    """Determine the database path based on the BRAIN_TODOSDB_PATH env var."""
    base_path = os.environ.get("BRAIN_TODOSDB_PATH")
    if not base_path:
        print("Error: BRAIN_TODOSDB_PATH environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    return os.path.join(base_path, "todos.json")


def load_todos(db_path: str) -> list[TodoItem]:
    """Load todos from the JSON file, failing closed on corruption or I/O errors."""
    if not os.path.exists(db_path):
        return []

    try:
        with open(db_path, "r", encoding="utf-8") as f:
            raw: object = json.load(f)
    except json.JSONDecodeError as exc:
        print(
            f"Error: The file '{db_path}' contains invalid JSON ({exc}). Aborting to prevent data loss.",
            file=sys.stderr,
        )
        sys.exit(1)
    except OSError as exc:
        print(f"Error: Unable to read '{db_path}': {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(raw, list):
        print(
            f"Error: Expected a JSON array in '{db_path}', got {type(raw).__name__}. Aborting to prevent data loss.",
            file=sys.stderr,
        )
        sys.exit(1)

    result: list[TodoItem] = []
    for item in raw:
        if isinstance(item, dict):
            result.append({str(k): str(v) for k, v in item.items() if v is not None})
    return result


def save_todos(db_path: str, todos: Sequence[TodoItem]) -> None:
    """Atomically save todos to the JSON file after linting them for consistency."""
    todo_list = list(todos)
    errors = lint_todos(todo_list)
    if errors:
        print("Error: In-memory database failed consistency linting. Aborting save.", file=sys.stderr)
        for err in errors:
            print(f" - {err}", file=sys.stderr)
        sys.exit(1)

    parent_dir = os.path.dirname(db_path) or "."
    tmp_path: str | None = None
    try:
        os.makedirs(parent_dir, exist_ok=True)
        # Write to a temporary file in the same directory and atomically replace db_path.
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent_dir,
            prefix=".todos.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(todo_list, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, db_path)
    except OSError as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        print(f"Error: Unable to write '{db_path}': {exc}", file=sys.stderr)
        sys.exit(1)


def cmd_add(args: TodoArgs) -> None:
    """Handle the 'add' operation mode."""
    if args.due_date:
        try:
            datetime.strptime(args.due_date, "%Y-%m-%d")
        except ValueError:
            print("Error: due-date must be strictly in YYYY-MM-DD format.", file=sys.stderr)
            sys.exit(1)

    if args.title is None or args.description is None or args.source is None:
        print("Error: --title, --description, and --source are required.", file=sys.stderr)
        sys.exit(1)

    db_path = get_db_path()
    todos = load_todos(db_path)

    creation_date = datetime.now().strftime("%Y-%m-%d")
    slug = generate_slug(args.title, creation_date)

    for todo in todos:
        if todo.get("slug") == slug:
            print(f"Error: Todo already exists (matching slug). Slug: {todo.get('slug')}", file=sys.stderr)
            sys.exit(1)

    new_todo: TodoItem = {
        "slug": slug,
        "title": args.title,
        "description": args.description,
        "source": args.source,
    }

    if args.due_date:
        new_todo["due_date"] = args.due_date

    todos.append(new_todo)
    save_todos(db_path, todos)
    print(f"Todo was added successfully. Slug: {slug}")


def cmd_remove(args: TodoArgs) -> None:
    """Handle the 'remove' operation mode."""
    db_path = get_db_path()
    todos = load_todos(db_path)

    target_slug = args.slug

    initial_count = len(todos)
    todos = [t for t in todos if t.get("slug") != target_slug]

    if len(todos) == initial_count:
        print(f"Error: Todo with slug '{target_slug}' could not be found.", file=sys.stderr)
        sys.exit(1)

    save_todos(db_path, todos)
    print(f"Todo '{target_slug}' successfully removed (completed).")


def cmd_update(args: TodoArgs) -> None:
    """Handle the 'update' operation mode."""
    if (
        args.title is None
        and args.description is None
        and args.due_date is None
        and args.source is None
    ):
        print(
            "Error: At least one field (--title, --description, --due-date, or --source) must be provided to update.",
            file=sys.stderr,
        )
        sys.exit(1)

    db_path = get_db_path()
    todos = load_todos(db_path)

    target_slug = args.slug
    found = False

    for todo in todos:
        if todo.get("slug") == target_slug:
            if args.title is not None:
                todo["title"] = args.title
            if args.description is not None:
                todo["description"] = args.description
            if args.due_date is not None:
                if args.due_date == "":
                    todo.pop("due_date", None)
                else:
                    try:
                        datetime.strptime(args.due_date, "%Y-%m-%d")
                        todo["due_date"] = args.due_date
                    except ValueError:
                        print("Error: due-date must be strictly in YYYY-MM-DD format.", file=sys.stderr)
                        sys.exit(1)
            if args.source is not None:
                if args.source not in VALID_SOURCES:
                    print(
                        f"Error: invalid source '{args.source}'. Must be one of: email, user-command, unknown.",
                        file=sys.stderr,
                    )
                    sys.exit(1)
                todo["source"] = args.source

            found = True
            break

    if not found:
        print(f"Error: Todo with slug '{target_slug}' could not be found.", file=sys.stderr)
        sys.exit(1)

    save_todos(db_path, todos)
    print(f"Todo '{target_slug}' successfully updated.")


def cmd_query(args: TodoArgs) -> None:
    """Handle the 'query' operation mode."""
    db_path = get_db_path()
    todos = load_todos(db_path)

    matching_todos: list[TodoItem] = []
    for todo in todos:
        match = True
        if args.source and todo.get("source") != args.source:
            match = False

        if match:
            matching_todos.append(todo)

    # Output JSON directly to stdout
    print(json.dumps(matching_todos, indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Todos Manager CLI")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 'add' command
    parser_add = subparsers.add_parser("add", help="Add a new todo")
    parser_add.add_argument("--title", required=True, help="Title of the todo")
    parser_add.add_argument("--description", required=True, help="Description of the todo")
    parser_add.add_argument("--source", required=True, choices=list(VALID_SOURCES), help="Source of the todo")
    parser_add.add_argument("--due-date", required=False, default=None, help="Due date (YYYY-MM-DD)")

    # 'remove' command
    parser_remove = subparsers.add_parser("remove", help="Remove (complete) a todo")
    parser_remove.add_argument("--slug", required=True, help="Target slug to remove")

    # 'update' command
    parser_update = subparsers.add_parser("update", help="Update an existing todo")
    parser_update.add_argument("--slug", required=True, help="Target slug to update")
    parser_update.add_argument("--title", required=False, default=None, help="New title")
    parser_update.add_argument("--description", required=False, default=None, help="New description")
    parser_update.add_argument(
        "--due-date", required=False, default=None, help="New due date (YYYY-MM-DD) or empty string to clear"
    )
    parser_update.add_argument("--source", required=False, default=None, choices=list(VALID_SOURCES), help="New source")

    # 'query' command
    parser_query = subparsers.add_parser("query", help="Query todos")
    parser_query.add_argument(
        "--source", required=False, default=None, choices=list(VALID_SOURCES), help="Filter by source"
    )

    args = parser.parse_args(namespace=TodoArgs())
    if args.command == "add":
        cmd_add(args)
    elif args.command == "remove":
        cmd_remove(args)
    elif args.command == "update":
        cmd_update(args)
    elif args.command == "query":
        cmd_query(args)


if __name__ == "__main__":
    main()
