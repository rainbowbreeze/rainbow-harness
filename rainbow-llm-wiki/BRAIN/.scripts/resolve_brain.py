#!/usr/bin/env python3
"""Path resolution helpers for Rainbow LLM Wiki scripts."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))


def get_wiki_dir(explicit_dir: str | os.PathLike[str] | None = None) -> str:
    """Resolves the Data Plane wiki directory.

    Precedence:
      1. Explicit explicit_dir argument (for programmatic callers and tests)
      2. Explicit RAINBOW_WIKI_PATH environment variable (full path to the wiki root)
      3. Parent directory when executing from inside <wiki>/.scripts

    Raises RuntimeError / FileNotFoundError if the directory cannot be resolved or does not exist.
    """
    wiki_dir: str

    if explicit_dir is not None and str(explicit_dir).strip() != "":
        wiki_dir = os.path.abspath(str(explicit_dir).strip())
    elif os.environ.get("RAINBOW_WIKI_PATH", "").strip() != "":
        wiki_dir = os.path.abspath(os.environ["RAINBOW_WIKI_PATH"].strip())
    elif os.path.basename(_THIS_DIR) == ".scripts":
        wiki_dir = os.path.abspath(os.path.join(_THIS_DIR, ".."))
    else:
        raise RuntimeError(
            "RAINBOW_WIKI_PATH environment variable is not set. "
            "Set RAINBOW_WIKI_PATH to the dedicated wiki directory."
        )

    if not os.path.exists(wiki_dir):
        raise FileNotFoundError(f"Wiki directory does not exist at: {wiki_dir}")

    return wiki_dir


def get_workspace_root(wiki_dir: str | os.PathLike[str] | None = None) -> str:
    """Resolves the Execution Plane workspace root (which may differ from wiki_dir's parent)."""
    resolved_wiki_dir = os.path.abspath(str(wiki_dir)) if wiki_dir else get_wiki_dir()
    candidates: list[str] = []

    workspace_env = os.environ.get("WORKSPACE_ROOT", "").strip()
    if workspace_env:
        candidates.append(os.path.abspath(workspace_env))

    hermes_env = os.environ.get("HERMES_HOME", "").strip()
    if hermes_env:
        candidates.append(os.path.abspath(hermes_env))

    candidates.append(os.getcwd())
    candidates.append(os.path.abspath(os.path.join(resolved_wiki_dir, "..")))

    for directory in candidates:
        base = Path(directory)
        if (base / "version.json").exists() or (base / "AGENTS.md").exists():
            return directory

    return os.path.abspath(os.path.join(resolved_wiki_dir, ".."))
