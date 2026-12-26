#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CODE_ONLY_INCLUDE_PATHS = [
    "AGENTS.md",
    "README.md",
    ".env.example",
    "pyproject.toml",
    "requirements.txt",
    "uv.lock",
    "diagnosis",
    "scripts",
    "tests",
    "experiments/configs",
    "docs/frontend_handoff.md",
]
FRONTEND_REVIEW_EXTRA_PATHS = [
    "data/raw",
    "data/processed",
    "data/mock",
    "experiments",
    "docs/notes/LLM日志论文要点.md",
    "docs/notes/flowchart.png",
    "docs/notes/log_schema_spec.md",
    "docs/notes/plan.md",
    "docs/paper/sigcomm25-bian-summary.md",
    "docs/paper/sigcomm25-bian.pdf",
    "docs/paper/sigcomm25-bian.txt",
]
PROFILE_INCLUDE_PATHS = {
    "code_only": CODE_ONLY_INCLUDE_PATHS,
    "frontend_review": [*CODE_ONLY_INCLUDE_PATHS, *FRONTEND_REVIEW_EXTRA_PATHS],
}
SKIP_DIR_NAMES = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".pyd"}
SKIP_FILENAMES = {".DS_Store"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Create a sanitized frontend handoff bundle. Supports a minimal "
            "code-only bundle and a broader frontend-review bundle."
        )
    )
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILE_INCLUDE_PATHS.keys()),
        default="code_only",
        help=(
            "Packaging profile. `code_only` ships code/config/docs only; "
            "`frontend_review` additionally includes data, experiments, notes "
            "except private issue notes, and BiAn-related paper materials."
        ),
    )
    parser.add_argument(
        "--output",
        default="",
        help=(
            "Output zip path. Default depends on selected profile."
        ),
    )
    parser.add_argument(
        "--include-path",
        action="append",
        default=[],
        help=(
            "Optional extra relative path to include. Use cautiously for sample "
            "artifacts that are safe to share. Can be passed multiple times."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List packaged files without writing the archive.",
    )
    return parser


def should_skip(path: Path) -> bool:
    if any(part in SKIP_DIR_NAMES for part in path.parts):
        return True
    if path.name in SKIP_FILENAMES:
        return True
    if path.suffix in SKIP_SUFFIXES:
        return True
    return False


def iter_files_from_path(path: Path) -> list[Path]:
    if path.is_file():
        return [] if should_skip(path) else [path]
    if path.is_dir():
        files: list[Path] = []
        for child in sorted(path.rglob("*")):
            if not child.is_file():
                continue
            if should_skip(child.relative_to(PROJECT_ROOT)):
                continue
            files.append(child)
        return files
    raise FileNotFoundError(f"Path not found: {path}")


def collect_files(profile: str, extra_paths: list[str]) -> list[Path]:
    ordered: list[Path] = []
    seen: set[Path] = set()

    requested = [*PROFILE_INCLUDE_PATHS[profile], *extra_paths]
    for rel in requested:
        abs_path = (PROJECT_ROOT / rel).resolve()
        if not abs_path.exists():
            raise FileNotFoundError(f"Included path does not exist: {rel}")
        if PROJECT_ROOT not in abs_path.parents and abs_path != PROJECT_ROOT:
            raise ValueError(f"Included path escapes project root: {rel}")
        for file_path in iter_files_from_path(abs_path):
            rel_path = file_path.relative_to(PROJECT_ROOT)
            if rel_path in seen:
                continue
            seen.add(rel_path)
            ordered.append(file_path)

    return sorted(ordered, key=lambda item: item.relative_to(PROJECT_ROOT).as_posix())


def default_output_path(profile: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return PROJECT_ROOT / "dist" / f"frontend_handoff_{profile}_{timestamp}.zip"


def manifest_text(
    files: list[Path],
    archive_path: Path,
    profile: str,
    extra_paths: list[str],
) -> str:
    lines = [
        "Frontend Handoff Bundle Manifest",
        f"generated_at: {datetime.now().isoformat(timespec='seconds')}",
        f"profile: {profile}",
        f"archive: {archive_path.relative_to(PROJECT_ROOT).as_posix()}",
        f"file_count: {len(files)}",
        "",
        "profile_includes:",
    ]
    for item in PROFILE_INCLUDE_PATHS[profile]:
        lines.append(f"- {item}")

    if extra_paths:
        lines.append("")
        lines.append("extra_includes:")
        for item in extra_paths:
            lines.append(f"- {item}")

    lines.extend(
        [
            "",
            "intentionally_excluded_examples:",
            "- .env and .env.*",
            "- docs/reports/",
            "- docs/QwenDocs/",
            "- docs/notes/问题记录.md",
            "- non-BiAn papers under docs/paper/",
            "",
            "packaged_files:",
        ]
    )
    for file_path in files:
        lines.append(f"- {file_path.relative_to(PROJECT_ROOT).as_posix()}")
    lines.append("")
    return "\n".join(lines)


def write_bundle(
    files: list[Path],
    archive_path: Path,
    profile: str,
    extra_paths: list[str],
) -> Path:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = manifest_text(files, archive_path, profile, extra_paths)
    manifest_path = archive_path.with_suffix(".manifest.txt")
    manifest_path.write_text(manifest, encoding="utf-8")

    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as zf:
        total = len(files)
        for index, file_path in enumerate(files, start=1):
            zf.write(file_path, arcname=file_path.relative_to(PROJECT_ROOT).as_posix())
            print(
                f"[{index}/{total}] Packed: {file_path.relative_to(PROJECT_ROOT).as_posix()}",
                flush=True,
            )
        zf.writestr(
            "FRONTEND_HANDOFF_MANIFEST.txt",
            manifest,
        )

    return manifest_path


def main() -> int:
    args = build_parser().parse_args()
    files = collect_files(args.profile, args.include_path)

    archive_path = (
        (PROJECT_ROOT / args.output).resolve()
        if args.output.strip()
        else default_output_path(args.profile)
    )

    print("Sanitized frontend bundle plan:")
    print(f"- profile: {args.profile}")
    print(f"- archive: {archive_path.relative_to(PROJECT_ROOT).as_posix()}")
    print(f"- file_count: {len(files)}")
    print("- includes:")
    for file_path in files:
        print(f"  - {file_path.relative_to(PROJECT_ROOT).as_posix()}")

    if args.dry_run:
        print("Dry run only; no archive written.")
        return 0

    manifest_path = write_bundle(files, archive_path, args.profile, args.include_path)
    print(f"Archive written: {archive_path.relative_to(PROJECT_ROOT).as_posix()}")
    print(f"Manifest written: {manifest_path.relative_to(PROJECT_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
