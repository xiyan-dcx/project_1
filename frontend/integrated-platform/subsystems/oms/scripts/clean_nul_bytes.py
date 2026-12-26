#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import os
import shutil
from dataclasses import dataclass
from pathlib import Path


KNOWN_BINARY_SUFFIXES = {
    ".7z",
    ".bin",
    ".bz2",
    ".class",
    ".db",
    ".dll",
    ".gz",
    ".ico",
    ".jar",
    ".jpeg",
    ".jpg",
    ".lz4",
    ".o",
    ".obj",
    ".pdf",
    ".png",
    ".pyc",
    ".so",
    ".tar",
    ".tgz",
    ".xz",
    ".zip",
}


@dataclass
class ScanResult:
    relative_path: str
    size_bytes: int
    nul_count: int
    nul_ratio: float
    first_nul_offset: int | None
    last_nul_offset: int | None
    action: str
    note: str


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for base, _dirs, filenames in os.walk(root):
        for name in filenames:
            files.append(Path(base) / name)
    return sorted(files, key=lambda p: str(p))


def should_skip_cleaning(path: Path) -> bool:
    suffixes = {suffix.lower() for suffix in path.suffixes}
    return any(suffix in KNOWN_BINARY_SUFFIXES for suffix in suffixes)


def scan_nul_bytes(path: Path, chunk_size: int) -> tuple[int, int, int | None, int | None]:
    size_bytes = 0
    nul_count = 0
    first_nul_offset: int | None = None
    last_nul_offset: int | None = None
    offset = 0

    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break

            size_bytes += len(chunk)
            chunk_nul_count = chunk.count(b"\x00")
            if chunk_nul_count:
                if first_nul_offset is None:
                    first_nul_offset = offset + chunk.index(0)
                last_nul_offset = offset + len(chunk) - 1 - chunk[::-1].index(0)
                nul_count += chunk_nul_count

            offset += len(chunk)

    return size_bytes, nul_count, first_nul_offset, last_nul_offset


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def clean_file(src: Path, dst: Path, chunk_size: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as in_f, dst.open("wb") as out_f:
        while True:
            chunk = in_f.read(chunk_size)
            if not chunk:
                break
            out_f.write(chunk.replace(b"\x00", b""))
    shutil.copystat(src, dst)


def write_report(results: list[ScanResult], report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "relative_path",
                "size_bytes",
                "nul_count",
                "nul_ratio",
                "first_nul_offset",
                "last_nul_offset",
                "action",
                "note",
            ]
        )
        for result in results:
            writer.writerow(
                [
                    result.relative_path,
                    result.size_bytes,
                    result.nul_count,
                    f"{result.nul_ratio:.6f}",
                    result.first_nul_offset,
                    result.last_nul_offset,
                    result.action,
                    result.note,
                ]
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan files for NUL bytes and clean them into a separate directory."
    )
    parser.add_argument(
        "--src",
        default="data/raw/dbsLogs",
        help="Source directory to scan recursively.",
    )
    parser.add_argument(
        "--dst",
        default="data/processed/dbsLogs_nul_cleaned",
        help="Directory for cleaned output files.",
    )
    parser.add_argument(
        "--report",
        default="data/processed/dbsLogs_nul_report.csv",
        help="CSV report path.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=1024 * 1024,
        help="Chunk size in bytes for scanning and cleaning.",
    )
    parser.add_argument(
        "--copy-unchanged",
        action="store_true",
        help="Also copy files without NUL bytes into the output directory.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only scan and write the report, without producing cleaned files.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()

    src_root = Path(args.src).resolve()
    dst_root = Path(args.dst).resolve()
    report_path = Path(args.report).resolve()

    if not src_root.exists():
        raise SystemExit(f"Source path not found: {src_root}")
    if not src_root.is_dir():
        raise SystemExit(f"Source path is not a directory: {src_root}")

    results: list[ScanResult] = []
    total_files = 0
    files_with_nul = 0
    skipped_binary = 0
    cleaned_files = 0
    copied_files = 0

    for path in iter_files(src_root):
        total_files += 1
        relative_path = path.relative_to(src_root).as_posix()
        size_bytes, nul_count, first_nul_offset, last_nul_offset = scan_nul_bytes(
            path, args.chunk_size
        )
        nul_ratio = (nul_count / size_bytes) if size_bytes else 0.0

        action = "unchanged"
        note = ""
        if nul_count > 0:
            files_with_nul += 1
            if should_skip_cleaning(path):
                action = "skipped_binary_with_nul"
                note = "Known binary/compressed suffix; copied only if --copy-unchanged is set."
                skipped_binary += 1
            else:
                action = "cleaned"
                note = "Removed all NUL bytes."

        src_to_dst = dst_root / relative_path
        if not args.dry_run:
            if action == "cleaned":
                clean_file(path, src_to_dst, args.chunk_size)
                cleaned_files += 1
            elif args.copy_unchanged:
                copy_file(path, src_to_dst)
                copied_files += 1

        results.append(
            ScanResult(
                relative_path=relative_path,
                size_bytes=size_bytes,
                nul_count=nul_count,
                nul_ratio=nul_ratio,
                first_nul_offset=first_nul_offset,
                last_nul_offset=last_nul_offset,
                action=action,
                note=note,
            )
        )

    write_report(results, report_path)

    print(f"Scanned files: {total_files}")
    print(f"Files with NUL bytes: {files_with_nul}")
    print(f"Cleaned files: {cleaned_files}")
    print(f"Copied files unchanged: {copied_files}")
    print(f"Skipped binary/compressed files with NUL: {skipped_binary}")
    print(f"Report: {report_path}")
    if not args.dry_run:
        print(f"Output directory: {dst_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
