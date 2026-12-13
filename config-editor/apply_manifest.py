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


ALLOWED_PATCH_KEYS: set[str] = {"file", "recursive", "optional"}
ALLOWED_INSTANCE_KEYS: set[str] = {"dir", "container", "cli", "docker", "groups", "patches", "profiles"}
ALLOWED_PROFILE_KEYS: set[str] = {"dir", "cli", "docker", "groups", "patches"}


@dataclass(frozen=True)
class PatchSpec:
    file: str
    recursive: bool = False
    optional: bool = False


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
    docker_enabled: bool
    patches: list[PatchSpec]


@dataclass(frozen=True)
class Manifest:
    manifest_dir: Path
    docker: DockerConfig
    groups: dict[str, list[PatchSpec]]
    targets: list[Target]


def _as_table(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be a table.")
    return cast(dict[str, object], value)


def _as_optional_table(value: object, context: str) -> dict[str, object]:
    if value is None:
        return {}
    return _as_table(value, context)


def _as_list(value: object, context: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a list.")
    return cast(list[object], value)


def _as_optional_list(value: object, context: str) -> list[object]:
    if value is None:
        return []
    return _as_list(value, context)


def _parse_patch_entry(entry: object, context: str) -> PatchSpec:
    if isinstance(entry, str):
        if not entry.strip():
            raise ValueError(f"{context}: patch filename must be non-empty.")
        return PatchSpec(file=entry.strip())

    if isinstance(entry, dict):
        entry_map = cast(dict[str, object], entry)
        unknown = set(entry_map.keys()) - ALLOWED_PATCH_KEYS
        if unknown:
            raise ValueError(f"{context}: unknown patch key(s): {', '.join(sorted(unknown))}")
        filename = entry_map.get("file")
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError(f"{context}: patch entry requires a non-empty string 'file'.")
        recursive = entry_map.get("recursive", False)
        optional = entry_map.get("optional", False)
        if not isinstance(recursive, bool):
            raise ValueError(f"{context} ({filename}): 'recursive' must be a boolean.")
        if not isinstance(optional, bool):
            raise ValueError(f"{context} ({filename}): 'optional' must be a boolean.")
        return PatchSpec(file=filename.strip(), recursive=recursive, optional=optional)

    raise ValueError(f"{context}: patch entry must be a string or table, got {type(entry).__name__}.")


def _expand_patches(
    group_names: list[object],
    raw_patches: list[object],
    groups: dict[str, list[PatchSpec]],
    context: str,
) -> list[PatchSpec]:
    resolved: list[PatchSpec] = []
    for group_name in group_names:
        if not isinstance(group_name, str) or group_name not in groups:
            raise ValueError(f"{context}: unknown patch group '{group_name}'.")
        resolved.extend(groups[group_name])
    for entry in raw_patches:
        resolved.append(_parse_patch_entry(entry, context))
    return resolved


def load_manifest(manifest_path: Path) -> Manifest:
    manifest_path = manifest_path.resolve()
    manifest_dir = manifest_path.parent

    try:
        with manifest_path.open("rb") as f:
            data: dict[str, object] = tomllib.load(f)
    except Exception as e:
        raise ValueError(f"Failed to read manifest '{manifest_path}': {e}") from e

    # Parse [docker]
    raw_docker = _as_optional_table(data.get("docker"), "[docker]")
    raw_docker_cmd = raw_docker.get("command")
    docker_cmd: list[str]
    if raw_docker_cmd is None:
        docker_cmd = ["docker", "exec", "--user", "1000:1000"]
    else:
        if not isinstance(raw_docker_cmd, list):
            raise ValueError("[docker].command must be a list of strings.")
        docker_cmd = []
        for part in cast(list[object], raw_docker_cmd):
            if not isinstance(part, str):
                raise ValueError("[docker].command must be a list of strings.")
            docker_cmd.append(part)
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

    # Parse [groups]
    raw_groups = _as_optional_table(data.get("groups"), "[groups]")
    groups: dict[str, list[PatchSpec]] = {}
    for group_name, entries in raw_groups.items():
        entry_list = _as_list(entries, f"[groups.{group_name}]")
        groups[group_name] = [
            _parse_patch_entry(entry, f"[groups.{group_name}]") for entry in entry_list
        ]

    # Parse [instances]
    raw_instances = _as_optional_table(data.get("instances"), "[instances]")
    if not raw_instances:
        raise ValueError("[instances] must be a non-empty table.")

    targets: list[Target] = []
    for inst_name, raw_inst_cfg in raw_instances.items():
        ctx = f"[instances.{inst_name}]"
        inst_cfg = _as_table(raw_inst_cfg, ctx)
        unknown = set(inst_cfg.keys()) - ALLOWED_INSTANCE_KEYS
        if unknown:
            raise ValueError(f"{ctx}: unknown key(s): {', '.join(sorted(unknown))}")

        raw_dir = inst_cfg.get("dir", f"../hermes-{inst_name}")
        container = inst_cfg.get("container", f"hermes-{inst_name}")
        cli = inst_cfg.get("cli", docker_cfg.default_cli)
        docker_enabled = inst_cfg.get("docker", True)
        inst_groups = _as_optional_list(inst_cfg.get("groups"), f"{ctx}.groups")
        inst_patches = _as_optional_list(inst_cfg.get("patches"), f"{ctx}.patches")

        if not isinstance(raw_dir, str) or not raw_dir:
            raise ValueError(f"{ctx}.dir must be a non-empty string.")
        if not isinstance(container, str) or not container:
            raise ValueError(f"{ctx}.container must be a non-empty string.")
        if not isinstance(cli, str) or not cli:
            raise ValueError(f"{ctx}.cli must be a non-empty string.")
        if not isinstance(docker_enabled, bool):
            raise ValueError(f"{ctx}.docker must be a boolean.")

        targets.append(
            Target(
                name=inst_name,
                instance=inst_name,
                profile=None,
                raw_dir=raw_dir,
                directory=(manifest_dir / raw_dir).resolve(),
                container=container,
                cli=cli,
                docker_enabled=docker_enabled,
                patches=_expand_patches(inst_groups, inst_patches, groups, ctx),
            )
        )

        raw_profiles = _as_optional_table(inst_cfg.get("profiles"), f"{ctx}.profiles")
        for prof_name, raw_prof_cfg in raw_profiles.items():
            pctx = f"[instances.{inst_name}.profiles.{prof_name}]"
            prof_cfg = _as_table(raw_prof_cfg, pctx)
            unknown_p = set(prof_cfg.keys()) - ALLOWED_PROFILE_KEYS
            if unknown_p:
                raise ValueError(f"{pctx}: unknown key(s): {', '.join(sorted(unknown_p))}")

            p_raw_dir = prof_cfg.get("dir", f"{raw_dir}/profiles/{prof_name}")
            p_cli = prof_cfg.get("cli", prof_name)
            p_docker = prof_cfg.get("docker", docker_enabled)
            p_groups = _as_optional_list(prof_cfg.get("groups"), f"{pctx}.groups")
            p_patches = _as_optional_list(prof_cfg.get("patches"), f"{pctx}.patches")

            if not isinstance(p_raw_dir, str) or not p_raw_dir:
                raise ValueError(f"{pctx}.dir must be a non-empty string.")
            if not isinstance(p_cli, str) or not p_cli:
                raise ValueError(f"{pctx}.cli must be a non-empty string.")
            if not isinstance(p_docker, bool):
                raise ValueError(f"{pctx}.docker must be a boolean.")

            targets.append(
                Target(
                    name=f"{inst_name}/{prof_name}",
                    instance=inst_name,
                    profile=prof_name,
                    raw_dir=p_raw_dir,
                    directory=(manifest_dir / p_raw_dir).resolve(),
                    container=container,
                    cli=p_cli,
                    docker_enabled=p_docker,
                    patches=_expand_patches(p_groups, p_patches, groups, pctx),
                )
            )

    return Manifest(
        manifest_dir=manifest_dir,
        docker=docker_cfg,
        groups=groups,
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
    missing_optional: set[str] = set()

    for target in targets:
        seen_blocks: dict[tuple[str, str], str] = {}
        for spec in target.patches:
            referenced_files.add(spec.file)
            patch_path = manifest.manifest_dir / spec.file
            if not patch_path.is_file():
                if spec.optional:
                    missing_optional.add(spec.file)
                else:
                    print(f"[ERROR] {target.name}: missing required patch '{spec.file}'", file=sys.stderr)
                    errors += 1
                continue

            if spec.file not in parsed_cache:
                try:
                    parsed_cache[spec.file] = config_editor.parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"[ERROR] {target.name}: invalid patch '{spec.file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, _ = parsed_cache[spec.file]
            block_key = (target_filename, edit_id)
            if block_key in seen_blocks:
                print(
                    f"[ERROR] {target.name}: duplicate block ({target_filename}, {edit_id}) "
                    f"from '{seen_blocks[block_key]}' and '{spec.file}'",
                    file=sys.stderr,
                )
                errors += 1
            else:
                seen_blocks[block_key] = spec.file

    print(
        f"Validated {len(targets)} target(s) and {len(parsed_cache)} patch file(s) "
        f"({errors} error(s))."
    )
    if missing_optional:
        print(f"Optional patch files not present: {', '.join(sorted(missing_optional))}")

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
    skipped_optional = 0
    errors = 0

    for target in targets:
        print(f"=== [{target.name}] ({target.raw_dir}) ===")
        if not target.directory.is_dir():
            print(f"[WARN] Target directory not found: {target.raw_dir} (skipping)")
            print()
            skipped_dirs += 1
            continue

        for spec in target.patches:
            patch_path = manifest.manifest_dir / spec.file
            if not patch_path.is_file():
                if spec.optional:
                    print(f"- [SKIP] Optional patch not found: {spec.file}")
                    skipped_optional += 1
                else:
                    print(f"- [ERROR] Required patch not found: {spec.file}", file=sys.stderr)
                    errors += 1
                continue

            if spec.file not in parsed_cache:
                try:
                    parsed_cache[spec.file] = config_editor.parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"- [ERROR] Failed to parse '{spec.file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, config_content = parsed_cache[spec.file]
            mode = "recursive" if spec.recursive else "non-recursive"
            print(f"Patch: {spec.file} -> {target_filename} ({edit_id}, {mode})")
            modified = config_editor.apply_parsed_patch(
                target_filename,
                edit_id,
                config_content,
                str(target.directory),
                recursive=spec.recursive,
                dry_run=dry_run,
            )
            patches_run += 1
            files_modified += modified
        print()

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Patch summary: {patches_run} patch step(s) executed, "
        f"{files_modified} file(s) modified, {skipped_dirs} missing dir(s) skipped, "
        f"{skipped_optional} optional patch(es) skipped, {errors} error(s)."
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
        if t.docker_enabled
    ]
    return _run_docker_commands(commands, dry_run=dry_run)


def run_set_web_backends(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Configuring web backends ===")
    if not manifest.docker.web_backends:
        print("No [docker.web_backends] configured in manifest.")
        return 0

    commands: list[tuple[str, list[str]]] = []
    for t in targets:
        if not t.docker_enabled:
            continue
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
