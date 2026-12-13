#!/usr/bin/env python3
"""
Declarative Manifest Runner for Hermes Agent Configurations.

Reads manifest.toml to apply config patches (via config_editor.py) and
optionally run Docker maintenance commands (updating skills and configuring
web search/extract backends) across Hermes instances and profiles.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import shlex
import subprocess
import sys
from typing import cast

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib  # pyright: ignore[reportMissingImports]
    except ModuleNotFoundError:
        print(
            "Error: Python 3.11+ (stdlib 'tomllib') or 'tomli' is required to parse manifest.toml.",
            file=sys.stderr,
        )
        sys.exit(1)

import config_editor


ALLOWED_TOP_KEYS: set[str] = {"base_dir", "docker", "defaults", "targets"}
ALLOWED_DOCKER_KEYS: set[str] = {"command", "default_cli", "web_backends"}
ALLOWED_DEFAULTS_KEYS: set[str] = {"all"}


@dataclass(frozen=True)
class DockerConfig:
    command: list[str]
    default_cli: str
    web_backends: dict[str, str]


@dataclass(frozen=True)
class Target:
    name: str
    instance: str
    profile: str | None
    raw_dir: str
    directory: Path
    container: str
    cli: str
    patches: list[str]


@dataclass(frozen=True)
class Manifest:
    manifest_dir: Path
    base_dir: Path
    docker: DockerConfig
    targets: list[Target]


def _check_unknown_keys(table: dict[str, object], allowed: set[str], context: str) -> None:
    unknown = set(table.keys()) - allowed
    if unknown:
        raise ValueError(f"{context}: unknown key(s): {', '.join(sorted(unknown))}")


def _as_table(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be a table.")
    return cast(dict[str, object], value)


def _as_optional_table(value: object, context: str) -> dict[str, object]:
    if value is None:
        return {}
    return _as_table(value, context)


def _as_str_list(value: object, context: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a list of strings.")
    result: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{context} must contain only non-empty strings.")
        result.append(item.strip())
    return result


def _as_optional_str_list(value: object, context: str) -> list[str]:
    if value is None:
        return []
    return _as_str_list(value, context)


def _parse_target_key(key: str) -> tuple[str, str | None]:
    parts = key.split("/")
    if len(parts) == 1:
        instance, profile = parts[0], None
    elif len(parts) == 2:
        instance, profile = parts[0], parts[1]
    else:
        raise ValueError(
            f"[targets]: invalid target '{key}'; expected '<instance>' or '<instance>/<profile>'."
        )

    checked_parts = [instance] if profile is None else [instance, profile]
    for part in checked_parts:
        if not part or part in (".", "..") or "\\" in part or any(ch.isspace() for ch in part):
            raise ValueError(
                f"[targets]: invalid target '{key}'; expected '<instance>' or '<instance>/<profile>'."
            )

    return instance, profile


def load_manifest(manifest_path: Path) -> Manifest:
    manifest_path = manifest_path.resolve()
    manifest_dir = manifest_path.parent

    try:
        with manifest_path.open("rb") as f:
            data: dict[str, object] = tomllib.load(f)
    except Exception as e:
        raise ValueError(f"Failed to read manifest '{manifest_path}': {e}") from e

    _check_unknown_keys(data, ALLOWED_TOP_KEYS, "manifest")

    raw_base_dir = data.get("base_dir", "..")
    if not isinstance(raw_base_dir, str) or not raw_base_dir.strip():
        raise ValueError("base_dir must be a non-empty string.")
    raw_base_path = Path(raw_base_dir.strip())
    base_dir = (manifest_dir / raw_base_path.expanduser()).resolve()

    # Parse [docker]
    raw_docker = _as_optional_table(data.get("docker"), "[docker]")
    _check_unknown_keys(raw_docker, ALLOWED_DOCKER_KEYS, "[docker]")
    raw_docker_cmd = raw_docker.get("command")
    if raw_docker_cmd is None:
        docker_cmd = ["docker", "exec", "--user", "1000:1000"]
    else:
        docker_cmd = _as_str_list(raw_docker_cmd, "[docker].command")
        if not docker_cmd:
            raise ValueError("[docker].command must be a non-empty list of strings.")
    default_cli = raw_docker.get("default_cli", "hermes")
    if not isinstance(default_cli, str) or not default_cli:
        raise ValueError("[docker].default_cli must be a non-empty string.")
    raw_backends = _as_optional_table(raw_docker.get("web_backends"), "[docker.web_backends]")
    web_backends = {k: str(v) for k, v in raw_backends.items()}
    docker_cfg = DockerConfig(
        command=docker_cmd,
        default_cli=default_cli,
        web_backends=web_backends,
    )

    # Parse [defaults]
    raw_defaults = _as_optional_table(data.get("defaults"), "[defaults]")
    _check_unknown_keys(raw_defaults, ALLOWED_DEFAULTS_KEYS, "[defaults]")
    default_patches = _as_optional_str_list(raw_defaults.get("all"), "[defaults].all")

    # Parse [targets]
    raw_targets = _as_optional_table(data.get("targets"), "[targets]")
    if not raw_targets:
        raise ValueError("[targets] must be a non-empty table.")

    targets: list[Target] = []
    for target_key, raw_patches in raw_targets.items():
        instance, profile = _parse_target_key(target_key)
        target_patches = _as_str_list(raw_patches, f'[targets."{target_key}"]')
        container = f"hermes-{instance}"
        if profile is None:
            rel_target = Path(f"hermes-{instance}")
            cli = docker_cfg.default_cli
        else:
            rel_target = Path(f"hermes-{instance}") / "profiles" / profile
            cli = profile

        raw_dir = (raw_base_path / rel_target).as_posix()
        targets.append(
            Target(
                name=target_key,
                instance=instance,
                profile=profile,
                raw_dir=raw_dir,
                directory=(base_dir / rel_target).resolve(),
                container=container,
                cli=cli,
                patches=[*default_patches, *target_patches],
            )
        )

    return Manifest(
        manifest_dir=manifest_dir,
        base_dir=base_dir,
        docker=docker_cfg,
        targets=targets,
    )


def filter_targets(targets: list[Target], only_filters: list[str] | None) -> list[Target]:
    if not only_filters:
        return targets

    selectors: list[str] = []
    for raw in only_filters:
        for item in raw.split(","):
            item = item.strip().strip("/")
            if not item:
                continue
            if item.startswith("hermes-"):
                item = item[len("hermes-"):]
            selectors.append(item)

    if not selectors:
        return targets

    matched: list[Target] = []
    unmatched: list[str] = []

    for selector in selectors:
        found = False
        for target in targets:
            if target.name == selector or target.instance == selector:
                found = True
                if target not in matched:
                    matched.append(target)
        if not found:
            unmatched.append(selector)

    if unmatched:
        valid = ", ".join(t.name for t in targets)
        raise ValueError(
            f"Unknown --only target(s): {', '.join(unmatched)}\nValid targets: {valid}"
        )

    return matched


def validate_manifest(manifest: Manifest, targets: list[Target]) -> int:
    errors = 0
    parsed_cache: dict[str, tuple[str, str, str]] = {}
    referenced_files: set[str] = set()

    for target in targets:
        seen_blocks: dict[tuple[str, str], str] = {}
        for patch_file in target.patches:
            referenced_files.add(patch_file)
            patch_path = manifest.manifest_dir / patch_file
            if not patch_path.is_file():
                print(f"[ERROR] {target.name}: missing patch '{patch_file}'", file=sys.stderr)
                errors += 1
                continue

            if patch_file not in parsed_cache:
                try:
                    parsed_cache[patch_file] = config_editor.parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"[ERROR] {target.name}: invalid patch '{patch_file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, _ = parsed_cache[patch_file]
            block_key = (target_filename, edit_id)
            if block_key in seen_blocks:
                print(
                    f"[ERROR] {target.name}: duplicate block ({target_filename}, {edit_id}) "
                    f"from '{seen_blocks[block_key]}' and '{patch_file}'",
                    file=sys.stderr,
                )
                errors += 1
            else:
                seen_blocks[block_key] = patch_file

    print(
        f"Validated {len(targets)} target(s) and {len(parsed_cache)} patch file(s) "
        f"({errors} error(s))."
    )

    all_patch_files = {p.name for p in manifest.manifest_dir.glob("patch-*.md")}
    unreferenced = sorted(all_patch_files - referenced_files)
    if unreferenced:
        print(f"Unreferenced patch-*.md files ({len(unreferenced)}): {', '.join(unreferenced)}")

    legacy_txt_files = sorted(p.name for p in manifest.manifest_dir.glob("patch-*.txt"))
    if legacy_txt_files:
        print(
            f"Legacy patch-*.txt files found ({len(legacy_txt_files)}); "
            f"migrate to .md with YAML frontmatter: {', '.join(legacy_txt_files)}"
        )

    return 1 if errors else 0


def apply_patches(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    parsed_cache: dict[str, tuple[str, str, str]] = {}
    patches_run = 0
    files_modified = 0
    skipped_dirs = 0
    errors = 0

    for target in targets:
        print(f"=== [{target.name}] ({target.raw_dir}) ===")
        if not target.directory.is_dir():
            print(f"[WARN] Target directory not found: {target.raw_dir} (skipping)")
            print()
            skipped_dirs += 1
            continue

        for patch_file in target.patches:
            patch_path = manifest.manifest_dir / patch_file
            if not patch_path.is_file():
                print(f"- [ERROR] Patch not found: {patch_file}", file=sys.stderr)
                errors += 1
                continue

            if patch_file not in parsed_cache:
                try:
                    parsed_cache[patch_file] = config_editor.parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"- [ERROR] Failed to parse '{patch_file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, config_content = parsed_cache[patch_file]
            print(f"Patch: {patch_file} -> {target_filename} ({edit_id})")
            modified = config_editor.apply_parsed_patch(
                target_filename,
                edit_id,
                config_content,
                str(target.directory),
                dry_run=dry_run,
            )
            patches_run += 1
            files_modified += modified
        print()

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Patch summary: {patches_run} patch step(s) executed, "
        f"{files_modified} file(s) modified, {skipped_dirs} missing dir(s) skipped, "
        f"{errors} error(s)."
    )
    return 1 if errors else 0


def _run_docker_commands(commands: list[tuple[str, list[str]]], dry_run: bool = False) -> int:
    errors = 0
    for label, cmd in commands:
        rendered = shlex.join(cmd)
        if dry_run:
            print(f"[DRY-RUN] [{label}] {rendered}")
            continue

        print(f"[{label}] $ {rendered}")
        try:
            result = subprocess.run(cmd, check=False)
        except FileNotFoundError:
            print(f"[ERROR] Command not found: '{cmd[0]}'", file=sys.stderr)
            return 1

        if result.returncode != 0:
            print(
                f"[ERROR] [{label}] exited with status {result.returncode}: {rendered}",
                file=sys.stderr,
            )
            errors += 1

    return 1 if errors else 0


def run_update_skills(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Updating Hermes skills ===")
    commands: list[tuple[str, list[str]]] = [
        (t.name, [*manifest.docker.command, t.container, t.cli, "skills", "update"])
        for t in targets
    ]
    return _run_docker_commands(commands, dry_run=dry_run)


def run_set_web_backends(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Configuring web backends ===")
    if not manifest.docker.web_backends:
        print("No [docker.web_backends] configured in manifest.")
        return 0

    commands: list[tuple[str, list[str]]] = []
    for t in targets:
        for key, value in manifest.docker.web_backends.items():
            config_key = key if "." in key else f"web.{key}"
            commands.append(
                (t.name, [*manifest.docker.command, t.container, t.cli, "config", "set", config_key, value])
            )
    return _run_docker_commands(commands, dry_run=dry_run)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Apply Hermes Agent configurations and run Docker maintenance from manifest.toml.",
        epilog=(
            "If no action flag is provided, --apply-patches is run by default. "
            "Pass --update-skills and/or --set-web-backends to run Docker operations, "
            "or --all to run everything."
        ),
    )
    parser.add_argument(
        "--manifest",
        default=str(Path(__file__).resolve().parent / "manifest.toml"),
        help="Path to the declarative TOML manifest (default: manifest.toml).",
    )
    parser.add_argument(
        "--apply-patches",
        action="store_true",
        help="Apply configuration patches to target instance/profile directories.",
    )
    parser.add_argument(
        "--update-skills",
        action="store_true",
        help="Run 'skills update' via docker exec across targeted containers/profiles.",
    )
    parser.add_argument(
        "--set-web-backends",
        action="store_true",
        help="Configure web search/extract backends via docker exec across targeted containers/profiles.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run --apply-patches, --update-skills, and --set-web-backends.",
    )
    parser.add_argument(
        "--only",
        action="append",
        metavar="TARGET",
        help=(
            "Limit operations to specific instance(s) or profile(s), e.g. "
            "--only samantha or --only school/prof-socrates (repeatable or comma-separated)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview patch operations and docker commands without modifying files or executing Docker.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate manifest.toml and referenced patch files without making changes.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    manifest_arg = cast(str, args.manifest)
    only_arg = cast(list[str] | None, args.only)
    validate_flag = cast(bool, args.validate)
    all_flag = cast(bool, args.all)
    apply_flag = cast(bool, args.apply_patches)
    skills_flag = cast(bool, args.update_skills)
    backends_flag = cast(bool, args.set_web_backends)
    dry_run_flag = cast(bool, args.dry_run)

    try:
        manifest = load_manifest(Path(manifest_arg))
        targets = filter_targets(manifest.targets, only_arg)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if validate_flag:
        return validate_manifest(manifest, targets)

    do_patches = all_flag or apply_flag
    do_skills = all_flag or skills_flag
    do_backends = all_flag or backends_flag

    # Default action when no explicit action flag is given
    if not (do_patches or do_skills or do_backends):
        do_patches = True

    exit_code = 0
    if do_patches:
        exit_code |= apply_patches(manifest, targets, dry_run=dry_run_flag)
    if do_skills:
        exit_code |= run_update_skills(manifest, targets, dry_run=dry_run_flag)
    if do_backends:
        exit_code |= run_set_web_backends(manifest, targets, dry_run=dry_run_flag)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
