"""The six inbound skills ship COPIES of src/inbound; they must not drift, and each must run on its own.

Zero network. Line endings are compared normalized, because the skill copies are LF (skills/** is LF in git)
while a source may sit on disk with CRLF on a Windows checkout. The last test runs each skill's CLI with --help
from a temporary copy in isolated mode (python -I), so a module missing from a skill's set fails here rather
than on a community member's machine.

    python tests/test_inbound_skill_sync.py      (or pytest)
"""
import ast
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sync_inbound_skills as sync  # noqa: E402

FIX = "run python tools/sync_inbound_skills.py"
ALLOWED_THIRD_PARTY = {"requests", "PIL"}       # PIL only for the optional PNG heatmap, imported lazily
BAD_CHARS = (chr(0x2014), chr(0x2013), chr(0x2026))


def _copies():
    for skill in sync.MODULES:
        for src, dst_rel in sync.files_for(skill):
            yield skill, src, sync.SKILLS / skill / dst_rel, dst_rel


def _package(skill: str) -> Path:
    return sync.SKILLS / skill / sync.PACKAGE


def _clis(skill: str) -> list[Path]:
    return sorted(p for p in (sync.SKILLS / skill / "scripts").glob("*.py") if p.is_file())


def _optional_imports(tree: ast.AST) -> set[int]:
    """The import statements inside a try whose handler catches ImportError: optional, the file works without
    them (tracking.on_behalf_of_family uses avatars when it is there and its own word list when it is not)."""
    out = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        caught = set()
        for h in node.handlers:
            for e in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]):
                if isinstance(e, ast.Name):
                    caught.add(e.id)
        if caught & {"ImportError", "ModuleNotFoundError"}:
            out.update(id(sub) for stmt in node.body for sub in ast.walk(stmt) if isinstance(sub, ast.ImportFrom))
    return out


def _relative_imports(tree: ast.AST) -> set[str]:
    """Every sibling module a file imports with `from . import x` or `from .x import y`, anywhere in it, except
    an optional one (inside a try that catches ImportError)."""
    out = set()
    optional = _optional_imports(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level >= 1 and id(node) not in optional:
            if node.module:
                out.add(node.module.split(".")[0])
            else:
                out.update(a.name for a in node.names)
    return out


def _absolute_imports(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def _top_level_imports(tree: ast.Module) -> set[str]:
    out = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            out.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def test_every_copy_matches_its_source():
    for skill, src, dst, dst_rel in _copies():
        if not src.is_file():
            assert not dst.is_file(), "%s/%s is in the skill but its source is gone: %s" % (skill, dst_rel, FIX)
            continue
        assert dst.is_file(), "%s/%s is missing from the skill: %s" % (skill, dst_rel, FIX)
        assert sync.lf(src.read_bytes()) == sync.lf(dst.read_bytes()), "%s/%s drifted from %s: %s" % (
            skill, dst_rel, src.relative_to(ROOT).as_posix(), FIX)


def test_copies_are_lf():
    for skill, _src, dst, dst_rel in _copies():
        if dst.is_file():
            assert b"\r\n" not in dst.read_bytes(), "%s/%s has CRLF line endings: %s" % (skill, dst_rel, FIX)


def test_skill_has_no_copy_the_tool_does_not_know():
    for skill in sync.MODULES:
        known = {dst_rel for _src, dst_rel in sync.files_for(skill)}
        for p in sync.managed(skill):
            rel = p.relative_to(sync.SKILLS / skill).as_posix()
            assert rel in known, "%s/%s is in the skill but no source feeds it; add it to %s or remove it" % (
                skill, rel, "tools/sync_inbound_skills.py")


def test_sync_reports_nothing_to_do():
    changes, missing = sync.sync(check=True)
    assert not changes, "the skills are out of sync (%s): %s" % ("; ".join(changes[:5]), FIX)
    assert not missing, "a source the table names does not exist: %s" % ", ".join(missing)


def test_every_relative_import_is_in_the_skill_set():
    for skill, mods in sync.MODULES.items():
        have = set(mods)
        for m in mods:
            path = _package(skill) / ("%s.py" % m)
            needs = _relative_imports(ast.parse(path.read_text(encoding="utf-8")))
            missing = sorted(needs - have)
            assert not missing, "%s: inbound.%s imports %s, which the skill does not carry; add it to MODULES in %s" % (
                skill, m, ", ".join(missing), "tools/sync_inbound_skills.py")


def test_copies_import_only_the_standard_library_requests_or_pillow():
    stdlib = set(sys.stdlib_module_names)
    for skill, mods in sync.MODULES.items():
        for m in mods:
            path = _package(skill) / ("%s.py" % m)
            outside = sorted(x for x in _absolute_imports(ast.parse(path.read_text(encoding="utf-8")))
                             if x not in stdlib and x not in ALLOWED_THIRD_PARTY and x != "__future__")
            assert not outside, "%s: inbound.%s imports %s; a community skill carries the standard library and " \
                "requests only (an integration module does not belong in a skill)" % (skill, m, ", ".join(outside))


def test_each_cli_uses_only_modules_its_skill_carries():
    for skill, mods in sync.MODULES.items():
        clis = _clis(skill)
        assert len(clis) == 1, "%s should have exactly one CLI in scripts/ (found %s)" % (
            skill, ", ".join(p.name for p in clis) or "none")
        tree = ast.parse(clis[0].read_text(encoding="utf-8"))
        used = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                parts = node.module.split(".")
                if parts[0] == "inbound":
                    used.update([parts[1]] if len(parts) > 1 else [a.name for a in node.names])
            elif isinstance(node, ast.Import):
                for a in node.names:
                    parts = a.name.split(".")
                    if parts[0] == "inbound" and len(parts) > 1:
                        used.add(parts[1])
        missing = sorted(used - set(mods))
        assert not missing, "%s's CLI imports inbound.%s, which the skill does not carry; add it to MODULES in %s" % (
            skill, ", inbound.".join(missing), "tools/sync_inbound_skills.py")
        stdlib = set(sys.stdlib_module_names)
        outside = sorted(x for x in _top_level_imports(tree) if x not in stdlib and x not in {"inbound", "__future__"})
        assert not outside, "%s's CLI imports %s at the top; import a third-party package inside the command" % (
            skill, ", ".join(outside))


def test_example_profile_is_the_invented_business():
    import json
    for skill in sync.MODULES:
        p = json.loads((sync.SKILLS / skill / sync.PROFILE_COPY).read_text(encoding="utf-8"))
        b = p.get("business") or {}
        assert b.get("example") is True, "%s: the example profile must be flagged business.example" % skill
        digits = "".join(ch for ch in b.get("phone", "") if ch.isdigit())
        assert digits[3:6] == "555", "%s: the example phone must use the 555 exchange" % skill


def test_skill_text_has_no_dashes_or_ellipsis():
    for skill in sync.MODULES:
        for p in (sync.SKILLS / skill).rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts or p.suffix not in (".md", ".py", ".json"):
                continue
            text = p.read_text(encoding="utf-8")
            for ch in BAD_CHARS:
                assert ch not in text, "%s contains U+%04X (no em dash, en dash or ellipsis character anywhere)" % (
                    p.relative_to(ROOT).as_posix(), ord(ch))


def test_skill_md_names_itself_and_fits_the_install_limit():
    sys.path.insert(0, str(ROOT / "tools"))
    from build_skills import read_frontmatter
    for skill in sync.MODULES:
        fm = read_frontmatter((sync.SKILLS / skill / "SKILL.md").read_text(encoding="utf-8"))
        assert fm.get("name") == skill, "%s/SKILL.md name is %r" % (skill, fm.get("name"))
        assert 0 < len(fm.get("description", "")) <= 1024, "%s/SKILL.md description must be 1 to 1,024 characters" % skill


def _needs_requests(skill: str) -> bool:
    for m in sync.MODULES[skill]:
        tree = ast.parse((_package(skill) / ("%s.py" % m)).read_text(encoding="utf-8"))
        if "requests" in _top_level_imports(tree):
            return True
    return False


def test_each_cli_runs_from_an_installed_copy():
    have_requests = importlib.util.find_spec("requests") is not None
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp) / "cwd"
        cwd.mkdir()
        for skill in sync.MODULES:
            if _needs_requests(skill) and not have_requests:
                print("skipped %s --help: requests is not installed here (pip install requests)" % skill)
                continue
            dest = Path(tmp) / skill
            shutil.copytree(sync.SKILLS / skill, dest, ignore=shutil.ignore_patterns("__pycache__"))
            cli = dest / "scripts" / _clis(skill)[0].name
            r = subprocess.run([sys.executable, "-I", "-B", str(cli), "--help"], cwd=str(cwd), capture_output=True,
                               text=True, timeout=120)
            assert r.returncode == 0, "%s --help failed from an installed copy:\n%s" % (skill, (r.stdout + r.stderr)[-2000:])
            assert "usage:" in r.stdout, "%s --help printed no usage" % skill


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
        print("ok  " + n)
    print("%d tests passed" % len(names))
