"""Verify the isolation snapshot without importing or executing original code."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    snapshot = json.loads((project_root / 'docs/isolation-audit/original-before.json').read_text())
    source_root = Path(snapshot['source'])
    expected = snapshot['sha256']
    changed = []
    for relative, expected_hash in expected.items():
        target = source_root / relative
        if not target.is_file() or target.is_symlink():
            changed.append(relative)
            continue
        digest = hashlib.sha256()
        with target.open('rb') as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        if digest.hexdigest() != expected_hash:
            changed.append(relative)
    added = sorted(str(target.relative_to(source_root)) for target in source_root.rglob('*')
                   if target.is_file() and not target.is_symlink()
                   and str(target.relative_to(source_root)) not in expected)
    print(json.dumps({'checked_files': len(expected), 'changed_files': changed, 'added_files': added}, indent=2))
    if changed or added:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
