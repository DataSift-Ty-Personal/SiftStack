#!/usr/bin/env python
"""Scan a tree for personal data before it goes public.

    python tools/public_scan.py <dir>                       # the rules in tools/public_scan_rules.json
    python tools/public_scan.py <dir> --extra private/public_release.json   # plus the owner's private words
    python tools/public_scan.py <dir> --list-addresses      # every address-like string, to review a baseline

It flags, file by file and line by line:
  * an email address outside the example and service domains in the rules;
  * a North American phone number, unless its exchange is 555, 000 or 001, or the number is a public office
    listed in the rules;
  * a street address (house number, street, suffix; also the county roll's number-last form) whose street
    is not obviously invented ("Example", "Sample", "Test"...) and is not on the reviewed allow list;
  * a word the owner keeps out, stored in the rules as SHA-256 of the lowercase word so this public file
    does not spell it;
  * with --extra, the private plain-text patterns too (never used in CI);
  * a data table (.csv) with a name column beside an address column that names a private person in any row.
    This check reads every table, the skipped data folders included: the buyer prospector's bundled file
    named private buyers with their mailing addresses in public from the first release (2026-11-17) and
    nothing looked, because its folder is skipped for the line checks. One finding per table, and the
    finding never prints a name.

It also reads the text inside .skill, .plugin and .zip archives, because those are what people download. A
skill or plugin archive's files are matched against the skip list by the path they were built from
(dist/x.skill holds skills/x/...), so the top-level data/ rule no longer hides every skill's data folder.
Exit 1 when anything is flagged. Standard library only, so it runs in CI.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "tools" / "public_scan_rules.json"

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
PHONE = re.compile(r"(?<![\d.])\(?([2-9]\d{2})\)?[-. ]([2-9]\d{2})[-. ](\d{4})(?!\d)"
                   r"|\+1([2-9]\d{2})([2-9]\d{2})(\d{4})(?!\d)"
                   r"|[\"'](?:\+?1)?([2-9]\d{2})([2-9]\d{2})(\d{4})[\"']")
SUFFIX = (r"(?i:St|Street|Rd|Road|Dr|Drive|Ave|Avenue|Ln|Lane|Way|Ct|Court|Pike|Blvd|Boulevard|Cir|Circle|Pl|"
          r"Place|Trl|Trail|Hwy|Highway|Pkwy|Parkway|Ter|Terrace)")
ADDRESS = re.compile(r"\b\d{2,6}\s+(?:[NSEWnsew]\.?\s+)?(?:[A-Z][A-Za-z'.]+\s+){1,3}" + SUFFIX + r"\b")
ADDRESS_LAST = re.compile(r"\b(?:[A-Z][A-Z']+\s+){1,3}(?:DR|RD|ST|AVE|LN|WAY|CT|PIKE|BLVD|CIR|PL|TRL|HWY|PKWY)\s+\d{2,6}\b")
WORD = re.compile(r"[A-Za-z]+")
ESCAPE = re.compile(r"\\[ntr]")
ARCHIVES = (".skill", ".plugin", ".zip")
TABLES = (".csv",)

# ---------------------------------------------------------------------------------- people in data tables
# A name reads as a company only on one of the words below, as a whole word. Anything else is read as a
# private person: a plain name, a family or living trust, an estate, an IRA, or a company name that has
# someone in it ("X LLC C/O <person>", "<bank> CUSTODIAN FBO <person> IRA"). It is wrong in the safe
# direction: a company with none of these words, or with its name cut short, is read as a person.
COMPANY_FORMS = frozenset("""
LLC LC PLLC LLLP INC INCORPORATED CORP CORPORATION COMPANY COMPANIES LP LLP LTD LIMITED PC FSB BANK BANCORP
BANCSHARES SAVINGS ASSOCIATION ASSN SOCIETY REIT PROPCO OPCO BORROWER LENDER LENDING MORTGAGE SECURITIES
UNIVERSITY COLLEGE SCHOOL SCHOOLS HOSPITAL MINISTRIES MINISTRY DIOCESE ARCHDIOCESE CONGREGATION FOUNDATION
AUTHORITY DEPARTMENT DEPT GOVERNMENT COMMISSION DISTRICT TOWNSHIP BOROUGH COMMONWEALTH COUNTY MUNICIPALITY
HUD VETERANS SECRETARY FEDERAL NATIONAL ADMINISTRATION CONSERVANCY HOMEOWNERS HOA CHARITIES TRIBE TRIBES
""".split())
COMPANY_PHRASES = ("CITY OF", "STATE OF", "TOWN OF", "VILLAGE OF", "UNITED STATES", "HABITAT FOR HUMANITY",
                   "CREDIT UNION", "FANNIE MAE", "FREDDIE MAC")
# A company on these only when nothing in the name points at a person.
BUSINESS_WORDS = frozenset("""
HOLDINGS HOLDING PROPERTIES PROPERTY INVESTMENTS INVESTMENT INVESTORS INVESTING CAPITAL GROUP PARTNERS
PARTNERSHIP VENTURES VENTURE ENTERPRISES ENTERPRISE REALTY HOMES HOUSING BUILDERS CONSTRUCTION CONTRACTING
DEVELOPMENT DEVELOPMENTS DEVELOPERS MANAGEMENT MGMT SOLUTIONS SERVICES ASSOCIATES ACQUISITIONS ACQUISITION
RENTALS RENTAL LEASING ASSETS ASSET EQUITY EQUITIES FUND FUNDS FUNDING FINANCIAL FINANCE RESIDENTIAL
RESOURCES INDUSTRIES INTERNATIONAL GLOBAL PORTFOLIO REO LOANS HOMEBUYERS BUYERS
""".split())
BUSINESS_PHRASES = ("REAL ESTATE",)
# A trust or an estate held for a person (names cut short included): that person.
PERSONAL_WORDS = frozenset("""
TRUST TRUSTS TRUS TRUSTE ESTATE HEIRS REVOCABLE REVOCABL REVOCAB REVOCA REVOC IRREVOCABLE LIVING FAMILY
ETAL ETUX ETVIR JTWROS DECEASED
""".split())
PERSONAL_PHRASES = ("ET AL", "ET UX", "ET VIR")
# Someone named inside the name, whatever else it says.
SOMEONE_WORDS = frozenset("FBO DBA IRA ROTH 401K HEIRS".split())
SOMEONE_PHRASES = ("C/O", "CARE OF", "ATTN", "F/B/O", "D/B/A", "BENEFIT OF", "ESTATE OF")
# A trustee or custodian: a person, unless an institution holds the role ("<bank> NA TRUSTEE").
TRUSTEE_WORDS = frozenset("TRUSTEE TRUSTEES TTEE TTEES TR TRS CUSTODIAN CUST".split())
INSTITUTIONS = frozenset("BANK BANCORP FSB SAVINGS SOCIETY ASSOCIATION".split())
INSTITUTION_PHRASES = ("CREDIT UNION", "TRUST COMPANY", "TRUST CO")
TOKEN = re.compile(r"[A-Z0-9/]+")


def _phrase(text: str, phrases) -> bool:
    return any(re.search(r"(?<![A-Z0-9])%s(?![A-Z0-9])" % re.escape(p).replace(r"\ ", r"\s+"), text)
               for p in phrases)


def name_kind(name: str) -> tuple[str, str]:
    """('company' | 'person' | 'blank', why) for a name in a data table's name column."""
    n = re.sub(r"\s+", " ", str(name or "").upper().replace(".", "").replace(",", " ")).strip()
    if not n or n in ("NAN", "NONE", "NULL", "N/A", "UNKNOWN"):
        return "blank", "no name"
    words = set(TOKEN.findall(n))
    plain = re.sub(r"REAL\s+ESTATE", " ", n)
    plain_words = set(TOKEN.findall(plain))
    if plain_words & SOMEONE_WORDS or _phrase(plain, SOMEONE_PHRASES):
        return "person", "names someone inside (c/o, FBO, DBA, IRA, estate of, heirs)"
    institution = bool(words & INSTITUTIONS) or _phrase(n, INSTITUTION_PHRASES)
    if words & TRUSTEE_WORDS and not institution:
        return "person", "a trustee or custodian that is not a bank"
    tokens = n.split()
    form = (words & COMPANY_FORMS or _phrase(n, COMPANY_PHRASES)
            or (len(tokens) > 1 and tokens[-1] == "CO")
            or ("NA" in words and any("BANK" in w for w in words)))
    if form:
        hit = re.search(r"(?<![A-Z0-9])(?:%s)(?![A-Z0-9])" % "|".join(sorted(COMPANY_FORMS, key=len, reverse=True)), n)
        if hit and re.search(r"(?:&|\bAND\b)\s*[A-Z]", n[hit.end():]):
            return "person", "a company and someone else"
        return "company", "company form, bank or public body"
    if plain_words & PERSONAL_WORDS or _phrase(plain, PERSONAL_PHRASES):
        return "person", "a trust, estate or family named for a person"
    if words & BUSINESS_WORDS or _phrase(n, BUSINESS_PHRASES):
        return "company", "business word"
    return "person", "no company word"


def is_company_name(name: str) -> bool:
    return name_kind(name)[0] == "company"


def _flat(header: str) -> str:
    return re.sub(r"[^a-z]", "", header.lower())


NAME_ROLES = ("buyer", "seller", "owner", "grantee", "grantor", "borrower", "decedent", "heir", "contact",
              "tenant", "person", "full", "first", "last", "mailing")
NOT_A_PERSON = ("county", "state", "city", "street", "company", "entity", "product", "item", "file", "sheet",
                "skill", "tag", "list", "field", "column", "category", "zip")


def name_columns(header: list[str]) -> list[int]:
    """Columns that hold a person's or a buyer's name: BuyerFullName, owner_name, Grantee, name..."""
    out = []
    for i, h in enumerate(header):
        f = _flat(h)
        if any(x in f for x in NOT_A_PERSON):
            continue
        if f in ("name", "owner", "owners", "buyer", "seller", "grantee", "grantor", "decedent", "heir") or (
                f.endswith("name") and any(r in f for r in NAME_ROLES)):
            out.append(i)
    return out


def contact_columns(header: list[str]) -> list[int]:
    """Columns that reach a person: a mailing address, a ZIP, an email or a phone."""
    return [i for i, h in enumerate(header)
            if any(x in _flat(h) for x in ("address", "street", "addr", "mail", "zip", "postal", "phone"))]


def member_path(archive_rel: str, name: str) -> str:
    """Where a file inside an archive sits in the tree it was built from: dist/<x>.skill is skills/<x>/ and
    dist/<x>.plugin is plugins/<x>/ (tools/build_skills.py). Any other archive keeps its own names."""
    p = PurePosixPath(archive_rel)
    if p.parent.name == "dist" and p.suffix == ".skill":
        return "skills/%s/%s" % (p.stem, name)
    if p.parent.name == "dist" and p.suffix == ".plugin":
        return "plugins/%s/%s" % (p.stem, name)
    return name


def _glob_rx(pattern: str) -> re.Pattern:
    """A glob with ** (any depth), * (one segment) and ? as a regex over posix paths."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile("^" + out + "$")


def matcher(patterns):
    rxs = [_glob_rx(p) for p in patterns or []]
    return lambda rel: any(r.match(rel) for r in rxs)


def load_rules(path: Path = RULES) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class Scanner:
    def __init__(self, rules: dict, extra: dict | None = None):
        self.rules = rules
        self.skip = matcher(rules.get("skip"))
        self.tables_ok = matcher(rules.get("people_tables_ok"))
        self.ok_domains = {d.lower() for d in rules.get("email_ok_domains", [])}
        self.ok_exchanges = set(rules.get("phone_ok_exchanges", []))
        self.ok_areas = set(rules.get("phone_ok_areas", []))
        self.ok_phones = {re.sub(r"\D", "", p) for p in rules.get("phone_allow", [])}
        self.ok_words = [w.lower() for w in rules.get("street_ok_words", [])]
        self.ok_addresses = {self._norm(a) for a in rules.get("address_allow", [])}
        self.hashed = set(rules.get("hashed_words", []))
        self.extra = [re.compile(p) for p in (extra or {}).get("scan_words", [])]
        if extra:
            self.ok_addresses |= {self._norm(a) for a in extra.get("public_addresses_ok", [])}
            self.ok_phones |= {re.sub(r"\D", "", p) for p in extra.get("public_phones_ok", [])}

    @staticmethod
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.strip().lower())

    def _email_ok(self, domain: str) -> bool:
        d = domain.lower()
        return any(d == ok or d.endswith("." + ok) for ok in self.ok_domains)

    def _phone_ok(self, digits: str) -> bool:
        return digits[:3] in self.ok_areas or digits[3:6] in self.ok_exchanges or digits in self.ok_phones

    def _address_ok(self, s: str) -> bool:
        low = s.lower()
        return any(w in low for w in self.ok_words) or self._norm(s) in self.ok_addresses

    def addresses(self, text: str) -> list[str]:
        return [m.group(0) for rx in (ADDRESS, ADDRESS_LAST) for m in rx.finditer(text)]

    def scan_text(self, rel: str, text: str) -> list[tuple]:
        out = []
        for n, line in enumerate(text.splitlines(), 1):
            # A name inside a code string can sit right after an escape ("\nJane: ..."): read the escape as
            # a space, or the letter n glues onto the name and every word check misses it.
            line = ESCAPE.sub(" ", line)
            for m in EMAIL.finditer(line):
                if not self._email_ok(m.group(1)):
                    out.append((rel, n, "email", m.group(0)))
            for m in PHONE.finditer(line):
                digits = "".join(g for g in m.groups() if g)
                if not self._phone_ok(digits):
                    out.append((rel, n, "phone", m.group(0).strip("\"'")))
            for a in self.addresses(line):
                if not self._address_ok(a):
                    out.append((rel, n, "address", a))
            if self.hashed:
                for w in {w.lower() for w in WORD.findall(line)}:
                    if hashlib.sha256(w.encode()).hexdigest() in self.hashed:
                        out.append((rel, n, "word", "(a listed word)"))
            for rx in self.extra:
                for m in rx.finditer(line):
                    out.append((rel, n, "private", m.group(0)))
        return out

    def scan_table(self, rel: str, text: str) -> list[tuple]:
        """One finding for a table whose rows name a private person beside an address, ZIP, email or phone.
        A row whose contact values are plainly invented ("123 Example St") is not counted. Never prints a name."""
        reader = csv.reader(io.StringIO(text, newline=""))
        try:
            header = next(reader)
        except (StopIteration, csv.Error):
            return []
        names, contacts = name_columns(header), contact_columns(header)
        if not names or not contacts:
            return []
        hits, first = 0, 0
        try:
            for row in reader:
                if not any(i < len(row) and name_kind(row[i])[0] == "person" for i in names):
                    continue
                values = [row[i] for i in contacts if i < len(row) and row[i].strip()]
                if not values or any(any(w in v.lower() for w in self.ok_words) for v in values):
                    continue
                hits += 1
                first = first or reader.line_num
        except csv.Error as e:
            return [(rel, reader.line_num, "people", "not a readable table (%s)" % e)]
        if not hits:
            return []
        return [(rel, first, "people", "%d row(s) name a private person beside an address, email or phone "
                 "(first at line %d)" % (hits, first))]

    def scan_tree(self, root: Path) -> list[tuple]:
        out = []
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if rel == ".git" or rel.startswith(".git/"):
                continue
            # Tables first, whatever the skip list says: the skipped data folders are where they live.
            if p.suffix.lower() in TABLES and not self.tables_ok(rel):
                out += self.scan_table(rel, p.read_bytes().decode("utf-8", "replace"))
            if self.skip(rel):
                continue
            data = p.read_bytes()
            if p.suffix.lower() in ARCHIVES:
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        for name in z.namelist():
                            inner = z.read(name)
                            src = member_path(rel, name)
                            where = "%s!%s" % (rel, name)
                            if PurePosixPath(name).suffix.lower() in TABLES and not self.tables_ok(src):
                                out += self.scan_table(where, inner.decode("utf-8", "replace"))
                            if b"\0" in inner[:4096] or self.skip(src):
                                continue
                            out += self.scan_text(where, inner.decode("utf-8", "replace"))
                except zipfile.BadZipFile:
                    out.append((rel, 0, "archive", "not a readable zip"))
                continue
            if b"\0" in data[:4096]:
                continue
            out += self.scan_text(rel, data.decode("utf-8", "replace"))
        return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root", nargs="?", default=str(ROOT))
    ap.add_argument("--rules", default=str(RULES))
    ap.add_argument("--extra", help="a private JSON with scan_words and allow lists (local only, never in CI)")
    ap.add_argument("--list-addresses", action="store_true", help="print every address-like string, flagged or not")
    ap.add_argument("--quiet-words", action="store_true", help="never print the matched private text (CI logs are public)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    extra = json.loads(Path(a.extra).read_text(encoding="utf-8")) if a.extra and Path(a.extra).exists() else None
    sc = Scanner(load_rules(Path(a.rules)), extra)
    if a.list_addresses:
        seen = {}
        for p in sorted(root.rglob("*")):
            if p.is_file() and not sc.skip(p.relative_to(root).as_posix()):
                b = p.read_bytes()
                if b"\0" not in b[:4096]:
                    for s in sc.addresses(b.decode("utf-8", "replace")):
                        seen.setdefault(s, p.relative_to(root).as_posix())
        for s, f in sorted(seen.items()):
            print("%s%-40s %s" % ("  " if sc._address_ok(s) else "! ", s, f))
        return 0
    found = sc.scan_tree(root)
    for rel, n, kind, s in found:
        shown = "(hidden)" if a.quiet_words and kind == "private" else s
        print("%s:%d  %-8s %s" % (rel, n, kind, shown))
    print("public scan: %d finding(s) in %s" % (len(found), root))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
