#!/usr/bin/env python3
"""Copy the Visual Distress engine into the visual-distress skill.

The unit of truth is src/visual_distress_api.py. The skill carries a COPY so a community member
gets one archive with everything, and tests/test_visual_distress_skill_sync.py asserts the copy
matches its source so the two cannot drift. The engine is standard library only and imports
nothing else from src/, which is what lets the copy run on its own.

Copies are written with LF line endings: the skill archive is zipped from the working tree and
skills/** is LF in git, so a CRLF copy made on Windows would put different bytes in the archive
than a CI checkout builds, and `build_skills.py --verify` would report drift where nothing changed.

    python tools/sync_visual_distress_skill.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "visual-distress"

# (source, destination inside the skill)
FILES = (
    ("src/visual_distress_api.py", "scripts/visual_distress_api.py"),
)


def lf(data: bytes) -> bytes:
    """The same text with LF line endings."""
    return data.replace(b"\r\n", b"\n")


def main() -> int:
    copied, missing = 0, []
    for src_rel, dst_rel in FILES:
        src, dst = ROOT / src_rel, SKILL / dst_rel
        if not src.is_file():
            missing.append(src_rel)
            if dst.is_file():
                dst.unlink()
                print("removed %s (its source %s is gone)" % (dst.relative_to(ROOT).as_posix(), src_rel))
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = lf(src.read_bytes())
        if not dst.is_file() or dst.read_bytes() != data:
            dst.write_bytes(data)
        copied += 1
    print("synced %d of %d files -> %s" % (copied, len(FILES), SKILL.relative_to(ROOT).as_posix()))
    for m in missing:
        print("missing source, skipped: %s (re-run this once it exists)" % m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
