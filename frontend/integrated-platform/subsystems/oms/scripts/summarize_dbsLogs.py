#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from datetime import datetime
from pathlib import Path


def iter_group_dirs(root: Path) -> list[Path]:
    return sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.name)


def iter_host_dirs(group: Path) -> list[Path]:
    return sorted([p for p in group.iterdir() if p.is_dir()], key=lambda p: p.name)


def iter_log_files(host: Path) -> list[Path]:
    files: list[Path] = []
    for base, _dirs, filenames in os.walk(host):
        for name in filenames:
            if name.endswith(".swp"):
                continue
            files.append(Path(base) / name)
    return sorted(files, key=lambda p: str(p))


def _detect_encoding(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if data.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le"
    if data.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be"
    if data.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return "utf-16-be"

    if not data:
        return "utf-8"

    nul_count = data.count(b"\x00")
    if nul_count / len(data) > 0.1:
        odd_nul = sum(1 for i in range(1, len(data), 2) if data[i] == 0)
        even_nul = sum(1 for i in range(0, len(data), 2) if data[i] == 0)
        return "utf-16-le" if odd_nul >= even_nul else "utf-16-be"

    return "utf-8"


def _read_head_bytes(path: Path, target_lines: int, max_bytes: int = 1024 * 1024) -> bytes:
    data = bytearray()
    line_count = 0
    try:
        with path.open("rb") as f:
            while line_count < target_lines and len(data) < max_bytes:
                chunk = f.read(8192)
                if not chunk:
                    break
                data.extend(chunk)
                line_count = data.count(b"\n")
    except Exception as exc:
        return f"[[Error reading file: {exc}]]".encode("utf-8")
    return bytes(data)


def read_head_lines(path: Path, head_lines: int) -> list[str]:
    data = _read_head_bytes(path, head_lines)
    encoding = _detect_encoding(data)
    try:
        text = data.decode(encoding, errors="replace")
    except Exception as exc:
        return [f"[[Error decoding file with {encoding}: {exc}]]"]

    if "\x00" in text:
        text = text.replace("\x00", "")

    lines = text.splitlines()
    return lines[:head_lines]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Summarize dbsLogs by collecting head samples per file."
    )
    parser.add_argument("--root", default="dbsLogs", help="Root directory of logs.")
    parser.add_argument(
        "--output", default="dbsLogs_summary.txt", help="Output summary file path."
    )
    parser.add_argument(
        "--head-lines", type=int, default=30, help="Number of head lines per file."
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.exists():
        raise SystemExit(f"Root path not found: {root}")

    root_prefix = str(root) + os.sep
    out_lines: list[str] = []

    out_lines.append(f"Summary generated: {datetime.now():%Y-%m-%d %H:%M:%S}")
    out_lines.append(f"Root: {root}")
    out_lines.append(f"Head lines per file: {args.head_lines}")
    out_lines.append("")

    group_dirs = iter_group_dirs(root)
    if not group_dirs:
        out_lines.append("No group directories found.")

    for group in group_dirs:
        out_lines.append(f"== Group: {group.name} ==")
        host_dirs = iter_host_dirs(group)
        if not host_dirs:
            out_lines.append("  (No host directories)")
            out_lines.append("")
            continue

        for host in host_dirs:
            out_lines.append(f"-- Host: {host.name}")
            files = iter_log_files(host)
            if not files:
                out_lines.append("  (No log files)")
                out_lines.append("")
                continue

            for file_path in files:
                full = str(file_path)
                relative = full[len(root_prefix) :] if full.startswith(root_prefix) else full
                out_lines.append(f"  File: {relative}")
                try:
                    size = file_path.stat().st_size
                    out_lines.append(f"  Size: {size} bytes")
                except OSError as exc:
                    out_lines.append(f"  Size: [[Error: {exc}]]")

                out_lines.append(
                    f"  --- Begin Sample (first {args.head_lines} lines) ---"
                )
                for line in read_head_lines(file_path, args.head_lines):
                    out_lines.append(f"    {line}")
                out_lines.append("  --- End Sample ---")
                out_lines.append("")

    output = Path(args.output).resolve()
    output.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"Wrote summary to: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
