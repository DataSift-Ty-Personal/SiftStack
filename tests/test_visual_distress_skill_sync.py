"""skills/visual-distress ships a COPY of the engine; it must not drift from src/, and it must run on
its own (standard library only, nothing else from src/).

Zero network. Line endings are compared normalized, because the skill copy is LF (skills/** is LF in
git) while the source may sit on disk with CRLF on a Windows checkout.

    python tests/test_visual_distress_skill_sync.py      (or pytest)
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sync_visual_distress_skill as sync  # noqa: E402

FIX = "run python tools/sync_visual_distress_skill.py"


def test_every_copy_matches_its_source():
    for src_rel, dst_rel in sync.FILES:
        src, dst = ROOT / src_rel, sync.SKILL / dst_rel
        assert src.is_file(), "%s is gone; remove it from tools/sync_visual_distress_skill.py" % src_rel
        assert dst.is_file(), "%s is missing from the skill: %s" % (dst_rel, FIX)
        assert sync.lf(src.read_bytes()) == sync.lf(dst.read_bytes()), "%s drifted from %s: %s" % (dst_rel, src_rel, FIX)


def test_copies_are_lf():
    for _src, dst_rel in sync.FILES:
        assert b"\r\n" not in (sync.SKILL / dst_rel).read_bytes(), "%s has CRLF line endings: %s" % (dst_rel, FIX)


def test_skill_has_no_script_the_tool_does_not_know():
    known = {dst for _src, dst in sync.FILES}
    for p in (sync.SKILL / "scripts").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            rel = p.relative_to(sync.SKILL).as_posix()
            assert rel in known, "%s is in the skill but no source feeds it" % rel


def test_the_engine_imports_only_the_standard_library():
    tree = ast.parse((ROOT / "src" / "visual_distress_api.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    std = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
    optional = {"openpyxl"}           # imported inside a try: the workbook is skipped without it
    assert names - std - optional == set(), "the skill copy would need %s" % sorted(names - std - optional)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
