#!/usr/bin/env python3
"""Copy the inbound engine into the six inbound community skills.

The unit of truth is src/inbound/ (the portable engine the inbound team runs on) and
team/inbound_profile.example.json (the invented example business). Each skill carries a COPY of the
modules it needs as a package at scripts/inbound/, so a community member installs one archive that
runs on its own, and tests/test_inbound_skill_sync.py asserts every copy matches its source so the
two cannot drift.

The modules keep their package shape (they import each other with `from . import x`), so every skill
gets src/inbound/__init__.py too, and its CLI puts its own scripts/ folder on sys.path and imports
`inbound.*`. The example profile goes to data/example_profile.json, where each CLI's --example reads it.

Copies are written with LF line endings. The skill archive is zipped from the working tree and
skills/** is LF in git, so a CRLF copy made on Windows would put different bytes in the archive than
a CI checkout builds, and `build_skills.py --verify` would report drift on a tree where nothing changed.

A copy whose source is gone, or that the table no longer lists, is removed, so a skill never ships a
module the repo no longer has or one its CLI does not use. A missing source is reported and skipped.

    python tools/sync_inbound_skills.py            # copy, prune, report
    python tools/sync_inbound_skills.py --check    # report drift only; exit 1 if anything would change
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "src" / "inbound"
EXAMPLE = ROOT / "team" / "inbound_profile.example.json"
SKILLS = ROOT / "skills"

# skill -> the engine modules its CLI needs (each module's own relative imports included; the test
# proves it). __init__.py and the example profile go to every skill.
MODULES: dict[str, tuple[str, ...]] = {
    "local-seo-engine": ("textrules", "nap", "serp", "citations", "schema_ld", "siteaudit", "pagecheck",
                         "reviews", "compliance", "aivis", "links", "linkoutreach", "onpage", "linkgraph", "gsc"),
    "local-rank-grid": ("geo", "serp", "nap", "rankgrid", "mapgap", "dataforseo", "reviews", "siteaudit", "pagecheck",
                        "schema_ld", "textrules", "pagespeed", "aivis"),
    # avatars imports adsexport, compliance, copybank, keywords and textrules at the top, and they import it back
    # lazily, so a skill carrying any of the ad modules carries the whole set (2026-12-07).
    "seller-google-ads": ("textrules", "compliance", "keywords", "adsexport", "copybank", "avatars", "bidding",
                          "benchmarks", "sellerseed"),
    "seller-meta-ads": ("textrules", "compliance", "keywords", "adsexport", "copybank", "metaspec", "avatars",
                        "bidding", "benchmarks", "sellerseed"),
    "seller-content-engine": ("textrules", "compliance", "cutplan", "ytmeta", "pagecheck", "schema_ld", "gsc",
                              "content", "landing", "avatars", "copybank", "adsexport", "keywords", "tracking",
                              "videoblog", "brief", "fanout", "dataforseo", "serp", "siteaudit", "nap"),
    "inbound-attribution": ("leadform", "roi", "tracking", "bidding", "benchmarks"),
}
PACKAGE = "scripts/inbound"
PROFILE_COPY = "data/example_profile.json"


def lf(data: bytes) -> bytes:
    """The same text with LF line endings."""
    return data.replace(b"\r\n", b"\n")


def files_for(skill: str) -> list[tuple[Path, str]]:
    """(source, destination inside the skill) for every copy a skill carries."""
    out = [(ENGINE / "__init__.py", "%s/__init__.py" % PACKAGE)]
    out += [(ENGINE / ("%s.py" % m), "%s/%s.py" % (PACKAGE, m)) for m in MODULES[skill]]
    out.append((EXAMPLE, PROFILE_COPY))
    return out


def managed(skill: str) -> list[Path]:
    """Every file now in the skill's copy folders (scripts/inbound and data), caches left out."""
    base = SKILLS / skill
    found = []
    for folder in (PACKAGE, "data"):
        d = base / folder
        if d.is_dir():
            found += [p for p in d.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    return found


def sync(check: bool = False) -> tuple[list[str], list[str]]:
    """Copy and prune. Returns (what changed or would change, missing sources)."""
    changes: list[str] = []
    missing: list[str] = []
    for skill in MODULES:
        base = SKILLS / skill
        wanted = set()
        for src, dst_rel in files_for(skill):
            dst = base / dst_rel
            wanted.add(dst.resolve())
            rel = dst.relative_to(ROOT).as_posix()
            if not src.is_file():
                missing.append(src.relative_to(ROOT).as_posix())
                if dst.is_file():
                    changes.append("remove %s (its source %s is gone)" % (rel, src.relative_to(ROOT).as_posix()))
                    if not check:
                        dst.unlink()
                continue
            data = lf(src.read_bytes())
            if not dst.is_file():
                changes.append("add %s" % rel)
            elif dst.read_bytes() != data:
                changes.append("update %s" % rel)
            else:
                continue
            if not check:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
        for p in managed(skill):
            if p.resolve() not in wanted:
                changes.append("remove %s (no source in tools/sync_inbound_skills.py feeds it)"
                               % p.relative_to(ROOT).as_posix())
                if not check:
                    p.unlink()
    return changes, sorted(set(missing))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report drift only; exit 1 if anything would change")
    args = ap.parse_args(argv)
    changes, missing = sync(check=args.check)
    for c in changes:
        print(("would " if args.check else "") + c)
    total = sum(len(files_for(s)) for s in MODULES)
    if args.check:
        print("%d of %d copies would change across %d skills" % (len(changes), total, len(MODULES)))
    else:
        print("synced %d skills, %d copies, %d changed" % (len(MODULES), total, len(changes)))
    for m in missing:
        print("missing source, skipped: %s (re-run this once it exists)" % m)
    return 1 if (args.check and changes) else 0


if __name__ == "__main__":
    raise SystemExit(main())
