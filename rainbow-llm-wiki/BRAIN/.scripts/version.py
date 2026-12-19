#!/usr/bin/env python3
"""Zero-dependency version tracking and update checker utility for Rainbow LLM Wiki.

Reads the installed version from ${RAINBOW_WIKI_PATH}/.version and workspace version.json,
and checks upstream GitHub (against update_channel, default "main") unless --offline/--no-check is passed.
"""

from __future__ import annotations

import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

sys.dont_write_bytecode = True

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from resolve_brain import get_wiki_dir, get_workspace_root  # noqa: E402

_NUMERIC_RE = re.compile(r"^\d+\Z")


def parse_semver(version_str: Any) -> dict[str, Any]:
    """Parses a SemVer string into {major, minor, patch, preRelease, valid}."""
    invalid = {"major": 0, "minor": 0, "patch": 0, "preRelease": "", "valid": False}
    try:
        if not version_str or not isinstance(version_str, str):
            return invalid
        clean_str = re.sub(r"^v", "", version_str.strip()).split("+", 1)[0]
        if "-" in clean_str:
            core, pre_release = clean_str.split("-", 1)
        else:
            core, pre_release = clean_str, ""

        raw_parts = core.split(".")
        if not raw_parts or not raw_parts[0]:
            return invalid

        parsed_parts: list[int] = []
        for idx, part in enumerate(raw_parts):
            m = re.match(r"^\s*([+-]?\d+)", part)
            if m:
                parsed_parts.append(int(m.group(1)))
            elif idx == 0:
                return invalid
            else:
                parsed_parts.append(0)

        return {
            "major": parsed_parts[0] if len(parsed_parts) > 0 else 0,
            "minor": parsed_parts[1] if len(parsed_parts) > 1 else 0,
            "patch": parsed_parts[2] if len(parsed_parts) > 2 else 0,
            "preRelease": pre_release,
            "valid": True,
        }
    except Exception:
        return invalid


def compare_semver(v1: Any, v2: Any) -> int:
    """Compares two SemVer 2.0.0 version strings (including numeric pre-release identifiers).

    Returns 1 if v1 > v2, -1 if v1 < v2, 0 if v1 == v2.
    """
    p1 = parse_semver(v1)
    p2 = parse_semver(v2)

    if p1["major"] != p2["major"]:
        return 1 if p1["major"] > p2["major"] else -1
    if p1["minor"] != p2["minor"]:
        return 1 if p1["minor"] > p2["minor"] else -1
    if p1["patch"] != p2["patch"]:
        return 1 if p1["patch"] > p2["patch"] else -1

    pre1 = p1["preRelease"]
    pre2 = p2["preRelease"]

    # Absence of pre-release has higher precedence than a pre-release
    if pre1 == "" and pre2 != "":
        return 1
    if pre1 != "" and pre2 == "":
        return -1
    if pre1 == pre2:
        return 0

    # SemVer 2.0.0 §11.4 dot-separated pre-release comparison
    ids1 = pre1.split(".")
    ids2 = pre2.split(".")
    max_len = max(len(ids1), len(ids2))

    for i in range(max_len):
        if i >= len(ids1):
            return -1
        if i >= len(ids2):
            return 1
        a = ids1[i]
        b = ids2[i]
        if a == b:
            continue

        a_num = bool(_NUMERIC_RE.match(a))
        b_num = bool(_NUMERIC_RE.match(b))
        if a_num and b_num:
            return 1 if int(a) > int(b) else -1
        # Numeric identifiers always have lower precedence than non-numeric identifiers
        if a_num != b_num:
            return -1 if a_num else 1
        return 1 if a > b else -1

    return 0


def get_installed_version(
    explicit_wiki_dir: str | None = None,
    explicit_workspace_root: str | None = None,
) -> dict[str, Any]:
    """Reads local installed version info from ${RAINBOW_WIKI_PATH}/.version or version.json."""
    wiki_dir = get_wiki_dir(explicit_wiki_dir)
    workspace_root = explicit_workspace_root or get_workspace_root(wiki_dir)

    result: dict[str, Any] = {
        "version": "0.0.0",
        "isLegacy": False,
        "installedAt": None,
        "upstream": "rainbowbreeze/rainbow-harness",
        "ref": "main",
        "updateChannel": "main",
        "source": "unknown",
    }

    version_file_path = os.path.join(wiki_dir, ".version")
    try:
        if os.path.exists(version_file_path):
            with open(version_file_path, "r", encoding="utf-8") as fh:
                parsed = json.load(fh)
            if isinstance(parsed, dict) and parsed.get("version"):
                result["version"] = parsed["version"]
                result["installedAt"] = parsed.get("installed_at") or None
                result["upstream"] = parsed.get("upstream") or result["upstream"]
                result["ref"] = parsed.get("ref") or result["ref"]
                result["updateChannel"] = parsed.get("update_channel") or "main"
                result["source"] = ".version"
                return result
    except Exception as err:
        print(f"⚠️ Warning reading {version_file_path}: {err}", file=sys.stderr)

    version_json_path = os.path.join(workspace_root, "version.json")
    try:
        if os.path.exists(version_json_path):
            with open(version_json_path, "r", encoding="utf-8") as fh:
                parsed = json.load(fh)
            if isinstance(parsed, dict) and parsed.get("version"):
                result["version"] = parsed["version"]
                result["source"] = "version.json"
                result["isLegacy"] = True
                return result
    except Exception as err:
        print(f"⚠️ Warning reading {version_json_path}: {err}", file=sys.stderr)

    result["isLegacy"] = True
    return result


def resolve_check_ref(
    installed: dict[str, Any], explicit_ref: str | None = None
) -> str:
    """Resolves which upstream git ref should be checked for updates."""
    if explicit_ref is not None and str(explicit_ref).strip() != "":
        return str(explicit_ref).strip()
    env_ref = os.environ.get("WIKI_UPSTREAM_REF", "").strip()
    if env_ref:
        return env_ref
    return installed.get("updateChannel") or "main"


def fetch_upstream_version(
    upstream: str = "rainbowbreeze/rainbow-harness", ref: str = "main"
) -> dict[str, Any]:
    """Fetches remote version metadata from GitHub raw URL without external dependencies."""
    url = f"https://raw.githubusercontent.com/{upstream}/{ref}/rainbow-llm-wiki/version.json"
    req = urllib.request.Request(
        url, headers={"User-Agent": "Rainbow-LLM-Wiki-Agent"}
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            status = getattr(resp, "status", 200)
            if status < 200 or status >= 300:
                return {
                    "success": False,
                    "error": f"HTTP {status}: {getattr(resp, 'reason', '')}",
                    "version": None,
                }
            data = resp.read().decode("utf-8")
        try:
            parsed = json.loads(data)
            return {
                "success": True,
                "version": (
                    parsed.get("version") if isinstance(parsed, dict) else None
                )
                or "0.0.0",
                "error": None,
            }
        except Exception as err:
            return {
                "success": False,
                "error": f"Failed to parse upstream response JSON: {err}",
                "version": None,
            }
    except urllib.error.HTTPError as err:
        return {
            "success": False,
            "error": f"HTTP {err.code}: {err.reason}",
            "version": None,
        }
    except (TimeoutError, socket.timeout):
        return {
            "success": False,
            "error": "Connection timeout connecting to GitHub",
            "version": None,
        }
    except urllib.error.URLError as err:
        if isinstance(err.reason, (TimeoutError, socket.timeout)):
            return {
                "success": False,
                "error": "Connection timeout connecting to GitHub",
                "version": None,
            }
        return {
            "success": False,
            "error": f"Network error querying upstream: {err.reason}",
            "version": None,
        }
    except Exception as err:
        return {
            "success": False,
            "error": f"Network error querying upstream: {err}",
            "version": None,
        }


def inspect_version(
    *,
    wiki_dir: str | None = None,
    workspace_root: str | None = None,
    offline: bool = False,
    ref: str | None = None,
    fetcher: Callable[[str, str], dict[str, Any]] = fetch_upstream_version,
) -> dict[str, Any]:
    """Computes version status payload consistently for both CLI text and JSON modes."""
    installed = get_installed_version(wiki_dir, workspace_root)
    check_ref = resolve_check_ref(installed, ref)
    upstream: dict[str, Any] | None = None
    comparison: str | None = None
    status_message = "Current installed version inspected."

    if not offline:
        upstream = fetcher(installed["upstream"], check_ref)
        if upstream and upstream.get("success") and upstream.get("version"):
            cmp = compare_semver(upstream["version"], installed["version"])
            if cmp > 0:
                comparison = "UPDATE_AVAILABLE"
                status_message = (
                    f'Update available: v{installed["version"]} -> v{upstream["version"]}'
                )
            elif cmp == 0:
                comparison = "UP_TO_DATE"
                status_message = f'Knowledge base is up to date (v{installed["version"]}).'
            else:
                comparison = "AHEAD_OF_UPSTREAM"
                status_message = (
                    f'Local version (v{installed["version"]}) is newer than '
                    f'upstream (v{upstream["version"]}).'
                )
        else:
            err_msg = (upstream or {}).get("error") or "Unknown error"
            status_message = f"Could not verify upstream version: {err_msg}"

    return {
        "installed": {
            "version": installed["version"],
            "installedAt": installed["installedAt"],
            "installedRef": installed["ref"],
            "updateChannel": installed["updateChannel"],
            "isLegacy": installed["isLegacy"],
            "source": installed["source"],
        },
        "upstream": (
            {
                "version": upstream["version"],
                "ref": check_ref,
                "repo": installed["upstream"],
                "success": upstream["success"],
                "error": upstream["error"],
            }
            if upstream is not None
            else None
        ),
        "comparison": comparison,
        "statusMessage": status_message,
    }


def main(argv: list[str] | None = None) -> int:
    try:
        args = sys.argv[1:] if argv is None else argv
        json_output = "--json" in args
        offline = "--offline" in args or "--no-check" in args
        explicit_ref: str | None = None
        if "--ref" in args:
            ref_idx = args.index("--ref")
            if ref_idx + 1 < len(args):
                explicit_ref = args[ref_idx + 1]

        report = inspect_version(offline=offline, ref=explicit_ref)

        if json_output:
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0

        inst = report["installed"]
        print("📦 Rainbow LLM Wiki Version Inspector\n")
        print(f'- Installed Version : v{inst["version"]} ({inst["source"]})')
        if inst["installedAt"]:
            print(f'- Installed At      : {inst["installedAt"]}')
        if inst["installedRef"]:
            print(f'- Installed Ref     : {inst["installedRef"]}')
        if inst["isLegacy"]:
            print("- Status            : Legacy / Unversioned installation")

        up = report["upstream"]
        if up is not None:
            if up["success"]:
                print(
                    f'- Upstream Version  : v{up["version"]} '
                    f'(github.com/{up["repo"]} @ {up["ref"]})'
                )
                print(f'\n📋 Status: {report["statusMessage"]}')
            else:
                print(f'- Upstream Probe    : ⚠️ {up["error"]}')
                print(f'\n📋 Status: {report["statusMessage"]}')
        return 0
    except Exception as err:
        print(f"Error executing version script: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
