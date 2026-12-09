#!/usr/bin/env python3
"""Write docs/inbound/seller-avatars.md from the engine, so the page and the code never drift.

The avatars are the unit of truth: the copy the ads run, the keywords, the page variants and the call
openers all live in src/inbound/avatars.py and pass the compliance checks there. The page is written by
seller_avatars.reference_page() (the same text Penn's seller_avatars workflow builds on) with no business
profile, so it reads "your county" where the copy names a place.

    python tools/render_seller_avatars.py            # write the page
    python tools/render_seller_avatars.py --check    # exit 1 if the page is stale
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
PAGE = ROOT / "docs" / "inbound" / "seller-avatars.md"


def render() -> str:
    from agents.workflows import seller_avatars
    text = seller_avatars.reference_page()
    if chr(0x2014) in text or chr(0x2013) in text:
        raise SystemExit("the avatar copy carries a dash character; fix src/inbound/avatars.py")
    return text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the page is stale")
    a = ap.parse_args(argv)
    text = render()
    old = PAGE.read_bytes().decode("utf-8") if PAGE.is_file() else ""
    if a.check:
        if old != text:
            print("docs/inbound/seller-avatars.md is stale: run python tools/render_seller_avatars.py")
            return 1
        print("docs/inbound/seller-avatars.md is current")
        return 0
    PAGE.write_bytes(text.encode("utf-8"))
    print("wrote %s (%d lines)" % (PAGE.relative_to(ROOT).as_posix(), text.count("\n")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
